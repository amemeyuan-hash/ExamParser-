# src/result_arbiter.py
# Phase 4.6：多源交叉驗證 + AI 信心度評鑑模組
#
# 問題背景：
#   OCR entities（EntityGrouper 輸出）與 Vision 整頁重建結果可能不一致，
#   需要對不一致題目進一步截圖驗證，最後由 AI 信心度評鑑決定最終內容。
#
# 流程：
#   1. cross_compare：OCR entities × Vision pages → consistent / divergent
#   2. 對 divergent 題目截取題目區域（stem+options bbox 聯集）送 Vision 單題重建
#   3. 批次 AI 信心度評鑑（純文字 API，每批 ≤5 題）→ 最終版本
#   4. 組合最終 entity list（向下相容 EntityReviewExporter）
#
# 使用方式：
#   arbiter = ResultArbiter("ai_config.yaml", "data/input/sample.pdf")
#   final_entities = arbiter.arbitrate(ocr_entities, vision_pages)

import fitz  # PyMuPDF
import base64
import difflib
import json
import os
import re
import time

EVAL_SYSTEM_PROMPT = """\
你是台灣數學考卷的品質仲裁員。
我會給你多道題目的「候選版本清單」，每道題目可能有 2~4 個來源不同的版本：
- ocr_original：原始 OCR 辨識結果
- ocr_corrected：OCR 自動修正版（可能為 null）
- vision_page：整頁截圖 Vision 辨識結果（可能為 null）
- vision_question：單題截圖 Vision 辨識結果（可能為 null）

請對每道題目：
1. 比較所有候選版本的正確性與完整性
2. 選出最適合的版本（chosen_source）
3. 若多個版本可互補，可在 final_stem / final_options 中合成最佳結果
4. 給出信心度分數（0.0~1.0）

輸出格式（JSON 陣列，按原順序，每項對應輸入中的一道題目）：
[
  {
    "question_no": 6,
    "chosen_source": "vision_question",
    "final_stem": "完整修正後的題幹文字（保留 LaTeX）",
    "final_options": ["(A) ...", "(B) ...", "(C) ...", "(D) ..."],
    "confidence": 0.92,
    "reasoning": "一句中文說明選擇依據"
  },
  ...
]

判斷標準（優先順序）：
- 選項各自獨立（不能多個選項合併在同一字串）
- LaTeX 數學符號完整（負號、分數、根號等不缺失）
- 選項數量完整（通常應有 4 個選項 A/B/C/D）
- 若 vision_question 有結果，通常比 vision_page 更精確
- 若 ocr_corrected 與 vision 版本一致，選 ocr_corrected（保留已有修正）
只回傳 JSON 陣列，不要加說明文字、不要加 markdown code block。
"""

VISION_QUESTION_PROMPT = """\
你是台灣數學考卷的結構解析員。
請辨識圖片中的這一道題目，輸出以下 JSON 格式：
{
  "stem": "題幹文字（含 LaTeX 格式的數學公式）",
  "options": ["(A) ...", "(B) ...", "(C) ...", "(D) ..."]
}
規則：
- 選項必須各自獨立拆開，不能多個選項合併在同一字串
- 若沒有選項，options 給空陣列 []
- 數學公式保留 LaTeX 格式（$...$）
- 只回傳 JSON 物件，不要加說明文字、不要加 markdown code block
"""

BATCH_SIZE = 5  # 每批評鑑題目數
VISION_SLEEP = 0.5  # Vision API 呼叫間隔（秒）


