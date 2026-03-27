# src/main.py
import os
import json
import argparse
from extractor import ExamExtractor

def main():
    # 設定 CLI 參數
    parser = argparse.ArgumentParser(description="台灣考卷 PDF 解析工具 - 第一階段")
    parser.add_argument("--input", type=str, help="PDF 檔案路徑", default="data/input/sample.pdf")
    args = parser.parse_args()

    # 檢查路徑
    if not os.path.exists(args.input):
        print(f"找不到檔案: {args.input}")
        return

    print(f"🚀 開始解析: {args.input}")
    
    # 執行提取
    extractor = ExamExtractor(args.input)
    data = extractor.extract_raw_data()

    # 確保輸出目錄存在
    os.makedirs("data/output", exist_ok=True)
    
    # 儲存 JSON
    output_path = "data/output/extracted_data.json"
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=4)

    print(f"✅ 解析完成！結果已存至: {output_path}")

if __name__ == "__main__":
    main()