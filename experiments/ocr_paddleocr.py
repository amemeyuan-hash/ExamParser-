# experiments/ocr_paddleocr.py
# 環境：venv_paddleocr（Python 3.11.9）
# 安裝：pip install -r requirements_paddleocr.txt
#
# PaddleOCR 3.4.0 + paddlepaddle 3.3.1
# 繁體中文模型：lang='chinese_cht'
# 輸出含 bounding box 座標，可銜接 sort_blocks()

import os
import sys
import json

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))
from utils import sort_blocks

def run(input_pdf, output_dir):
    import fitz
    from paddleocr import PaddleOCR

    # chinese_cht = 繁體中文模型（PP-OCRv5 單一模型涵蓋繁簡）
    ocr = PaddleOCR(lang='chinese_cht')
    doc = fitz.open(input_pdf)
    pages_result = []

    for page_index in range(len(doc)):
        page = doc[page_index]
        mid_line = page.rect.width / 2

        # 頁面轉高解析度圖片（3x ≈ 216 DPI）
        mat = fitz.Matrix(3, 3)
        pix = page.get_pixmap(matrix=mat)

        # 存為暫存 PNG（PaddleOCR 3.x 接受路徑或 numpy array）
        os.makedirs(output_dir, exist_ok=True)
        tmp_img = os.path.join(output_dir, f"_tmp_page{page_index + 1}.png")
        pix.save(tmp_img)

        # OCR 辨識（PaddleOCR 3.x 使用 predict()）
        ocr_result = ocr.predict(tmp_img)
        os.remove(tmp_img)

        # PaddleOCR 3.x 回傳結構：OCRResult 物件（dict-like）
        #   dt_polys  : 四邊形座標列表，每筆為 [[x0,y0],[x1,y1],[x2,y2],[x3,y3]]
        #   rec_texts : 對應文字列表
        #   rec_scores: 對應信心度列表
        # 取 [0][0] 和 [2][2] 作為矩形的左上、右下（適用非歪斜文字）
        # 座標還原至 PDF 座標系（除以縮放倍率）
        scale = 3
        blocks = []
        if ocr_result:
            r = ocr_result[0]
            polys  = r['dt_polys']
            texts  = r['rec_texts']
            scores = r['rec_scores']
            for poly, text, confidence in zip(polys, texts, scores):
                x0 = poly[0][0] / scale
                y0 = poly[0][1] / scale
                x1 = poly[2][0] / scale
                y1 = poly[2][1] / scale
                blocks.append((x0, y0, x1, y1, text, confidence, 0))

        sorted_blocks = sort_blocks(blocks, mid_line)

        pages_result.append({
            "page": page_index + 1,
            "blocks": [
                {
                    "text": b[4],
                    "bbox": [round(v, 2) for v in b[:4]],
                    "confidence": round(b[5], 4)
                }
                for b in sorted_blocks
            ]
        })

    result = {
        "tool": "paddleocr",
        "version": "3.4.0",
        "lang": "chinese_cht",
        "pages": pages_result
    }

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
