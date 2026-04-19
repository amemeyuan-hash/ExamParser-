# ExamParser — 台灣數學考卷 PDF 解析工具

將台灣掃描版數學考卷（PDF）自動化解析，提取繁體中文文字、LaTeX 數學公式及幾何圖形，輸出結構化 JSON 與 Word 文件，最終目標為 SQL 題庫入庫。

---

## 專案狀態

| 階段    | 說明                                                                | 狀態      |
| ------- | ------------------------------------------------------------------- | --------- |
| Phase 1 | OCR 工具評估：選定 Marker（唯一支援繁中 + LaTeX + bbox）            | ✅ 結案   |
| Phase 2 | Marker 整合至正式管線，輸出結構化 JSON                              | ✅ 結案   |
| Phase 3 | Word 輸出（python-docx + MathML）+ 版型配置機制                     | ✅ 結案   |
| Phase 4 | Role 標注 + 題目實體化 + OCR 自動修正 + 多源交叉驗證 + Section 標記 | ✅ 結案   |
| Phase 5 | SQL 題庫入庫 + 調用介面                                             | ⏳ 待規劃 |
| Phase 6 | 會考題本格式擴展                                                    | ⏳ 待規劃 |

---

## 使用方式

**環境：** Python 3.11.9（`venv_marker`）

```bash
venv_marker\Scripts\activate

# 基本提取（輸出 extracted_data.json，含 section_id / section_label）
python src/main.py --input data/input/sample.pdf

# NA114 版型：套用版型配置 + 完整 Phase 4 管線
python src/main.py --input data/input/sample1(NA114).pdf \
  --layout-config layout_configs/NA114.yaml \
  --classify --verify --correct --group --review-word

# HA114 / M 版型：有外框選擇題，需 --rescue-forms，不加 --layout-config
python src/main.py --input data/input/sample2(HA114).pdf \
  --rescue-forms --classify --verify --correct --group --vision-rebuild --review-word

# 補建漏偵測幾何圖（DocLayout-YOLO，適用 NA114figure 樣本）
python src/main.py --input data/input/sample5(NA114figure).pdf --word --doclayout

# 沿用既有 JSON，只重跑 group + review-word（不重跑 OCR）
python src/main.py \
  --json data/output/runs/20260417_01/sample2(HA114)/extracted_data.json \
  --group --review-word

# 多源交叉驗證（需先執行 --group；需 --input 提供 PDF）
python src/main.py \
  --json data/output/runs/20260417_01/sample2(HA114)/extracted_data.json \
  --input data/input/sample2(HA114).pdf \
  --group --vision-rebuild --review-word

# 視覺化偵錯（查看 block 標框結果）
python src/visualizer.py --input data/input/sample.pdf --run-dir data/output/runs/20260402_01
```

---

## 主要檔案

```
src/
├── main.py                  CLI 入口（--input / --word / --rescue-forms / --classify / --group / --verify / --correct / --vision-rebuild / --review-word）
├── extractor.py             Marker PdfConverter 管線，輸出結構化 JSON（含 section_id / section_label）
├── exporter.py              JSON → Word；EntityReviewExporter → 審核 Word（含 section Heading 2、diff 顯示）
├── layout_config.py         版型 YAML 解析（filter_ignored / apply_roles）
├── role_classifier.py       Phase 4：AI role 分類，注入 current_section context
├── entity_grouper.py        Phase 4：規則引擎聚合，STEM_REGEX 最終裁決，continuation 合併，section_id 傳遞
├── content_verifier.py      Phase 4：AI OCR 品質審查，輸出 verification_report.json
├── ocr_corrector.py         Phase 4.5：Claude Vision 對照掃描圖自動修正 OCR 問題
├── form_rescuer.py          Phase 4：Form 塌縮補救（整塊截圖 → Vision → 展開 blocks）
├── page_vision_rebuilder.py Phase 4.6：整頁 Vision 重建，偵測問題頁並輸出結構化題目 JSON
├── result_arbiter.py        Phase 4.6：多源交叉驗證 + AI 信心度評鑑，覆寫 question_entities.json
├── utils.py                 雙欄排序（sort_blocks）+ Section 標記（assign_section_ids）
└── visualizer.py            排版偵錯工具，在 PDF 上標框 + 序號

layout_configs/
└── NA114.yaml        NA114 版型配置（section_dividers、ignore_regions、decoration_patterns）
                      ⚠️ 僅適用 NA114 格式；HA114 / M 版請勿套用（y_max 過濾會誤刪合法內容）

assets/
└── MML2OMML.XSL      Microsoft Office 官方 MathML→OMML XSLT（LaTeX 轉 Word 公式用）

data/`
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
        "role": null,
        "section_id": 1,
        "section_label": "一、選擇題"
      },
      {
        "block_type": "Figure",
        "bbox": [x0, y0, x1, y1],
        "content": null,
        "image_path": "data/output/figures/figure_p1_0.png",
        "source": "doclayout",
        "related_block_index": 0,
        "related_content": "( )1.下圖是一個數學遊戲...",
        "role": null,
        "section_id": 1,
        "section_label": "一、選擇題"
      }
    ]
  }
]
```

- `role` 欄位由 Phase 4 AI 填入（`question_stem` / `option` / `section` / `continuation` / `decoration` / `null`）
- `corrected_content` 欄位由 `--correct` 填入（Vision AI 修正後文字，原始 `content` 保留不動）
- `section_id` / `section_label` 由 Phase 4.7 `assign_section_ids()` 填入（每個 block 都有，Phase 5 SQL composite key 用）

---

## 開發文件

- [written_record/PROJECT_PROGRESS.md](written_record/PROJECT_PROGRESS.md) — 完整開發歷程與各階段計畫
- [written_record/CODEBASE_GUIDE.md](written_record/CODEBASE_GUIDE.md) — 程式碼架構與技術參考
- [written_record/TEST_REPORT.md](written_record/TEST_REPORT.md) — 多樣本測試結果（場次 #1–#10）
- [written_record/STRATEGY_NOTES.md](written_record/STRATEGY_NOTES.md) — 圖形偵測、版型配置、Form 塌縮策略評估
