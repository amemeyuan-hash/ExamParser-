# src/math_fixer.py
# Phase 7a：數學公式精準修復模組
#
# 背景：現有 --correct（OcrCorrector）只處理已被 --verify 標記的 block，
# 且 Prompt 為通用 OCR 改錯，對聯立方程式、矩陣、複雜分式修正效果不穩定。
# MathFixer 補足此缺口：
#   - 直接針對 Equation block 及可疑 inline LaTeX 觸發
#   - 使用數學專項 Prompt（強制 \begin{cases}、\frac 等正確結構）
#   - 截圖參數調高至 3x scale + 12pt padding
#
# 觸發條件（_should_fix）：
#   1. block_type == "Equation"
#   2. needs_review=True + ocr_issues 含 broken_latex
#   3. content 含 \begin{cases} 但缺少 \\ 分行（聯立方程式只剩一行）
#   4. content 含 \frac 但缺少 }{ （分母截斷）
#   5. $...$  內容去除 $ 後長度 < 5 char（inline formula 幾乎空白）
#
# 不觸發：
#   - content 為空字串（圖片式公式，無文字可比對）
#   - 已有 corrected_content 且長度 >= 原 content（已由 --correct 修正過）
#
# 使用方式：
#   fixer = MathFixer("ai_config.yaml", "data/input/sample.pdf")
#   count = fixer.fix_all(pages)   # pages 為 extracted_data.json 載入的 list

import base64
import os
import re


class MathFixer:
    """
    數學公式精準修復：對符合條件的 block 用 Vision API + 數學專項 Prompt 重新辨識，
    將結果寫入 block["corrected_content"]（原始 content 保留不動）。
    """

    SYSTEM_PROMPT = (
        "你是專業數學 LaTeX 轉換器，負責從試卷掃描圖片中精確提取數學公式。\n"
        "\n"
        "規則（務必遵守）：\n"
        "1. 僅輸出 LaTeX 程式碼，不加說明、不加引號、不加 markdown code block\n"
        "2. 聯立方程組（圖中有大括號包住多個方程）：\n"
        "   必須使用 \\begin{cases} ... \\end{cases}，每個方程式以 \\\\ 分行\n"
        "   範例：\\begin{cases} y=4x+8 \\\\ y=2x+3 \\end{cases}\n"
        "3. 分式：\\frac{分子}{分母}（確保分子與分母括號均完整閉合）\n"
        "4. 根號：\\sqrt{...}；次方根：\\sqrt[n]{...}\n"
        "5. 絕對值：\\lvert ... \\rvert\n"
        "6. 若圖片為純文字運算式（無特殊符號），直接輸出文字\n"
        "7. 若圖片中完全看不出內容，原樣回傳 OCR 文字，不做修改\n"
    )

    USER_PROMPT_TMPL = (
        "OCR 目前讀到的版本（可能有誤）：\n"
        "{ocr_text}\n"
        "\n"
        "請根據圖片，輸出正確的 LaTeX 程式碼。"
    )

    # ── 截圖參數（比 OcrCorrector 更高解析度）────────────────────────────────
    _CROP_SCALE   = 3     # 倍率（同 OcrCorrector）
    _CROP_PADDING = 12    # pt（加大確保大括號邊緣不被裁切）

    def __init__(self, config_path: str, pdf_path: str):
        """
        config_path：ai_config.yaml 路徑（讀取 model / api_key_env / max_tokens）
        pdf_path   ：原始 PDF 路徑（用於截圖）
        """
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

    def fix_all(self, pages: list) -> int:
        """
        遍歷所有頁面，對符合觸發條件的 block 執行數學式修復。
        修正結果寫入 block["corrected_content"]（原始 content 保留不動）。
        回傳已修復的 block 數量。
        """
        import fitz  # PyMuPDF（延遲匯入，避免未安裝時啟動即報錯）

        doc = fitz.open(self.pdf_path)
        fixed = 0
        try:
            for page_obj in pages:
                page_idx = page_obj["page"] - 1   # JSON 頁碼 1-based，fitz 0-based
                page = doc[page_idx]

                for i, b in enumerate(page_obj["blocks"]):
                    if not self._should_fix(b):
                        continue

                    bbox = b.get("bbox")
                    if not bbox:
                        continue

                    img_b64 = self._crop_block(page, bbox)
                    if not img_b64:
                        continue

                    ocr_text = b.get("corrected_content") or b.get("content") or ""
                    result = self._call_vision(img_b64, ocr_text)
                    if result:
                        b["corrected_content"] = result
                        fixed += 1
                        btype = b.get("block_type", "?")
                        print(
                            f"    p{page_obj['page']} block[{i}] ({btype}) 數學式修復完成"
                        )
        finally:
            doc.close()
        return fixed

    # ── 觸發條件 ─────────────────────────────────────────────────────────────

    def _should_fix(self, block: dict) -> bool:
        """判斷 block 是否需要數學式修復。"""
        content = block.get("content") or ""

        # 無文字可比對 → 跳過（圖片式公式）
        if not content.strip():
            return False

        # 已有更長的 corrected_content → 跳過（已由 --correct 修正）
        existing = block.get("corrected_content") or ""
        if existing and len(existing) >= len(content):
            return False

        # 條件 1：獨立公式 block
        if block.get("block_type") == "Equation":
            return True

        # 條件 2：已知問題 block（--verify 標記）
        issues = (block.get("ocr_issues") or {}).get("issues", [])
        if block.get("needs_review") and "broken_latex" in issues:
            return True

        # 條件 3：\begin{cases} 但缺少 \\ 分行（聯立方程式只剩一行）
        if "\\begin{cases}" in content and "\\\\" not in content:
            return True

        # 條件 4：\frac 存在但分母 }{ 截斷
        if "\\frac" in content and "}{" not in content:
            return True

        # 條件 5：$...$ inline formula 但去 $ 後幾乎空白（< 5 char）
        if content.startswith("$") and content.endswith("$"):
            inner = content[1:-1].strip()
            if len(inner) < 5:
                return True

        return False

    # ── 截圖 ─────────────────────────────────────────────────────────────────

    def _crop_block(self, page, bbox: list) -> str | None:
        """
        截取 block bbox 局部（加 _CROP_PADDING pt），回傳 base64 PNG 字串。
        失敗時回傳 None。
        """
        import fitz
        try:
            pad = self._CROP_PADDING
            pw  = page.rect.width
            ph  = page.rect.height
            x0  = max(0,  bbox[0] - pad)
            y0  = max(0,  bbox[1] - pad)
            x1  = min(pw, bbox[2] + pad)
            y1  = min(ph, bbox[3] + pad)
            pix = page.get_pixmap(
                matrix=fitz.Matrix(self._CROP_SCALE, self._CROP_SCALE),
                clip=fitz.Rect(x0, y0, x1, y1),
            )
            return base64.standard_b64encode(pix.tobytes("png")).decode()
        except Exception:
            return None

    # ── Vision API ───────────────────────────────────────────────────────────

    def _call_vision(self, img_b64: str, ocr_text: str) -> str | None:
        """
        傳送截圖 + OCR 參考文字給 Claude Vision，回傳修正後的 LaTeX 字串。
        API 失敗時回傳 None（block 保持原樣）。
        """
        try:
            user_text = self.USER_PROMPT_TMPL.format(ocr_text=ocr_text or "（無）")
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
                        {"type": "text", "text": user_text},
                    ],
                }],
            )
            result = msg.content[0].text.strip()
            return result if result else None
        except Exception as e:
            print(f"      [MathFixer] Vision API 錯誤：{e}")
            return None
