# experiments/ocr_pymupdf4llm.py
# 環境：venv_pymupdf4llm
# 安裝：pip install -r requirements_pymupdf4llm.txt
#
# OCR 後端：rapidocr_onnxruntime（無需安裝 Tesseract，純 ONNX 模型）
# 注意：pymupdf4llm 會依序偵測 Tesseract > RapidOCR > PaddleOCR

import os
import sys
import json

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))
from utils import sort_blocks

def run(input_pdf, output_dir):
    import pymupdf4llm

    md_text = pymupdf4llm.to_markdown(
        input_pdf,
        force_ocr=True,      # 強制對所有頁面執行 OCR（掃描 PDF 必須開啟）
        show_progress=True,
    )

    result = {
        "tool": "pymupdf4llm",
        "ocr_backend": "rapidocr_onnxruntime",
        "raw_markdown": md_text,
        "pages": []
    }

    os.makedirs(output_dir, exist_ok=True)
    out_path = os.path.join(output_dir, "result.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=4)
    print(f"[pymupdf4llm] 完成，結果儲存至: {out_path}")

if __name__ == "__main__":
    BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    run(
        input_pdf=os.path.join(BASE_DIR, "data", "input", "sample.pdf"),
        output_dir=os.path.join(BASE_DIR, "data", "output", "ocr_pymupdf4llm")
    )
