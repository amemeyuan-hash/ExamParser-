# src/main.py
# 第二階段：Marker OCR 管線
# 環境：venv_marker（Python 3.11.9）
# 執行：python src/main.py --input data/input/sample.pdf

import os
import sys
import json
import argparse

# 確保無論從哪個目錄執行，都能找到 src/ 模組
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from extractor import ExamExtractor

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    parser = argparse.ArgumentParser(description="台灣考卷 PDF 解析工具 - 第二階段（Marker OCR）")
    parser.add_argument(
        "--input", type=str,
        default=os.path.join(BASE_DIR, "data", "input", "sample.pdf"),
        help="PDF 檔案路徑"
    )
    parser.add_argument(
        "--output", type=str,
        default=os.path.join(BASE_DIR, "data", "output", "extracted_data.json"),
        help="JSON 輸出路徑"
    )
    parser.add_argument(
        "--figures", action="store_true",
        help="截取 Figure 圖片並儲存至 data/output/figures/"
    )
    args = parser.parse_args()

    if not os.path.exists(args.input):
        print(f"找不到檔案: {args.input}")
        return

    figure_dir = None
    if args.figures:
        figure_dir = os.path.join(BASE_DIR, "data", "output", "figures")

    print(f"開始解析: {args.input}")
    if figure_dir:
        print(f"Figure 截圖輸出至: {figure_dir}")

    extractor = ExamExtractor(args.input, figure_output_dir=figure_dir, image_path_base=BASE_DIR)
    data = extractor.extract_raw_data()

    os.makedirs(os.path.dirname(args.output), exist_ok=True)
    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=4)

    total_blocks = sum(len(p["blocks"]) for p in data)
    print(f"解析完成：{len(data)} 頁，共 {total_blocks} 個區塊")
    print(f"結果存至: {args.output}")


if __name__ == "__main__":
    main()
