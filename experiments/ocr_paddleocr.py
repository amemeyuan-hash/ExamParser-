# experiments/ocr_paddleocr.py
# 環境：venv_paddleocr
# 安裝：pip install -r requirements_paddleocr.txt

import os
import sys
import json

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))
from utils import sort_blocks

def run(input_pdf, output_dir):
    import fitz
    from paddleocr import PaddleOCR

    ocr = PaddleOCR(use_angle_cls=True, lang='ch')
    doc = fitz.open(input_pdf)
    pages_result = []

    for page_index in range(len(doc)):
        page = doc[page_index]
        mid_line = page.rect.width / 2

        # 將頁面渲染為高解析度圖片
        mat = fitz.Matrix(3, 3)  # 3x 放大 ≈ 216 DPI
        pix = page.get_pixmap(matrix=mat)
        img_bytes = pix.tobytes("png")

        # PaddleOCR 辨識
        ocr_result = ocr.ocr(img_bytes, cls=True)

        # 轉換為統一格式（座標需除以縮放倍率還原至 PDF 座標系）
        scale = 3
        blocks = []
        if ocr_result and ocr_result[0]:
            for line in ocr_result[0]:
                box, (text, confidence) = line
                x0 = box[0][0] / scale
                y0 = box[0][1] / scale
                x1 = box[2][0] / scale
                y1 = box[2][1] / scale
                # 組成 sort_blocks 所需的 7 元素 tuple
                blocks.append((x0, y0, x1, y1, text, 0, 0))

        sorted_blocks = sort_blocks(blocks, mid_line)

        pages_result.append({
            "page": page_index + 1,
            "blocks": [
                {"text": b[4], "bbox": list(b[:4]), "confidence": None}
                for b in sorted_blocks
            ]
        })

    result = {"tool": "paddleocr", "pages": pages_result}
    os.makedirs(output_dir, exist_ok=True)
    out_path = os.path.join(output_dir, "result.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=4)
    print(f"[paddleocr] 完成，結果儲存至: {out_path}")

if __name__ == "__main__":
    BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    run(
        input_pdf=os.path.join(BASE_DIR, "data", "input", "sample.pdf"),
        output_dir=os.path.join(BASE_DIR, "data", "output", "ocr_paddleocr")
    )
