# ExamParser — 台灣數學考卷 PDF 解析工具

將台灣掃描版數學考卷（PDF）自動化解析，提取繁體中文文字、LaTeX 數學公式及幾何圖形，輸出結構化 JSON 與 Word 文件，最終目標為 SQL 題庫入庫。

---

## 專案狀態

| 階段 | 說明 | 狀態 |
|------|------|------|
| Phase 1 | OCR 工具評估：選定 Marker（唯一支援繁中 + LaTeX + bbox） | ✅ 結案 |
| Phase 2 | Marker 整合至正式管線，輸出結構化 JSON | ✅ 結案 |
| Phase 3 | Word 輸出（python-docx + MathML）+ 版型配置機制 | ✅ 結案 |
| Phase 4 | Role 標注 + 題目實體化 + OCR 自動修正 | 🔄 進行中 |
| Phase 5 | SQL 題庫入庫 + 調用介面 | ⏳ 待規劃 |
| Phase 6 | 會考題本格式擴展 | ⏳ 待規劃 |

---

## 使用方式

**環境：** Python 3.11.9（`venv_marker`）

```bash
venv_marker\Scripts\activate

# 基本提取（輸出 extracted_data.json）
python src/main.py --input data/input/sample.pdf

# Word 輸出（自動截圖 + LaTeX 轉 OMML）
python src/main.py --input data/input/sample.pdf --word

# 套用版型配置（修正雙欄排序、自動標注 role）
python src/main.py --input data/input/sample.pdf --word --layout-config layout_configs/NA114.yaml

# 補建漏偵測幾何圖（DocLayout-YOLO）
python src/main.py --input data/input/sample.pdf --word --doclayout

# 從已有 JSON 執行 Phase 4（AI 分類 + OCR 驗證 + 實體聚合）
python src/main.py --json data/output/extracted_data.json --classify --verify --group

# OCR 自動修正（Vision AI 對照掃描圖，寫入 corrected_content 欄位）
python src/main.py --input data/input/sample.pdf --json data/output/extracted_data.json --verify --correct

# 輸出人工審核 Word（含 corrected_content diff 顯示）
python src/main.py --json data/output/extracted_data.json --review-word

# 視覺化偵錯（查看 block 標框結果）
python src/visualizer.py --input data/input/sample.pdf --run-dir data/output/runs/20260402_01
```

---

## 主要檔案

```
src/
├── main.py              CLI 入口（--input / --word / --classify / --group / --verify / --correct / --review-word）
├── extractor.py         Marker PdfConverter 管線，輸出結構化 JSON
├── exporter.py          JSON → Word；EntityReviewExporter → 審核 Word（含 diff 顯示）
├── layout_config.py     版型 YAML 解析（filter_ignored / apply_roles）
├── role_classifier.py   Phase 4：AI role 分類，注入 current_section context
├── entity_grouper.py    Phase 4：規則引擎聚合，STEM_REGEX 最終裁決，continuation 合併
├── content_verifier.py  Phase 4：AI OCR 品質審查，輸出 verification_report.json
├── ocr_corrector.py     Phase 4.5：Claude Vision 對照掃描圖自動修正 OCR 問題
├── utils.py             雙欄排序邏輯（sort_blocks）
└── visualizer.py        排版偵錯工具，在 PDF 上標框 + 序號

layout_configs/
└── NA114.yaml        NA114 版型配置（section_dividers、ignore_regions、decoration_patterns）

assets/
└── MML2OMML.XSL      Microsoft Office 官方 MathML→OMML XSLT（LaTeX 轉 Word 公式用）

data/
├── input/            測試用 PDF 樣本
└── output/runs/      測試場次輸出（每份樣本獨立子目錄）

experiments/          Phase 1 OCR 工具實驗腳本（歷史記錄）
written_record/       開發文件（進度、策略、測試報告、程式碼導覽）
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
        "image_path": null,
        "role": null
      },
      {
        "block_type": "Figure",
        "bbox": [x0, y0, x1, y1],
        "content": null,
        "image_path": "data/output/figures/figure_p1_0.png",
        "source": "doclayout",
        "related_block_index": 0,
        "related_content": "( )1.下圖是一個數學遊戲...",
        "role": null
      }
    ]
  }
]
```

`role` 欄位由 Phase 4 AI 填入（`question_stem` / `option` / `section` / `continuation` / `decoration` / `null`）。
`corrected_content` 欄位由 `--correct` 填入（Vision AI 修正後文字，原始 `content` 保留不動）。

---

## 開發文件

- [written_record/PROJECT_PROGRESS.md](written_record/PROJECT_PROGRESS.md) — 完整開發歷程與各階段計畫
- [written_record/CODEBASE_GUIDE.md](written_record/CODEBASE_GUIDE.md) — 程式碼架構與技術參考
- [written_record/TEST_REPORT.md](written_record/TEST_REPORT.md) — 多樣本測試結果（場次 #1–#7）
- [written_record/STRATEGY_NOTES.md](written_record/STRATEGY_NOTES.md) — 圖形偵測、版型配置、Form 塌縮策略評估
