# src/second_verifier.py
# Phase 4.5 (Step 4.5)：整題圖像二次驗證
#
# 問題背景：
#   --correct 只修正有 ocr_issues 的 block；--vision-rebuild 做整頁交叉比對。
#   兩者之後仍有殘留問題：has_review=True 的題目，或 Vision 仲裁信心度仍偏低的題目。
#
# 解決方案：
#   對「有疑慮」的題目截取整題 bbox 截圖（stem+options 聯集），
#   附上現有 OCR 文字送 Claude Vision，取得修正版本並視信心度決定是否更新 stem_text。
#
# 使用方式：
#   verifier = SecondVerifier("ai_config.yaml", "data/input/sample.pdf")
#   entities = verifier.verify(entities)

import base64
import json
import os
import re
import time

import fitz  # PyMuPDF

CONFIDENCE_UPDATE    = 0.88   # 高於此值：更新 stem_text / options
CONFIDENCE_FLAG_ONLY = 0.60   # 低於此值：不更新，僅確保 has_review=True
CROP_SCALE           = 3.0    # 截圖放大倍率（與 ResultArbiter 一致）
CROP_PADDING         = 8      # bbox padding（pt）
API_SLEEP            = 0.5    # Vision API 呼叫間隔（秒）

SYSTEM_PROMPT = """\
你是台灣數學考卷的精確校對員。
我會給你一張題目截圖，以及 OCR 辨識出的文字（題幹與選項）。
請仔細比對圖片，修正所有錯誤，輸出以下 JSON 格式：
{
  "stem": "修正後完整題幹（保留 LaTeX $...$）",
  "options": ["(A) ...", "(B) ...", "(C) ...", "(D) ..."],
  "confidence": 0.95,
  "changes": "一句說明主要改動，若無任何修改回傳 null"
}
規則：
- 選項必須各自獨立拆開，不能合併在同一字串
- 數學符號保留 LaTeX 格式（$...$），負號用 -，分數用 \\frac{}{}
- 若圖片模糊或無法辨識，confidence 給 0.5 以下
- 只回傳 JSON 物件，不要加說明文字或 markdown code block
"""


