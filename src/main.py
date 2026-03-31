# src/main.py
# 第二階段：Marker OCR 管線
# 環境：venv_marker（Python 3.11.9）
#
# 單檔執行（預設路徑）：
#   python src/main.py --input data/input/sample.pdf
#
# 指定測試場次資料夾（結果自動存入 <run-dir>/<pdf檔名>/）：
#   python src/main.py --input data/input/sample.pdf --run-dir data/output/runs/20260331_01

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
        "--run-dir", type=str, default=None,
        help="測試場次根目錄（e.g. data/output/runs/20260331_01）。"
             "指定後，輸出路徑自動設為 <run-dir>/<pdf檔名>/extracted_data.json，"
             "圖片存至 <run-dir>/<pdf檔名>/figures/，並自動開啟圖片截取。"
    )
    parser.add_argument(
        "--output", type=str, default=None,
        help="JSON 輸出路徑（未指定 --run-dir 時使用，預設 data/output/extracted_data.json）"
    )
    parser.add_argument(
        "--figures", action="store_true",
        help="截取 Figure 圖片（未使用 --run-dir 時需明確指定）"
    )
    parser.add_argument(
        "--doclayout", action="store_true",
        help="啟用 DocLayout-YOLO 補建 Figure（需安裝 doclayout-yolo）"
    )
    args = parser.parse_args()

    if not os.path.exists(args.input):
        print(f"找不到檔案: {args.input}")
        return

    # 解析輸出路徑
    pdf_stem = os.path.splitext(os.path.basename(args.input))[0]

    if args.run_dir:
        sample_dir = os.path.join(args.run_dir, pdf_stem)
        json_path  = os.path.join(sample_dir, "extracted_data.json")
        figure_dir = os.path.join(sample_dir, "figures")
    else:
        json_path  = args.output or os.path.join(BASE_DIR, "data", "output", "extracted_data.json")
        figure_dir = os.path.join(BASE_DIR, "data", "output", "figures") if args.figures else None

    print(f"開始解析: {args.input}")
    if figure_dir:
        print(f"Figure 截圖輸出至: {figure_dir}")

    extractor = ExamExtractor(
        args.input,
        figure_output_dir=figure_dir,
        image_path_base=BASE_DIR,
        use_doclayout=args.doclayout,
    )
    data = extractor.extract_raw_data()

    os.makedirs(os.path.dirname(json_path), exist_ok=True)
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=4)

    total_blocks = sum(len(p["blocks"]) for p in data)
    print(f"解析完成：{len(data)} 頁，共 {total_blocks} 個區塊")
    print(f"結果存至: {json_path}")


if __name__ == "__main__":
    main()
