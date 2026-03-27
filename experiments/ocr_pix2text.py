# experiments/ocr_pix2text.py
# 環境：venv_pix2text
# 安裝：pip install -r requirements_pix2text.txt

import os
import sys
import json

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))
from utils import sort_blocks

def run(input_pdf, output_dir):
    import fitz
    from pix2text import Pix2Text

    p2t = Pix2Text()
    doc = fitz.open(input_pdf)
    pages_result = []

    for page_index in range(len(doc)):
        page = doc[page_index]
        mid_line = page.rect.width / 2

        # 將頁面渲染為高解析度圖片並存為暫存檔
        mat = fitz.Matrix(3, 3)
        pix = page.get_pixmap(matrix=mat)
        tmp_img = os.path.join(output_dir, f"_tmp_page{page_index+1}.png")
        os.makedirs(output_dir, exist_ok=True)
        pix.save(tmp_img)

        # Pix2Text 辨識（含文字與公式）
        result_text = p2t(tmp_img)
        os.remove(tmp_img)

        # Pix2Text 回傳純文字或 LaTeX，座標資訊有限
        # 此處僅記錄原始輸出，座標關聯留待後續處理
        pages_result.append({
            "page": page_index + 1,
            "raw_output": str(result_text),
            "blocks": []
        })

    result = {"tool": "pix2text", "pages": pages_result}
    out_path = os.path.join(output_dir, "result.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=4)
    print(f"[pix2text] 完成，結果儲存至: {out_path}")

if __name__ == "__main__":
    BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    run(
        input_pdf=os.path.join(BASE_DIR, "data", "input", "sample.pdf"),
        output_dir=os.path.join(BASE_DIR, "data", "output", "ocr_pix2text")
    )
