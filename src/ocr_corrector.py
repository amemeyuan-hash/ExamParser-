# src/ocr_corrector.py
# Phase 4.5：OCR 自動修正模組
# 對含 ocr_issues 的 block，用 Claude Vision 對照原始掃描圖修正 content。
# 修正結果寫入 block["corrected_content"]，原始 content 保留不動。

import fitz  # PyMuPDF
import base64
import json
import os


class OcrCorrector:
    """
    Phase 4.5：對含 ocr_issues 的 block，用 Claude Vision 對照掃描圖修正 content。
    修正結果寫入 block["corrected_content"]，原始 content 保留不動。

    使用方式：
        corrector = OcrCorrector("ai_config.yaml", "data/input/sample.pdf")
        count = corrector.correct_all(pages)   # pages 為 extracted_data.json 內容
    """

    SYSTEM_PROMPT = (
        "你是台灣數學考卷的 OCR 校對員。\n"
        "我會給你一張考卷掃描局部圖片，以及 OCR 工具辨識出的文字（可能有誤）。\n"
        "請仔細比對圖片與文字，修正所有錯誤，包括：\n"
        "- 缺漏的數學符號（如 +、−、×、÷、=、負號 -）\n"
        "- 缺漏或辨識錯誤的中文字（如「歲」辨識成空格、「∠」辨識成「乙」）\n"
        "- 不完整或截斷的 LaTeX 公式（補全括號、命令）\n"
        "- 聯立方程式（圖片中看到大括號包住多個方程）：使用 \\\\begin{cases} 格式，"
        "每個方程式以 \\\\\\\\ 分隔，例如 \\\\begin{cases} y=4x+8 \\\\\\\\ y=2x+3 \\\\end{cases}\n"
        "\n"
        "輸入：JSON 物件，含 ocr_text（原始 OCR 文字）與 issues（問題類型清單）。\n"
        "輸出：僅回傳修正後的純文字（數學公式保留 LaTeX 格式），"
        "不要加說明、不要加引號、不要加 markdown code block。\n"
        "若圖片中完全看不出正確內容，原樣回傳 ocr_text，不做修改。"
    )

    def __init__(self, config_path: str, pdf_path: str):
        import yaml
        with open(config_path, encoding="utf-8") as f:
            cfg = yaml.safe_load(f)
        self.model    = cfg["model"]
        self.max_tok  = cfg.get("max_tokens", 1024)
        self.pdf_path = pdf_path
        api_key = os.environ.get(cfg["api_key_env"])
        if not api_key:
            raise EnvironmentError(
                f"環境變數 {cfg['api_key_env']} 未設定，請先 export {cfg['api_key_env']}=<your_key>"
            )
        import anthropic
        self.client = anthropic.Anthropic(api_key=api_key)

    def correct_all(self, pages: list) -> int:
        """
        遍歷所有頁面，對含 ocr_issues 的 block 執行視覺修正。
        修正結果寫入 block["corrected_content"]。
        回傳已修正的 block 數量。
        """
        doc = fitz.open(self.pdf_path)
        corrected = 0
        try:
            for page_obj in pages:
                page_idx = page_obj["page"] - 1  # JSON 頁碼從 1 起，fitz 從 0 起
                page = doc[page_idx]
                flagged = [
                    (i, b)
                    for i, b in enumerate(page_obj["blocks"])
                    if b.get("ocr_issues") and b.get("content")
                ]
                for i, b in flagged:
                    crop_b64 = self._crop_block(page, b["bbox"])
                    corrected_text = self._call_vision(
                        crop_b64,
                        b["content"],
                        b["ocr_issues"].get("issues", []),
                    )
                    b["corrected_content"] = corrected_text
                    corrected += 1
                    print(f"    p{page_obj['page']} block[{i}] 修正完成")
        finally:
            doc.close()
        return corrected

    # ── 內部方法 ─────────────────────────────────────────────────────────────

    def _crop_block(self, page, bbox: list) -> str:
        """截取 block bbox 局部（加 8pt padding），回傳 base64 PNG 字串。"""
        PADDING = 8
        pw = page.rect.width
        ph = page.rect.height
        x0 = max(0,  bbox[0] - PADDING)
        y0 = max(0,  bbox[1] - PADDING)
        x1 = min(pw, bbox[2] + PADDING)
        y1 = min(ph, bbox[3] + PADDING)
        pix = page.get_pixmap(matrix=fitz.Matrix(3, 3), clip=fitz.Rect(x0, y0, x1, y1))
        return base64.standard_b64encode(pix.tobytes("png")).decode()

    def _call_vision(self, img_b64: str, ocr_text: str, issues: list) -> str:
        """
        傳送裁切圖片 + OCR 文字給 Claude Vision，回傳修正後的文字。
        """
        payload = json.dumps(
            {"ocr_text": ocr_text, "issues": issues},
            ensure_ascii=False,
        )
        msg = self.client.messages.create(
            model=self.model,
            max_tokens=self.max_tok,
            system=self.SYSTEM_PROMPT,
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
        return msg.content[0].text.strip()
