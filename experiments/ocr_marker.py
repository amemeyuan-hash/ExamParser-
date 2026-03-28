# experiments/ocr_marker.py
# 環境：venv_marker（Python 3.11.9）
# 安裝：pip install -r requirements_marker.txt
#
# Marker 1.10.2 + surya-ocr 0.17.1 + torch 2.11.0
# 使用新版 API：PdfConverter + create_model_dict
# JSONRenderer 輸出含 bbox 座標，MarkdownRenderer 輸出 Markdown

import os
import sys
import json

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

def run(input_pdf, output_dir):
    from marker.converters.pdf import PdfConverter
    from marker.models import create_model_dict
    from marker.output import text_from_rendered
    from marker.renderers.json import JSONRenderer

    os.makedirs(output_dir, exist_ok=True)

    # 載入所有模型（首次執行會從 HuggingFace 下載）
    model_dict = create_model_dict()

    # JSON 輸出（含 bbox 座標）
    converter = PdfConverter(artifact_dict=model_dict, renderer="marker.renderers.json.JSONRenderer")
    rendered = converter(input_pdf)

    result = {
        "tool": "marker",
        "version": "1.10.2",
        "pages": []
    }

    # 逐頁提取 bbox 與文字
    for page in rendered.children:
        page_blocks = []
        for block in page.children:
            page_blocks.append({
                "block_type": block.block_type,
                "bbox": block.bbox,
                "html": block.html,
            })
        result["pages"].append({
            "page": len(result["pages"]) + 1,
            "blocks": page_blocks
        })

    out_path = os.path.join(output_dir, "result.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=4)

    # 另存 Markdown（需使用 text_from_rendered，str(rendered) 只會輸出 Python 物件 repr）
    text, _, _ = text_from_rendered(rendered)
    md_path = os.path.join(output_dir, "result.md")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(text)

    print(f"[marker] 完成，結果儲存至: {output_dir}")

if __name__ == "__main__":
    BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    run(
        input_pdf=os.path.join(BASE_DIR, "data", "input", "sample.pdf"),
        output_dir=os.path.join(BASE_DIR, "data", "output", "ocr_marker")
    )
