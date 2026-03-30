# src/visualizer.py
# 第二階段：以 extracted_data.json 為資料來源，標註 Marker OCR 結果
#
# 資料流：
#   extracted_data.json（由 main.py 產出）
#       → 逐頁讀取 block bbox / block_type / 閱讀序號
#       → 在 PDF 上繪製色框 + 序號標籤
#       → 輸出 debug_visualization.pdf
#
# 使用方式：
#   python src/visualizer.py                          # 使用預設路徑
#   python src/visualizer.py --input a.pdf --json b.json --output c.pdf

import fitz
import json
import os
import argparse

# block_type → 框線顏色 (R, G, B)，值域 0~1
BLOCK_COLORS = {
    "ListItem":      (1,   0,   0  ),  # 紅
    "SectionHeader": (0,   0.6, 0  ),  # 綠
    "Figure":        (1,   0.5, 0  ),  # 橙
    "Table":         (0,   0.4, 1  ),  # 藍
    "Equation":      (0.6, 0,   1  ),  # 紫
    "Text":          (0.5, 0.3, 0  ),  # 棕
    "Form":          (0.5, 0.5, 0.5),  # 灰
}
DEFAULT_COLOR = (0.3, 0.3, 0.3)

TYPE_ABBREV = {
    "ListItem":      "LI",
    "SectionHeader": "SH",
    "Figure":        "FIG",
    "Table":         "TBL",
    "Equation":      "EQ",
    "Text":          "TXT",
    "Form":          "FORM",
}


def visualize_layout(input_pdf, json_path, output_pdf):
    with open(json_path, encoding="utf-8") as f:
        pages_data = json.load(f)

    doc = fitz.open(input_pdf)

    for page_data in pages_data:
        page_index = page_data["page"] - 1
        page = doc[page_index]
        mid_line = page.rect.width / 2

        # 繪製頁面中線（藍色，雙欄判斷基準）
        page.draw_line(
            fitz.Point(mid_line, 0),
            fitz.Point(mid_line, page.rect.height),
            color=(0, 0, 1), width=1
        )

        for i, block in enumerate(page_data["blocks"]):
            btype  = block["block_type"]
            x0, y0, x1, y1 = block["bbox"]
            rect   = fitz.Rect(x0, y0, x1, y1)
            color  = BLOCK_COLORS.get(btype, DEFAULT_COLOR)
            abbrev = TYPE_ABBREV.get(btype, btype)

            # 色框
            page.draw_rect(rect, color=color, width=1.5)

            # 序號 + 類型標籤（與框同色，標在左上角外側）
            label_y = max(y0 - 2, 8)  # 避免超出頁面頂端
            page.insert_text(
                (x0, label_y),
                f"#{i + 1} {abbrev}",
                fontsize=8,
                color=color,
            )

    doc.save(output_pdf)
    doc.close()
    print(f"視覺化完成：{output_pdf}")
    _print_legend()


def _print_legend():
    print("\n色碼說明：")
    labels = [
        ("LI  ListItem",      "紅"),
        ("SH  SectionHeader", "綠"),
        ("FIG Figure",        "橙"),
        ("TBL Table",         "藍"),
        ("EQ  Equation",      "紫"),
        ("TXT Text",          "棕"),
        ("FORM Form",         "灰"),
    ]
    for abbrev, color in labels:
        print(f"  {abbrev:<22} {color}")


if __name__ == "__main__":
    BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    parser = argparse.ArgumentParser(description="Marker OCR 結果視覺化工具")
    parser.add_argument(
        "--input",
        default=os.path.join(BASE_DIR, "data", "input", "sample.pdf"),
        help="PDF 原始檔路徑（預設：data/input/sample.pdf）"
    )
    parser.add_argument(
        "--json",
        default=os.path.join(BASE_DIR, "data", "output", "extracted_data.json"),
        help="extracted_data.json 路徑（預設：data/output/extracted_data.json）"
    )
    parser.add_argument(
        "--output",
        default=os.path.join(BASE_DIR, "data", "output", "debug_visualization.pdf"),
        help="標註後 PDF 輸出路徑（預設：data/output/debug_visualization.pdf）"
    )
    args = parser.parse_args()

    os.makedirs(os.path.dirname(args.output), exist_ok=True)

    if not os.path.exists(args.input):
        print(f"錯誤：找不到 PDF：{args.input}")
    elif not os.path.exists(args.json):
        print(f"錯誤：找不到 JSON：{args.json}")
        print("請先執行：python src/main.py --input <pdf路徑>")
    else:
        visualize_layout(args.input, args.json, args.output)
