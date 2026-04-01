# src/main.py
# 第二階段：Marker OCR 管線
# 第三階段：LaTeX 轉 Word 輸出
# 環境：venv_marker（Python 3.11.9）
#
# 單檔執行（預設路徑）：
#   python src/main.py --input data/input/sample.pdf
#
# 指定測試場次資料夾（結果自動存入 <run-dir>/<pdf檔名>/）：
#   python src/main.py --input data/input/sample.pdf --run-dir data/output/runs/20260331_01
#
# 直接從已有 JSON 輸出 Word（跳過 OCR）：
#   python src/main.py --json data/output/extracted_data.json --word
#
# 完整流程（OCR + Word 輸出）：
#   python src/main.py --input data/input/sample.pdf --word

import os
import sys
import json
import argparse

# 確保無論從哪個目錄執行，都能找到 src/ 模組
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from extractor import ExamExtractor

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    parser = argparse.ArgumentParser(description="台灣考卷 PDF 解析工具")
    parser.add_argument(
        "--input", type=str, default=None,
        help="PDF 檔案路徑（與 --json 二擇一）"
    )
    parser.add_argument(
        "--json", type=str, default=None,
        help="直接指定已有的 extracted_data.json（搭配 --word 跳過 OCR）"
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
    parser.add_argument(
        "--word", action="store_true",
        help="將 JSON 結果轉出為 Word (.docx) 文件（需安裝 python-docx, latex2mathml, lxml）"
    )
    parser.add_argument(
        "--output-word", type=str, default=None,
        help="Word 輸出路徑（預設與 JSON 同目錄，副檔名改為 .docx）"
    )
    parser.add_argument(
        "--layout-config", type=str, default=None,
        help="版型配置 YAML 路徑（e.g. layout_configs/NA114.yaml）；"
             "指定後可修正 SectionHeader 分節邏輯並自動標注 block role"
    )
    args = parser.parse_args()

    # ── 模式判斷 ──────────────────────────────────────────────────────────────

    # --json 模式：直接從現有 JSON 輸出 Word
    if args.json and not args.input:
        if not os.path.exists(args.json):
            print(f"找不到 JSON：{args.json}")
            return
        if args.word:
            _export_word(args.json, args.output_word, image_base_dir=BASE_DIR)
        else:
            print("提示：指定 --json 時請同時加上 --word 輸出 Word 文件。")
        return

    # --input 模式：OCR 提取（+ 可選 Word 輸出）
    if not args.input:
        args.input = os.path.join(BASE_DIR, "data", "input", "sample.pdf")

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

    # --word 需要圖片才能嵌入，自動開啟截圖
    if args.word and not figure_dir:
        figure_dir = os.path.join(os.path.dirname(json_path), "figures")

    print(f"開始解析: {args.input}")
    if figure_dir:
        print(f"Figure 截圖輸出至: {figure_dir}")

    layout_config = None
    if args.layout_config:
        from layout_config import LayoutConfig
        cfg_path = args.layout_config
        if not os.path.isabs(cfg_path):
            cfg_path = os.path.join(BASE_DIR, cfg_path)
        layout_config = LayoutConfig(cfg_path)
        print(f"版型配置：{cfg_path}")

    extractor = ExamExtractor(
        args.input,
        figure_output_dir=figure_dir,
        image_path_base=BASE_DIR,
        use_doclayout=args.doclayout,
        layout_config=layout_config,
    )
    data = extractor.extract_raw_data()

    os.makedirs(os.path.dirname(json_path), exist_ok=True)
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=4)

    total_blocks = sum(len(p["blocks"]) for p in data)
    print(f"解析完成：{len(data)} 頁，共 {total_blocks} 個區塊")
    print(f"結果存至: {json_path}")

    if args.word:
        _export_word(json_path, args.output_word, image_base_dir=BASE_DIR)


def _export_word(json_path, output_word_path, image_base_dir=None):
    """從 JSON 呼叫 ExamExporter 輸出 Word 文件。"""
    from exporter import ExamExporter

    if not output_word_path:
        base = os.path.splitext(json_path)[0]
        output_word_path = base + ".docx"

    print(f"轉換 Word 輸出中…")
    ExamExporter(
        json_path,
        output_word_path,
        image_base_dir=image_base_dir,
    ).export()


if __name__ == "__main__":
    main()
