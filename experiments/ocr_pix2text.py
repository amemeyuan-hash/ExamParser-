# experiments/ocr_pix2text.py
# 環境：venv_pix2text（Python 3.11.9）
# 安裝：pip install -r requirements_pix2text.txt
#
# 實驗定位：公式 OCR 專項測試，不做全頁文字辨識
# 測試策略：
#   ① 從 Marker result.json 取得 Equation block 的 bbox → 裁切 → recognize_formula()
#   ② 對整頁跑 recognize()，觀察 Pix2Text 自動偵測公式的能力
#   ③ 輸出 Marker LaTeX vs Pix2Text LaTeX 對照表

import os
import sys
import json

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def run(input_pdf, output_dir, marker_json):
    import fitz
    from pix2text import Pix2Text

    os.makedirs(output_dir, exist_ok=True)

    # 載入 Pix2Text（首次執行會從 HuggingFace 下載模型，約 2GB）
    p2t = Pix2Text()

    # 載入 Marker 的 Equation block bbox（作為公式區域的精確來源）
    with open(marker_json, encoding="utf-8") as f:
        marker_data = json.load(f)

    doc = fitz.open(input_pdf)
    scale = 3  # 渲染倍率（與 PaddleOCR 相同，確保解析度足夠）

    result = {
        "tool": "pix2text",
        "version": "1.1.6",
        "test_mode": "formula_focused",
        "pages": []
    }

    for page_data in marker_data["pages"]:
        page_index = page_data["page"] - 1
        page = doc[page_index]

        # 將整頁渲染為高解析度圖片
        mat = fitz.Matrix(scale, scale)
        pix = page.get_pixmap(matrix=mat)
        tmp_page_img = os.path.join(output_dir, f"_tmp_page{page_index + 1}.png")
        pix.save(tmp_page_img)

        page_result = {
            "page": page_data["page"],
            "formula_crops": [],   # ① Marker bbox 裁切 → recognize_formula()
            "full_page_formulas": []  # ② 整頁 recognize() 偵測到的公式
        }

        # ① 針對 Marker 標記的 Equation block 做精確裁切測試
        # 直接用 clip= 渲染指定區域，避免 fitz.Pixmap(pix, irect) 的 API 相容問題
        equation_blocks = [b for b in page_data["blocks"] if b["block_type"] == "Equation"]
        for i, block in enumerate(equation_blocks):
            x0, y0, x1, y1 = block["bbox"]
            pad = 5  # PDF 座標空間的 padding
            clip_rect = fitz.Rect(x0 - pad, y0 - pad, x1 + pad, y1 + pad)
            crop_pix = page.get_pixmap(matrix=mat, clip=clip_rect)
            crop_path = os.path.join(output_dir, f"_tmp_eq_p{page_index+1}_{i}.png")
            crop_pix.save(crop_path)

            try:
                latex = p2t.recognize_formula(crop_path)
            except Exception as e:
                latex = f"ERROR: {e}"

            # 從 Marker html 提取對照用 LaTeX
            marker_latex = block["html"]

            page_result["formula_crops"].append({
                "block_index": i,
                "bbox": block["bbox"],
                "pix2text_latex": latex,
                "marker_latex": marker_latex,
                "crop_image": os.path.basename(crop_path)
            })
            os.remove(crop_path)

        # ② 整頁跑 recognize()，只保留被判斷為公式的區塊
        try:
            full_results = p2t.recognize(tmp_page_img)
            # recognize() 回傳 list，每個元素含 type 與 text
            if isinstance(full_results, list):
                for item in full_results:
                    item_type = item.get("type", "")
                    if item_type in ("isolated", "embedding", "formula"):
                        page_result["full_page_formulas"].append({
                            "type": item_type,
                            "latex": item.get("text", ""),
                            "position": item.get("position", None)
                        })
            elif isinstance(full_results, dict):
                # 部分版本回傳 dict
                page_result["full_page_formulas"].append({
                    "type": "unknown_format",
                    "raw": str(full_results)[:500]
                })
        except Exception as e:
            page_result["full_page_formulas"].append({"error": str(e)})

        os.remove(tmp_page_img)
        result["pages"].append(page_result)

    doc.close()

    out_path = os.path.join(output_dir, "result.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=4)

    print(f"[pix2text] 完成，結果儲存至: {out_path}")
    _print_summary(result)


def _print_summary(result):
    """執行後在終端機印出對照摘要，方便快速核查辨識品質。"""
    print("\n=== 公式辨識對照 ===")
    for page in result["pages"]:
        print(f"\n--- 第 {page['page']} 頁 ---")
        if page["formula_crops"]:
            print(f"[Equation block 裁切測試]（共 {len(page['formula_crops'])} 個）")
            for crop in page["formula_crops"]:
                print(f"  Marker : {crop['marker_latex'][:80]}")
                print(f"  Pix2Text: {crop['pix2text_latex']}")
                print()
        else:
            print("  本頁無 Marker Equation block")
        if page["full_page_formulas"]:
            print(f"[全頁自動偵測公式]（共 {len(page['full_page_formulas'])} 個）")
            for f in page["full_page_formulas"]:
                print(f"  type={f.get('type')}  {str(f.get('latex',''))[:80]}")
        else:
            print("  全頁偵測：未偵測到獨立公式區塊")


if __name__ == "__main__":
    run(
        input_pdf=os.path.join(BASE_DIR, "data", "input", "sample.pdf"),
        output_dir=os.path.join(BASE_DIR, "data", "output", "ocr_pix2text"),
        marker_json=os.path.join(BASE_DIR, "data", "output", "ocr_marker", "result.json")
    )