class SecondVerifier:
    """
    Phase 4.5：對 has_review 或低信心度題目進行整題截圖 Vision 二次驗證。

    使用方式：
        verifier = SecondVerifier("ai_config.yaml", "data/input/sample.pdf")
        entities = verifier.verify(entities)
    """

    def __init__(
        self,
        config_path: str,
        pdf_path: str,
        confidence_update: float = CONFIDENCE_UPDATE,
        confidence_flag: float = CONFIDENCE_FLAG_ONLY,
    ):
        import yaml
        with open(config_path, encoding="utf-8") as f:
            cfg = yaml.safe_load(f)
        self.model       = cfg["model"]
        self.max_tok     = cfg.get("max_tokens", 1024)
        self.pdf_path    = pdf_path
        self.conf_update = confidence_update
        self.conf_flag   = confidence_flag
        api_key = os.environ.get(cfg["api_key_env"])
        if not api_key:
            raise EnvironmentError(f"環境變數 {cfg['api_key_env']} 未設定")
        import anthropic
        self.client = anthropic.Anthropic(api_key=api_key)

    # ── 主入口 ────────────────────────────────────────────────────────────────

    def verify(self, entities: list) -> list:
        """
        對需要二次驗證的題目進行整題截圖 Vision 驗證。
        in-place 修改 entities 後回傳。
        """
        targets = self._select_targets(entities)
        if not targets:
            print("  二次驗證：無符合條件的題目，跳過")
            return entities

        print(f"  二次驗證：選出 {len(targets)} 道題目進行整題截圖驗證…")

        doc = fitz.open(self.pdf_path)
        try:
            for idx in targets:
                entity = entities[idx]
                page_no = entity.get("page", 1)
                q_no    = entity.get("question_no", "?")

                if page_no < 1 or page_no - 1 >= len(doc):
                    print(f"    p{page_no} Q{q_no} → 頁碼超出 PDF 範圍（共 {len(doc)} 頁），跳過")
                    continue

                page    = doc[page_no - 1]
                img_b64 = self._crop(page, entity)
                if img_b64 is None:
                    print(f"    p{page_no} Q{q_no} → 無 bbox，跳過")
                    continue

                result = self._call_vision(img_b64, entity)
                if result is None:
                    print(f"    p{page_no} Q{q_no} → Vision 呼叫失敗，跳過")
                    continue

                self._apply(entity, result)
                conf    = result.get("confidence", 0.0)
                changes = result.get("changes") or "無修改"
                print(f"    p{page_no} Q{q_no} → confidence={conf:.2f}  {changes}")

                time.sleep(API_SLEEP)
        finally:
            doc.close()

        return entities

    # ── 選取目標 ─────────────────────────────────────────────────────────────

    def _select_targets(self, entities: list) -> list[int]:
        """
        回傳需要二次驗證的 entity 索引清單。觸發條件（任一）：
          1. has_review=True（OCR block 有問題）
          2. arbiter.confidence < conf_flag（Vision 仲裁信心偏低）
          3. options 為空且 stem_text 含 "(A)"（選項未提取）
        """
        targets = []
        for i, e in enumerate(entities):
            if e.get("has_review"):
                targets.append(i)
                continue
            arb_conf = e.get("arbiter", {}).get("confidence", 1.0)
            if arb_conf < self.conf_flag:
                targets.append(i)
                continue
            stem = e.get("stem_text") or ""
            if not e.get("options") and "(A)" in stem:
                targets.append(i)
        return targets

    # ── 截圖 ─────────────────────────────────────────────────────────────────

    def _crop(self, page: fitz.Page, entity: dict):
        """
        合併 stem / options / continuations / equations 的 bbox 取聯集，
        加 padding 後截取高解析度 PNG，回傳 base64 字串。
        無有效 bbox 時回傳 None。
        """
        bboxes = []
        stem_block = entity.get("stem") or {}
        if stem_block.get("bbox"):
            bboxes.append(stem_block["bbox"])
        for b in entity.get("options", []):
            if b.get("bbox"):
                bboxes.append(b["bbox"])
        for b in entity.get("continuations", []):
            if b.get("bbox"):
                bboxes.append(b["bbox"])
        for b in entity.get("equations", []):
            if b.get("bbox"):
                bboxes.append(b["bbox"])

        if not bboxes:
            return None

        x0 = min(b[0] for b in bboxes)
        y0 = min(b[1] for b in bboxes)
        x1 = max(b[2] for b in bboxes)
        y1 = max(b[3] for b in bboxes)

        pw, ph = page.rect.width, page.rect.height
        x0 = max(0,  x0 - CROP_PADDING)
        y0 = max(0,  y0 - CROP_PADDING)
        x1 = min(pw, x1 + CROP_PADDING)
        y1 = min(ph, y1 + CROP_PADDING)

        pix = page.get_pixmap(
            matrix=fitz.Matrix(CROP_SCALE, CROP_SCALE),
            clip=fitz.Rect(x0, y0, x1, y1),
        )
        return base64.standard_b64encode(pix.tobytes("png")).decode()

    # ── Vision API ────────────────────────────────────────────────────────────

    def _call_vision(self, img_b64: str, entity: dict) -> dict | None:
        """整題截圖 + 現有 OCR 文字送 Vision，回傳修正結果 dict，失敗回傳 None。"""
        q_no      = entity.get("question_no")
        stem_text = entity.get("stem_text") or ""
        ocr_opts  = [
            (b.get("corrected_content") or b.get("content") or "")
            for b in entity.get("options", [])
        ]
        payload = json.dumps(
            {"question_no": q_no, "ocr_stem": stem_text, "ocr_options": ocr_opts},
            ensure_ascii=False,
        )
        try:
            msg = self.client.messages.create(
                model=self.model,
                max_tokens=self.max_tok,
                system=SYSTEM_PROMPT,
                messages=[{
                    "role": "user",
                    "content": [
                        {
                            "type": "image",
                            "source": {
                                "type": "base64",
                                "media_type": "image/png",
                                "data": img_b64,
                            },
                        },
                        {"type": "text", "text": payload},
                    ],
                }],
            )
            raw = msg.content[0].text.strip()
            m = re.search(r'\{.*\}', raw, re.DOTALL)
            if m:
                return json.loads(m.group())
            return None
        except Exception as e:
            print(f"      Vision API 呼叫失敗：{e}")
            return None

    # ── 套用結果 ─────────────────────────────────────────────────────────────

    def _apply(self, entity: dict, result: dict) -> None:
        """
        將 Vision 結果寫入 entity。
        confidence >= conf_update：更新 stem_text / options
        confidence <  conf_flag  ：確保 has_review=True
        """
        confidence = result.get("confidence", 0.0)

        entity["second_verify"] = {
            "stem":       result.get("stem"),
            "options":    result.get("options", []),
            "confidence": confidence,
            "changes":    result.get("changes"),
        }

        if confidence >= self.conf_update:
            if result.get("stem"):
                entity["stem_text"] = result["stem"]
            new_opts = result.get("options") or []
            if new_opts:
                entity["options"] = _rebuild_option_blocks(
                    entity.get("options", []), new_opts
                )
        elif confidence < self.conf_flag:
            entity["has_review"] = True


# ── 輔助函式 ──────────────────────────────────────────────────────────────────

def _rebuild_option_blocks(orig_options: list, new_texts: list) -> list:
    """
    保留原 option block 的 bbox 等元資料，只更新 content 為 Vision 版本。
    若原 block 數量不足（或無 bbox），建立精簡的新 block。
    """
    rebuilt = []
    for i, text in enumerate(new_texts):
        text = str(text).strip()
        if not text:
            continue
        if i < len(orig_options):
            import copy
            blk = copy.deepcopy(orig_options[i])
            blk["content"] = text
            blk.pop("corrected_content", None)  # 清除舊的修正版，以 Vision 結果為準
        else:
            blk = {
                "block_type": "ListItem",
                "bbox":       None,
                "content":    text,
                "image_path": None,
                "role":       "option",
                "source":     "second_verify",
            }
        rebuilt.append(blk)
    return rebuilt
