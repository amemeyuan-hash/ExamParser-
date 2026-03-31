# ExamParser — 台灣數學考卷 PDF 解析工具

將台灣掃描版數學考卷（PDF）自動化解析，提取繁體中文文字、LaTeX 數學公式及幾何圖形，輸出為結構化 JSON，最終目標為 Word 文件。

---

## 專案狀態

**目前階段：Phase 3（LaTeX 轉 Word，待開始）**

| 階段 | 說明 | 狀態 |
|------|------|------|
| Phase 1 | OCR 工具評估：pymupdf4llm / PaddleOCR / Marker / Pix2Text | ✅ 完成，選定 Marker |
| Phase 2 | Marker 整合至正式管線，輸出結構化 JSON | ✅ 結案 |
| Phase 3 | LaTeX 轉 Word（python-docx + MathML） | ⏳ 待開始 |
| Phase 4 | AI 審查（題目邏輯檢查、錯誤標記） | ⏳ 待規劃 |

---

## 使用方式

**環境：** Python 3.11.9（`venv_marker`）

```bash
venv_marker\Scripts\activate

# 基本提取（輸出 extracted_data.json）
python src/main.py --input data/input/sample.pdf

# 同時截取圖片
python src/main.py --input data/input/sample.pdf --figures

# 測試場次模式（每份樣本獨立輸出目錄）
python src/main.py --input data/input/sample.pdf --run-dir data/output/runs/20260331_01

# 視覺化偵錯（查看 Marker 標框結果）
python src/visualizer.py --input data/input/sample.pdf --run-dir data/output/runs/20260331_01
```

---

## 主要檔案

```
src/
├── main.py          CLI 入口，接受 --input / --figures / --run-dir
├── extractor.py     Marker PdfConverter 管線，輸出結構化 JSON
├── visualizer.py    排版偵錯工具，在 PDF 上標框 + 序號
└── utils.py         雙欄排序邏輯（sort_blocks）

data/
├── input/           測試用 PDF 樣本
└── output/
    └── runs/        測試場次輸出（每份樣本獨立子目錄）

experiments/         Phase 1 OCR 工具實驗腳本（歷史記錄）
written_record/      開發文件（進度、策略、測試報告、程式碼導覽）
```

---

## 輸出格式（extracted_data.json）

```json
[
  {
    "page": 1,
    "blocks": [
      {
        "block_type": "ListItem",
        "bbox": [x0, y0, x1, y1],
        "content": "( )1. 下列何者...",
        "image_path": null
      },
      {
        "block_type": "Figure",
        "bbox": [x0, y0, x1, y1],
        "content": null,
        "image_path": "data/output/figures/figure_p1_0.png",
        "source": "marker",
        "related_block_index": 0,
        "related_content": "( )1.下圖是一個數學遊戲..."
      }
    ]
  }
]
```

---

## 開發文件

- [written_record/PROJECT_PROGRESS.md](written_record/PROJECT_PROGRESS.md) — 完整開發歷程與決策記錄
- [written_record/CODEBASE_GUIDE.md](written_record/CODEBASE_GUIDE.md) — 程式碼架構與技術參考
- [written_record/TEST_REPORT.md](written_record/TEST_REPORT.md) — 多樣本測試結果
- [written_record/STRATEGY_NOTES.md](written_record/STRATEGY_NOTES.md) — 圖形偵測改善策略評估
