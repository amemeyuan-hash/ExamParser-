# experiments/ocr_marker.py
# 環境：venv_marker
# 安裝：pip install -r requirements_marker.txt

import os
import sys
import json

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

def run(input_pdf, output_dir):
    from marker.convert import convert_single_pdf
    from marker.models import load_all_models

    models = load_all_models()
    full_text, images, metadata = convert_single_pdf(input_pdf, models)

    result = {
        "tool": "marker",
        "full_text": full_text,
        "metadata": metadata,
        "pages": []
    }

    os.makedirs(output_dir, exist_ok=True)
    out_path = os.path.join(output_dir, "result.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=4)

    # 另存 Markdown（Marker 主要輸出格式）
    md_path = os.path.join(output_dir, "result.md")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(full_text)

    print(f"[marker] 完成，結果儲存至: {output_dir}")

if __name__ == "__main__":
    BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    run(
        input_pdf=os.path.join(BASE_DIR, "data", "input", "sample.pdf"),
        output_dir=os.path.join(BASE_DIR, "data", "output", "ocr_marker")
    )