class ResultArbiter:
    """
    Phase 4.6：多源交叉驗證 + AI 信心度評鑑。

    使用方式：
        arbiter = ResultArbiter("ai_config.yaml", "data/input/sample.pdf")
        final_entities = arbiter.arbitrate(ocr_entities, vision_pages)
    """

    def __init__(self, config_path: str, pdf_path: str,
                 question_crop_scale: float = 3.0,
                 question_crop_padding: int = 8,
                 confidence_threshold: float = 0.8):
        import yaml
        with open(config_path, encoding="utf-8") as f:
            cfg = yaml.safe_load(f)
        self.model       = cfg["model"]
        self.max_tok     = cfg.get("max_tokens", 4096)
        self.pdf_path    = pdf_path
        self.crop_scale  = question_crop_scale
        self.crop_pad    = question_crop_padding
        self.conf_thresh = confidence_threshold
        api_key = os.environ.get(cfg["api_key_env"])
        if not api_key:
            raise EnvironmentError(
                f"環境變數 {cfg['api_key_env']} 未設定"
            )
        import anthropic
        self.client = anthropic.Anthropic(api_key=api_key)

    # ── 主入口 ────────────────────────────────────────────────────────────────

    def arbitrate(self, ocr_entities: list, vision_pages: dict) -> list:
        """
        主入口：交叉對比 → 單題重建 → 信心度評鑑 → 最終 entity list。
        向下相容 EntityReviewExporter 格式。
        """
        if not vision_pages:
            # 沒有 Vision 頁面，直接回傳原 OCR entities
            return ocr_entities

        consistent, divergent = self._cross_compare(ocr_entities, vision_pages)
        print(f"    交叉比對：{len(consistent)} 題一致，{len(divergent)} 題需仲裁")

        if not divergent:
            return consistent + [d["_ocr_entity"] for d in divergent]

        # 對 divergent 做單題 Vision 重建
        doc = fitz.open(self.pdf_path)
        try:
            for item in divergent:
                entity = item["_ocr_entity"]
                page_no = entity.get("page", 1)
                page = doc[page_no - 1]
                img_b64 = self._crop_question_region(page, entity)
                if img_b64:
                    vision_q = self._call_vision_question(img_b64, entity.get("question_no"))
                    item["vision_question"] = vision_q
                    time.sleep(VISION_SLEEP)
                else:
                    item["vision_question"] = None
        finally:
            doc.close()

        # 批次信心度評鑑
        arbiter_results = self._batch_confidence_eval(divergent)

        # 組合最終 entity list
        final = list(consistent)
        for item, arb in zip(divergent, arbiter_results):
            final.append(self._build_final_entity(item["_ocr_entity"], arb))

        # 按 (section_id, question_no) 排序，確保多大題重號的題本格式順序正確
        final.sort(key=lambda e: (e.get("section_id", 0), e.get("question_no") or 0))
        return final

    # ── 交叉比對 ─────────────────────────────────────────────────────────────

    def _cross_compare(self, ocr_entities: list, vision_pages: dict):
        """
        按 (page, question_no) 配對 OCR entities 與 Vision pages。
        若同頁存在相同 question_no 但不同 section_id 的 entities（題本多大題重號），
        直接標記為 consistent，不送仲裁（Vision 無 section 概念，無法安全配對）。
        回傳 (consistent_list, divergent_list)。

        consistent_list：直接保留的 OCR entity（含 arbiter 標記）
        divergent_list：每項為 dict，含：
            _ocr_entity, ocr_original, ocr_corrected, vision_page, vision_question(後補)
        """
        # 建立 (page, q_no) → vision 的索引
        vision_index = {}
        for page_no, questions in vision_pages.items():
            for q in questions:
                q_no = q.get("question_no")
                if q_no is not None:
                    vision_index[(page_no, q_no)] = q

        # 偵測同頁同題號但不同 section_id 的 entities（多大題重號）
        from collections import Counter
        page_qno_counts: Counter = Counter(
            (e.get("page"), e.get("question_no"))
            for e in ocr_entities
            if e.get("page") is not None and e.get("question_no") is not None
        )
        ambiguous_keys = {k for k, v in page_qno_counts.items() if v > 1}

        consistent = []
        divergent = []

        for entity in ocr_entities:
            page_no = entity.get("page")
            q_no = entity.get("question_no")

            # 無法交叉比對的 entity 直接保留
            if q_no is None or page_no is None:
                entity.setdefault("arbiter", {
                    "was_divergent": False,
                    "chosen_source": "ocr_original",
                    "confidence": 1.0,
                    "reasoning": "無題號，跳過仲裁",
                    "candidates": {},
                })
                consistent.append(entity)
                continue

            # 同頁多大題重號 → Vision 無法區分大題，跳過仲裁
            if (page_no, q_no) in ambiguous_keys:
                entity.setdefault("arbiter", {
                    "was_divergent": False,
                    "chosen_source": "ocr_original",
                    "confidence": 1.0,
                    "reasoning": "同頁存在多大題同號題目，跳過 Vision 仲裁",
                    "candidates": {},
                })
                consistent.append(entity)
                continue

            vision_q = vision_index.get((page_no, q_no))

            # Vision 未覆蓋此題
            if vision_q is None:
                entity.setdefault("arbiter", {
                    "was_divergent": False,
                    "chosen_source": "ocr_original",
                    "confidence": 1.0,
                    "reasoning": "此題不在 Vision 重建頁面內",
                    "candidates": {},
                })
                consistent.append(entity)
                continue

            # 取得候選文字
            stem_block = entity.get("stem") or {}
            ocr_original = entity.get("stem_text") or stem_block.get("content") or ""
            ocr_corrected = stem_block.get("corrected_content")
            vision_stem = vision_q.get("stem", "")
            ocr_opts = entity.get("options", [])
            vision_opts = vision_q.get("options", [])

            # 強制 divergent：options 為空但 stem 含 "(A)"
            forced_divergent = (not ocr_opts and "(A)" in ocr_original)

            # 文字相似度比對
            if not forced_divergent:
                stem_similar = self._text_similar(ocr_original, vision_stem)
                opts_count_match = len(ocr_opts) == len(vision_opts)
                if stem_similar and opts_count_match:
                    # 一致，保留 OCR entity
                    entity.setdefault("arbiter", {
                        "was_divergent": False,
                        "chosen_source": "ocr_original",
                        "confidence": 1.0,
                        "reasoning": "OCR 與 Vision 結果一致",
                        "candidates": {
                            "ocr_original": ocr_original,
                            "vision_page": vision_stem,
                        },
                    })
                    consistent.append(entity)
                    continue

            # 需要仲裁
            divergent.append({
                "_ocr_entity":   entity,
                "ocr_original":  ocr_original,
                "ocr_corrected": ocr_corrected,
                "vision_page":   vision_q,
                "vision_question": None,  # 後補
            })

        return consistent, divergent

    def _text_similar(self, a: str, b: str) -> bool:
        """比較兩段文字是否相似（忽略 LaTeX token 與標點）。"""
        def normalize(s):
            s = re.sub(r'\$[^$]*\$', 'MATH', s)   # 替換 LaTeX inline
            s = re.sub(r'\$\$[^$]*\$\$', 'MATH', s)
            s = re.sub(r'[，。？！,.?!\s]', '', s)
            return s
        na, nb = normalize(a), normalize(b)
        if not na or not nb:
            return False
        ratio = difflib.SequenceMatcher(None, na, nb).ratio()
        return ratio >= 0.8

    # ── 截圖 ──────────────────────────────────────────────────────────────────

    def _merge_bboxes(self, bboxes: list) -> list:
        """多個 bbox [x0,y0,x1,y1] 取聯集矩形。"""
        x0 = min(b[0] for b in bboxes)
        y0 = min(b[1] for b in bboxes)
        x1 = max(b[2] for b in bboxes)
        y1 = max(b[3] for b in bboxes)
        return [x0, y0, x1, y1]

    def _crop_question_region(self, page: fitz.Page, entity: dict):
        """
        計算題目區域 bbox（stem + options + continuations + equations 的聯集）。
        回傳 base64 PNG 字串，若無 bbox 資訊則回傳 None。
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

        merged = self._merge_bboxes(bboxes)
        pad = self.crop_pad
        pw, ph = page.rect.width, page.rect.height
        x0 = max(0,  merged[0] - pad)
        y0 = max(0,  merged[1] - pad)
        x1 = min(pw, merged[2] + pad)
        y1 = min(ph, merged[3] + pad)

        scale = self.crop_scale
        pix = page.get_pixmap(
            matrix=fitz.Matrix(scale, scale),
            clip=fitz.Rect(x0, y0, x1, y1),
        )
        return base64.standard_b64encode(pix.tobytes("png")).decode()

    # ── Vision 單題 ───────────────────────────────────────────────────────────

    def _call_vision_question(self, img_b64: str, question_no) -> dict:
        """
        單題截圖送 Claude Vision，回傳 {"stem": str, "options": [str]}。
        失敗回傳 None。
        """
        try:
            msg = self.client.messages.create(
                model=self.model,
                max_tokens=self.max_tok,
                system=VISION_QUESTION_PROMPT,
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
                            "text": f"請辨識第 {question_no} 題的題幹與選項。",
                        },
                    ],
                }],
            )
            raw = msg.content[0].text.strip()
            m = re.search(r'\{.*\}', raw, re.DOTALL)
            if m:
                return json.loads(m.group())
            return None
        except Exception as e:
            print(f"    Vision 單題呼叫失敗（Q{question_no}）：{e}")
            return None

    # ── 批次信心度評鑑 ────────────────────────────────────────────────────────

    def _batch_confidence_eval(self, divergent: list) -> list:
        """
        批次（每批 ≤ BATCH_SIZE 題）送文字 API 評鑑，回傳每題的仲裁結果。
        回傳長度與 divergent 相同，每項為 arbiter_result dict 或 None（fallback）。
        """
        results = []
        for i in range(0, len(divergent), BATCH_SIZE):
            batch = divergent[i:i + BATCH_SIZE]
            batch_results = self._eval_batch(batch)
            results.extend(batch_results)
            if i + BATCH_SIZE < len(divergent):
                time.sleep(0.5)
        return results

    def _eval_batch(self, batch: list) -> list:
        """評鑑單一批次，回傳每題的仲裁結果。"""
        # 建立送給 AI 的候選清單
        candidates_list = []
        for item in batch:
            entity = item["_ocr_entity"]
            q_no = entity.get("question_no")

            vision_page_entry = item.get("vision_page") or {}
            vision_q_entry = item.get("vision_question") or {}

            # 取各候選的選項文字
            ocr_opts = [
                (b.get("corrected_content") or b.get("content") or "")
                for b in entity.get("options", [])
            ]
            vision_page_opts = vision_page_entry.get("options", []) if vision_page_entry else []
            vision_q_opts    = vision_q_entry.get("options", []) if vision_q_entry else []

            candidates_list.append({
                "question_no":    q_no,
                "candidates": {
                    "ocr_original": {
                        "stem":    item["ocr_original"],
                        "options": ocr_opts,
                    },
                    "ocr_corrected": {
                        "stem":    item["ocr_corrected"],
                        "options": ocr_opts,
                    } if item["ocr_corrected"] else None,
                    "vision_page": {
                        "stem":    vision_page_entry.get("stem", ""),
                        "options": vision_page_opts,
                    } if vision_page_entry else None,
                    "vision_question": {
                        "stem":    vision_q_entry.get("stem", ""),
                        "options": vision_q_opts,
                    } if vision_q_entry else None,
                },
            })

        payload = json.dumps(candidates_list, ensure_ascii=False)
        user_msg = f"請評鑑以下 {len(batch)} 道題目的候選版本，輸出仲裁結果 JSON：\n{payload}"

        try:
            msg = self.client.messages.create(
                model=self.model,
                max_tokens=self.max_tok,
                system=EVAL_SYSTEM_PROMPT,
                messages=[{"role": "user", "content": user_msg}],
            )
            raw = msg.content[0].text.strip()
            m = re.search(r'\[.*\]', raw, re.DOTALL)
            if m:
                parsed = json.loads(m.group())
                if len(parsed) == len(batch):
                    return parsed
        except Exception as e:
            print(f"    信心度評鑑 API 失敗：{e}")

        # fallback：每題使用 ocr_corrected 或 ocr_original
        return [self._fallback_result(item) for item in batch]

    def _fallback_result(self, item: dict) -> dict:
        """API 失敗時的 fallback 仲裁結果。"""
        entity = item["_ocr_entity"]
        ocr_opts = [
            (b.get("corrected_content") or b.get("content") or "")
            for b in entity.get("options", [])
        ]
        if item["ocr_corrected"]:
            return {
                "question_no": entity.get("question_no"),
                "chosen_source": "ocr_corrected",
                "final_stem": item["ocr_corrected"],
                "final_options": ocr_opts,
                "confidence": 0.5,
                "reasoning": "評鑑 API 失敗，使用 ocr_corrected fallback",
            }
        return {
            "question_no": entity.get("question_no"),
            "chosen_source": "ocr_original",
            "final_stem": item["ocr_original"],
            "final_options": ocr_opts,
            "confidence": 0.4,
            "reasoning": "評鑑 API 失敗，使用 ocr_original fallback",
        }

    # ── 組合最終 entity ───────────────────────────────────────────────────────

    def _build_final_entity(self, ocr_entity: dict, arb: dict) -> dict:
        """
        將 AI 評鑑結果合併回 entity 結構。
        更新 stem_text、options，附加 arbiter 欄位。
        保留原有欄位（EntityReviewExporter 仍可正常讀取）。
        """
        import copy
        entity = copy.deepcopy(ocr_entity)

        final_stem    = arb.get("final_stem") or entity.get("stem_text") or ""
        final_options = arb.get("final_options") or []
        confidence    = arb.get("confidence", 0.0)

        # 更新 stem_text
        entity["stem_text"] = final_stem

        # 更新 options（若 Vision 重建有選項，建立合成 block）
        if final_options:
            stem_bbox = (entity.get("stem") or {}).get("bbox", [0, 0, 0, 0])
            entity["options"] = [
                {
                    "block_type":  "ListItem",
                    "bbox":        list(stem_bbox),
                    "content":     opt_text,
                    "image_path":  None,
                    "role":        "option",
                    "source":      "vision_rebuilt",
                }
                for opt_text in final_options
                if str(opt_text).strip()
            ]

        # 低信心度 → 標記需人工審核
        if confidence < self.conf_thresh:
            entity["has_review"] = True

        # 附加仲裁元資料（EntityReviewExporter 不讀這個欄位，不影響現有邏輯）
        item_from_divergent = None  # 在 arbitrate 中找不到，用 arb 直接取
        entity["arbiter"] = {
            "was_divergent":  True,
            "chosen_source":  arb.get("chosen_source", "unknown"),
            "confidence":     confidence,
            "reasoning":      arb.get("reasoning", ""),
            "candidates":     arb.get("candidates", {}),
        }

        return entity
