# src/form_rescuer.py
# Phase 4：Form 塌縮補救模組
#
# 問題背景：
#   Marker 對外框選擇題版型（如 HA114、M 版）會將整區塌縮為單一 Form block，
#   導致所有題幹與選項無法逐題提取。
#
# 解決方案：
#   偵測面積比 ≥ 25% 的 Form block，整塊截圖送 Claude Vision，
#   由 AI 直接輸出結構化題目 JSON，再將 Form block 原地展開為多個
#   合成的 question_stem / option block，供後續 entity_grouper 正常處理。
#
# 使用方式：
#   rescuer = FormRescuer("ai_config.yaml", "data/input/sample.pdf")
#   count = rescuer.rescue_all(pages)   # pages 為 extracted_data.json 內容

import fitz  # PyMuPDF
import base64
import json
import os
import re

# Form 塌縮判斷閾值（與 exporter.py 一致）
FORM_AREA_WARN_RATIO = 0.25
# 截圖時的 padding（pt）
PADDING = 12

SYSTEM_PROMPT = """\
你是台灣數學考卷的結構解析員。
我會給你一張考卷掃描圖片，其中包含選擇題（或填充題）區域。
請仔細辨識圖片中的所有題目，依照以下格式輸出 JSON 陣列：

[
  {
    "question_no": 1,
    "stem": "題幹文字，數學公式保留 LaTeX 格式（$...$）",
    "options": ["(A) 選項文字", "(B) 選項文字", "(C) 選項文字", "(D) 選項文字"]
  },
  ...
]

規則：
- 若題目沒有選項（如填充題、計算題），options 給空陣列 []
- 數學符號、公式用 LaTeX：負號用 -，分數用 \\frac{}{}，角度符號用 ^{\\circ}
- 若某題選項看不清楚，盡力辨識，在選項文字後加上 [?]
- 只回傳 JSON 陣列，不要加說明文字、不要加 markdown code block
"""


class FormRescuer:
    """
    Phase 4：偵測並補救 Form 塌縮 block。

    使用方式：
        rescuer = FormRescuer("ai_config.yaml", "data/input/sample.pdf")
        count = rescuer.rescue_all(pages)
    """

    def __init__(self, config_path: str, pdf_path: str):
        import yaml
        with open(config_path, encoding="utf-8") as f:
            cfg = yaml.safe_load(f)
        self.model    = cfg["model"]
        self.max_tok  = cfg.get("max_tokens", 4096)
        self.pdf_path = pdf_path
        api_key = os.environ.get(cfg["api_key_env"])
        if not api_key:
            raise EnvironmentError(
                f"環境變數 {cfg['api_key_env']} 未設定，請先 export {cfg['api_key_env']}=<your_key>"
            )
        import anthropic
        self.client = anthropic.Anthropic(api_key=api_key)

    def rescue_all(self, pages: list) -> int:
        """
        遍歷所有頁面，對面積比 ≥ FORM_AREA_WARN_RATIO 的 Form block 執行補救。
        補救成功的 Form block 被原地展開為多個合成 block。
        回傳成功補救的 Form block 數量。
        """
        doc = fitz.open(self.pdf_path)
        rescued = 0
        try:
            for page_obj in pages:
                page_idx = page_obj["page"] - 1
                page = doc[page_idx]
                page_w = page.rect.width
                page_h = page.rect.height
                page_area = page_w * page_h

                new_blocks = []
                for b in page_obj["blocks"]:
                    if b.get("block_type") != "Form":
                        new_blocks.append(b)
                        continue

                    bbox = b.get("bbox", [0, 0, 0, 0])
                    x0, y0, x1, y1 = bbox
                    form_area = (x1 - x0) * (y1 - y0)
                    ratio = form_area / page_area if page_area > 0 else 0

                    if ratio < FORM_AREA_WARN_RATIO:
                        # 小型 Form，不是塌縮，保留原 block
                        new_blocks.append(b)
                        continue

                    print(f"    p{page_obj['page']} Form block（面積比 {ratio:.0%}）→ 送 Vision 解析...")
                    crop_b64 = self._crop_form(page, bbox, page_w, page_h)
                    questions = self._call_vision(crop_b64)

                    if not questions:
                        # Vision 無法解析，保留原 Form block（標記為已嘗試）
                        b["form_rescue_failed"] = True
                        new_blocks.append(b)
                        print(f"    ⚠ Vision 回傳空結果，保留原 Form block")
                        continue

                    # 展開為合成 blocks
                    synthetic = self._expand_to_blocks(questions, bbox, page_obj["page"])
                    new_blocks.extend(synthetic)
                    rescued += 1
                    print(f"    OK 解析出 {len(questions)} 題，展開為 {len(synthetic)} 個 block")

                page_obj["blocks"] = new_blocks
        finally:
            doc.close()
        return rescued

    # ── 內部方法 ─────────────────────────────────────────────────────────────

    def _crop_form(self, page, bbox: list, page_w: float, page_h: float) -> str:
        """截取 Form bbox 整區（加 padding），回傳 base64 PNG 字串。"""
        x0 = max(0,    bbox[0] - PADDING)
        y0 = max(0,    bbox[1] - PADDING)
        x1 = min(page_w, bbox[2] + PADDING)
        y1 = min(page_h, bbox[3] + PADDING)
        # 使用 2x 放大（Form 區域較大，不需 3x）
        pix = page.get_pixmap(matrix=fitz.Matrix(2, 2), clip=fitz.Rect(x0, y0, x1, y1))
        return base64.standard_b64encode(pix.tobytes("png")).decode()

    def _call_vision(self, img_b64: str) -> list:
        """
        傳送 Form 截圖給 Claude Vision，回傳解析後的題目清單。
        失敗時回傳空列表。
        """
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
                        {
                            "type": "text",
                            "text": "請解析圖片中所有題目，依照指定格式輸出 JSON。",
                        },
                    ],
                }],
            )
            raw = msg.content[0].text.strip()
            # 防禦性解析：嘗試提取 [...] 範圍
            m = re.search(r'\[.*\]', raw, re.DOTALL)
            if m:
                raw = m.group()
            return json.loads(raw)
        except Exception as e:
            print(f"    ⚠ Vision API 呼叫失敗：{e}")
            return []

    def _expand_to_blocks(self, questions: list, form_bbox: list, page_no: int) -> list:
        """
        將 Vision 回傳的題目清單展開為合成 block list。
        每題生成：1 個 question_stem block + N 個 option block。
        bbox 沿用 Form 整體 bbox（無法取得逐題精確座標）。
        """
        blocks = []
        for q in questions:
            stem_text = str(q.get("stem", "")).strip()
            q_no = q.get("question_no")
            options = q.get("options", []) or []

            # 組合題幹內容（補上題號前綴，確保 STEM_REGEX 可以辨識）
            if q_no and not re.match(r'^\d+[\.\．]', stem_text):
                stem_content = f"{q_no}. {stem_text}"
            else:
                stem_content = stem_text

            blocks.append({
                "block_type": "ListItem",
                "bbox": list(form_bbox),
                "content": stem_content,
                "image_path": None,
                "role": "question_stem",
                "source": "form_rescued",
                "form_rescue_page": page_no,
            })

            for opt in options:
                opt_text = str(opt).strip()
                if opt_text:
                    blocks.append({
                        "block_type": "ListItem",
                        "bbox": list(form_bbox),
                        "content": opt_text,
                        "image_path": None,
                        "role": "option",
                        "source": "form_rescued",
                        "form_rescue_page": page_no,
                    })

        return blocks
