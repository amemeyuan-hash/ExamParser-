# src/page_vision_rebuilder.py
# Phase 4.6：整頁 Vision 重建模組
#
# 問題背景：
#   雙欄版型（如 HA114）OCR 會將右欄選擇題的選項全部塞入 question_stem block，
#   導致 options: [] 且選項文字混在 content 裡，block 結構無法靠 OcrCorrector 修復。
#
# 解決方案：
#   偵測「需重建頁面」（含 incomplete_question issues 比例高，或 entity 選項被塞入題幹），
#   對問題頁整頁截圖送 Claude Vision，輸出結構化題目 JSON，
#   作為 ResultArbiter 交叉比對的第二資料來源。
#
# 使用方式：
#   rebuilder = PageVisionRebuilder("ai_config.yaml", "data/input/sample.pdf")
#   vision_pages = rebuilder.rebuild_pages(pages, entities)
#   # 回傳 {page_no: [{question_no, stem, options, source}]}

import fitz  # PyMuPDF
import base64
import json
import os
import re

SYSTEM_PROMPT = """\
你是台灣數學考卷的結構解析員。
我會給你一張考卷掃描圖片，可能是單欄或雙欄版型。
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
- 若為雙欄版型，請依閱讀順序：先辨識左欄所有題目，再辨識右欄所有題目
- 選項必須各自獨立拆開，不能將多個選項合併在同一個字串
- 若題目沒有選項（如填充題、計算題），options 給空陣列 []
- 數學符號、公式用 LaTeX：負號用 -，分數用 \\frac{}{}，角度符號用 ^{\\circ}
- 若某題選項看不清楚，盡力辨識，在選項文字後加上 [?]
- 只回傳 JSON 陣列，不要加說明文字、不要加 markdown code block
"""


class PageVisionRebuilder:
    """
    Phase 4.6：偵測問題頁並用整頁 Vision 重建結構化題目。

    使用方式：
        rebuilder = PageVisionRebuilder("ai_config.yaml", "data/input/sample.pdf")
        vision_pages = rebuilder.rebuild_pages(pages, entities)
    """

    def __init__(self, config_path: str, pdf_path: str,
                 incomplete_ratio_threshold: float = 0.3):
        import yaml
        with open(config_path, encoding="utf-8") as f:
            cfg = yaml.safe_load(f)
        self.model     = cfg["model"]
        self.max_tok   = cfg.get("max_tokens", 4096)
        self.pdf_path  = pdf_path
        self.threshold = incomplete_ratio_threshold
        api_key = os.environ.get(cfg["api_key_env"])
        if not api_key:
            raise EnvironmentError(
                f"環境變數 {cfg['api_key_env']} 未設定"
            )
        import anthropic
        self.client = anthropic.Anthropic(api_key=api_key)

    def rebuild_pages(self, pages: list, entities: list) -> dict:
        """
        偵測需重建的頁面，對每頁做整頁截圖 + Vision 解析。

        回傳：
            {
                page_no (int): [
                    {
                        "question_no": int,
                        "stem": str,
                        "options": [str],
                        "source": "vision_page"
                    },
                    ...
                ]
            }
        """
        # 建立 page_no → entities 的索引
        entities_by_page: dict[int, list] = {}
        for e in entities:
            p = e.get("page")
            if p is not None:
                entities_by_page.setdefault(p, []).append(e)

        doc = fitz.open(self.pdf_path)
        result = {}
        try:
            for page_obj in pages:
                page_no  = page_obj["page"]
                page_ents = entities_by_page.get(page_no, [])

                if not self._should_rebuild_page(page_obj, page_ents):
                    continue

                print(f"    p{page_no} 需要整頁 Vision 重建 → 截圖中...")
                page = doc[page_no - 1]
                img_b64 = self._crop_full_page(page)
                questions = self._call_vision_page(img_b64, page_no)

                if questions:
                    result[page_no] = questions
                    print(f"    p{page_no} Vision 解析出 {len(questions)} 題")
                else:
                    print(f"    p{page_no} Vision 回傳空結果，跳過")
        finally:
            doc.close()

        return result

    # ── 判斷是否需要重建 ──────────────────────────────────────────────────────

    def _should_rebuild_page(self, page_obj: dict, entities_on_page: list) -> bool:
        """判斷此頁是否需要 Vision 整頁重建。"""
        blocks = page_obj.get("blocks", [])
        stem_blocks = [b for b in blocks if b.get("role") == "question_stem"]

        if not stem_blocks:
            return False

        # 條件 A：含 incomplete_question 的 stem blocks 比例達閾值
        incomplete = [
            b for b in stem_blocks
            if "incomplete_question" in
               ((b.get("ocr_issues") or {}).get("issues", []))
        ]
        if len(incomplete) / len(stem_blocks) >= self.threshold:
            return True

        # 條件 B：任何 entity 的 options 為空但 stem_text 含 "(A)"
        for e in entities_on_page:
            stem_text = e.get("stem_text") or (e.get("stem") or {}).get("content") or ""
            if not e.get("options") and "(A)" in stem_text:
                return True

        return False

    # ── 截圖 ──────────────────────────────────────────────────────────────────

    def _crop_full_page(self, page: fitz.Page) -> str:
        """整頁截圖（2x 放大），回傳 base64 PNG 字串。"""
        pix = page.get_pixmap(matrix=fitz.Matrix(2, 2))
        return base64.standard_b64encode(pix.tobytes("png")).decode()

    # ── Vision API ───────────────────────────────────────────────────────────

    def _call_vision_page(self, img_b64: str, page_no: int) -> list:
        """
        整頁截圖送 Claude Vision，回傳結構化題目清單。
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
            questions = self._parse_vision_response(raw)
            # 標記來源
            for q in questions:
                q["source"] = "vision_page"
            return questions
        except Exception as e:
            print(f"    Vision API 呼叫失敗（p{page_no}）：{e}")
            return []

    def _parse_vision_response(self, raw: str) -> list:
        """防禦性解析 Vision 回應 JSON。"""
        try:
            m = re.search(r'\[.*\]', raw, re.DOTALL)
            if m:
                raw = m.group()
            return json.loads(raw)
        except Exception:
            return []
