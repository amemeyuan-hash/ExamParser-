# 程式碼導覽：台灣考卷 PDF 解析工具

> 本文件說明各階段的程式碼架構、每個檔案的功能，以及使用到的 Python 模組。
> 目前所在分支：`ocr-experiment`（Phase 3 結案，Phase 4 待開始）

---

## 一、整體執行流程

```
使用者在終端機輸入指令
        │
        ▼
  main.py  ←── 接收 --input / --json / --word / --layout-config / --classify / --verify / --correct / --group / --review-word
        │
        ├─ [--layout-config] LayoutConfig（layout_config.py）
        │     └─ 解析版型 YAML，提供 section_dividers / filter_ignored / apply_roles
        │
        ▼
  ExamExtractor（extractor.py）  ← [--input 模式]
        │  Marker PdfConverter → 遞迴解析 → 雙欄排序 → apply_roles → 圖片截取
        └─ 輸出 extracted_data.json
        │
        ▼
  [--word] ExamExporter（exporter.py）
        └─ LaTeX → OMML，圖片嵌入，輸出 extracted_data.docx
        │
        ▼
  [--classify] RoleClassifier（role_classifier.py）  ← Phase 4
        │  AI 填入 role（附帶 current_section context）
        │  覆寫 extracted_data.json
        │
        ▼
  [--verify] ContentVerifier（content_verifier.py）  ← Phase 4（選用）
        │  AI 偵測 OCR 問題，輸出 verification_report.json
        │
        ▼
  [--correct] OcrCorrector（ocr_corrector.py）  ← Phase 4.5（選用，需 --input）
        │  Claude Vision 截取 bbox 局部圖，對照 OCR 文字修正
        │  修正結果寫入 corrected_content，原始 content 保留
        │
        ▼
  [--group] EntityGrouper（entity_grouper.py）  ← Phase 4
        │  STEM_REGEX 裁決邊界，continuation 合併，輸出 question_entities.json
        │
        ▼
  [--review-word] EntityReviewExporter（exporter.py）  ← Phase 4（選用）
        └─ 人工審核 Word（含 OCR 問題標注 + corrected_content diff 顯示）
```

---

## 二、檔案說明

### `src/main.py` — 程式進入點

**功能：** 接收使用者輸入、呼叫提取器、儲存結果。

**CLI 參數：**

```bash
python src/main.py --input data/input/sample.pdf
python src/main.py --input data/input/sample.pdf --word
python src/main.py --input data/input/sample.pdf --run-dir data/output/runs/20260331_01
python src/main.py --json data/output/extracted_data.json --word
```

| 參數 | 說明 |
|------|------|
| `--input` | PDF 路徑（與 `--json` 二擇一） |
| `--json` | 直接指定已有 JSON，跳過 OCR |
| `--figures` | 開啟圖片截取，輸出 PNG 至 `figures/` 子目錄 |
| `--run-dir` | 測試場次根目錄；自動路由輸出至 `<run-dir>/<pdf檔名>/` |
| `--doclayout` | 啟用 DocLayout-YOLO 補建 Figure |
| `--word` | 輸出 Word 文件（ExamExporter） |
| `--output-word` | 指定 Word 輸出路徑 |
| `--layout-config` | 版型配置 YAML 路徑 |
| `--classify` | Phase 4：AI role 分類（需 ai_config.yaml） |
| `--verify` | Phase 4：AI OCR 品質審查，輸出 verification_report.json |
| `--correct` | Phase 4.5：Claude Vision 自動修正 OCR 問題，寫入 corrected_content（需 --input） |
| `--group` | Phase 4：規則引擎聚合，輸出 question_entities.json |
| `--review-word` | Phase 4：輸出人工審核 Word（含 corrected_content diff；不帶路徑則自動命名） |
| `--ai-config` | AI API 設定 YAML 路徑（預設 `ai_config.yaml`） |

---

### `src/extractor.py` — 核心提取邏輯

**第二階段重寫完成（2026-03-30）**，以 Marker PdfConverter 管線取代舊有 `get_text("blocks")` 邏輯。

**核心方法：**

| 方法 | 說明 |
|------|------|
| `_get_model_dict()` | 延遲載入 Marker 模型，避免 import 時佔用記憶體 |
| `_flatten_block(block)` | 遞迴展開 `ListGroup → ListItem`，過濾 PageHeader/PageFooter |
| `_html_to_text(html)` | inline `<math>` 轉 `$...$`，block `<math>` 轉 `$$...$$`，移除其他 HTML 標籤 |
| `_supplement_figures(flat_blocks, page)` | 整合三個來源補建未偵測圖形（見下方說明） |
| `_supplement_figures_doclayout(page, page_area, existing_rects)` | DocLayout-YOLO ML 補建（需 `use_doclayout=True`） |
| `_extract_figures(flat_blocks, page, page_index)` | 以 Figure bbox + 8pt padding 呼叫 `page.get_pixmap(clip=)` 截圖（排序後執行，clamp 至頁面邊界） |
| `_associate_figures(blocks)` | 為每個 Figure 找最近題目；前一個為結構性 block 則改取後一個 |
| `_is_covered_by(rect, existing_rects)` | 判斷矩形是否已被現有 Figure 覆蓋（覆蓋率 ≥ 50%） |

**`_supplement_figures()` — 三個補建來源：**

| 來源 | 方法 | 對掃描 PDF | source 欄位 |
|------|------|-----------|------------|
| `pymupdf_img` | `page.get_images()` 取嵌入點陣圖 | ❌ 只有全頁底圖，過濾後結果為 0 | `"pymupdf_img"` |
| `pymupdf_draw` | `page.get_drawings()` 取向量路徑外框 | ❌ 掃描 PDF 無向量路徑，回傳空列表 | `"pymupdf_draw"` |
| `doclayout` | DocLayout-YOLO 模型推理 | ✅ 可偵測圖形區域 | `"doclayout"` |

- 來源一、二保留（對數位原生 PDF 有效），掃描考卷輸出 0 補建屬預期行為
- 來源三（DocLayout-YOLO）需傳入 `use_doclayout=True` 才啟用，模型採 lazy loading

**DocLayout-YOLO 技術細節：**
- 套件：`doclayout-yolo`（Ultralytics YOLOv10 架構，DocStructBench 訓練集）
- 模型：`juliozhao/DocLayout-YOLO-DocStructBench`（首次執行自動下載 ~100 MB）
- 信心度閾值：`conf=0.3`（低門檻，配合 `_is_covered_by()` 去重）
- 偵測標籤：只取 `"figure"` / `"picture"`（大小寫無關），其他標籤略過
- 座標轉換：1x fitz 渲染 → pixel bbox × (page.rect / pix.size) → PDF 座標

**輸出格式（每一頁）：**

```json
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
      "related_block_index": 1,
      "related_content": "( )1.下圖是一個數學遊戲...",
      "role": null
    }
  ]
}
```

**欄位說明：**

| 欄位 | 所有 block | 僅 Figure | 說明 |
|------|:---------:|:---------:|------|
| `block_type` | ✅ | ✅ | Marker 語意分類 |
| `bbox` | ✅ | ✅ | `[x0, y0, x1, y1]`，PDF 標準座標系 |
| `content` | ✅ | — | 純文字（含 LaTeX `$...$`）；Figure 固定為 `null` |
| `image_path` | — | ✅ | 相對於專案根目錄的 PNG 路徑；未開啟截圖時為 `null` |
| `source` | — | ✅ | `"marker"`、`"pymupdf_img"`、`"pymupdf_draw"`、`"doclayout"` |
| `related_block_index` | — | ✅ | 關聯題目在同頁 `blocks` 陣列中的索引 |
| `related_content` | — | ✅ | 關聯題目 `content` 前 60 字（供快速人工核查） |
| `role` | ✅ | ✅ | Phase 4 AI 填入的語意角色（現為 `null`，見下方說明） |
| `ocr_issues` | — | — | Phase 4 `--verify` 附加的診斷欄位（`issues[]` + `note`） |
| `corrected_content` | — | — | Phase 4.5 `--correct` 寫入的修正後文字；原始 `content` 保留不動 |

**`role` 欄位預定值（Phase 4 填入）：**

| 值 | 意義 |
|----|------|
| `"question_stem"` | 題幹（含題號） |
| `"option"` | 選項（A/B/C/D） |
| `"section"` | 章節標題 |
| `"decoration"` | 裝飾文字（年班號、評分說明等） |
| `"figure"` | 圖片 |
| `"equation"` | 獨立公式 |
| `null` | 未分類（預設值） |

**已知 Marker OCR 限制（非 extractor.py 問題）：**

| 問題 | 說明 |
|------|------|
| 選項文字偶有遺漏 | 緊密版面區塊的辨識失準，原始 `block.html` 就已缺漏 |
| 簡單方程式無 LaTeX | MFD 只標記有分數/根號結構的公式，線性方程式不在偵測範圍 |
| 有外框區塊塌縮為 Form | 選擇題外加框線 → 整區被判為單一 Form block（sample2/4） |
| 小型幾何圖未偵測 | 寬高 < ~120pt 的圖形低於 Marker 偵測門檻（sample5） |

**已修正（第三階段）：**

- `_html_to_text()` 表格數字歧義：`</td>` → `' | '`，`</tr>` → `'\n'`，數字不再黏連。

---

### `src/visualizer.py` — 排版偵錯視覺化工具

**第二階段更新（2026-03-30）**：從 `extracted_data.json` 讀取 Marker OCR 結果，不重跑 Marker（避免 ~8 分鐘等待）。

**使用方式：**

```bash
# 指定 PDF 與 JSON（手動路徑）
python src/visualizer.py --input data/input/sample.pdf --json data/output/extracted_data.json

# 使用 run-dir（自動路由）
python src/visualizer.py --input data/input/sample3.pdf --run-dir data/output/runs/20260331_01
```

**視覺化色碼：**

| 顏色 | block_type | 說明 |
|------|-----------|------|
| 紅 | ListItem | — |
| 綠 | SectionHeader | — |
| 橙 | Figure | Marker 原生偵測 |
| 粉紅 | Figure (source=pymupdf_img) | PyMuPDF get_images 補建 |
| 黃綠 | Figure (source=pymupdf_draw) | PyMuPDF get_drawings 補建 |
| 青 | Figure (source=doclayout) | DocLayout-YOLO 補建 |
| 藍 | Table | — |
| 紫 | Equation | — |
| 棕 | Text | — |
| 灰 | Form | — |

---

### `src/utils.py` — 雙欄排序工具

**功能：** 解決台灣考卷雙欄排版問題。直接讀取 PDF 文字流，左欄第一行會和右欄第一行交錯，閱讀順序會錯亂。此函式將區塊重新分類排序。

**函式簽名：**

```python
sort_blocks(blocks, mid_line, section_dividers=None)
```

**`section_dividers` 參數：**

| 值 | 行為 |
|----|------|
| `None`（預設） | 所有 `SectionHeader` block 都升為 full_width 分節點（向後相容） |
| `set()`（空集合） | 沒有 SectionHeader 作為分節點；僅幾何跨欄 block 才升為 full_width |
| `{"一、選擇題", ...}` | 只有 content 完全匹配集合內字串的 SectionHeader 才升為 full_width |

**排序邏輯：**

```
頁面所有區塊
     │
     ├─ 幾何跨欄（x0 < mid-10 且 x1 > mid+10）？→ full_width
     ├─ block_type == SectionHeader 且符合 section_dividers 規則？→ full_width
     ├─ 在中線左側（x1 ≤ mid+10）？→ left_col
     └─ 其他？→ right_col

以 full_width 區塊的 Y 座標作為分節點，將頁面切成多個區段：
每個區段 = [full_width 標題] → 左欄（按Y軸）→ 右欄（按Y軸）
```

**設計演進（2026-04-01）：**
- 初版：SectionHeader 無條件升為 full_width
- B+A 修正：同上（所有 SectionHeader = full_width），解決章節標題夾在題目中間的問題
- 版型配置修正：改為 `section_dividers` 控制，避免「右欄 SectionHeader 切斷左欄題目」regression。
  NA114 範例：`三、計算題`（y=362，右欄）若成為分節點，會把左欄 Q5-Q8（y=463..828）推到計算題後面；使用空 `section_dividers` 後，自然左欄 → 右欄的順序即正確。

**視覺化範例：**

```
┌────────────────────────────────┐
│        [大標題A - 全欄]         │  ← 區段一開始
├───────────────┬────────────────┤
│ 第1題 ...     │ 第11題 ...     │
│ 第2題 ...     │ 第12題 ...     │
├───────────────┴────────────────┤
│      [分節標題B - 全欄]         │  ← 區段二開始
├───────────────┬────────────────┤
│ 第3題 ...     │ 第13題 ...     │
└───────────────┴────────────────┘

輸出順序：大標題A → 第1題 → 第2題 → 第11題 → 第12題
         → 分節標題B → 第3題 → 第13題
```

---

### `src/layout_config.py` — 版型配置解析器

**第三階段新增（2026-04-01）**：解析人工編寫的版型 YAML，提供排序控制與 role 標注。

**類別：** `LayoutConfig(config_path)`

| 屬性 / 方法 | 說明 |
|------------|------|
| `section_dividers` → `set` | 作為 `sort_blocks` full_width 分節點的 content 字串集合 |
| `ignore_y_max` → `float \| None` | 頁首忽略區域的 Y 上限（`y0 < y_max` 的 block 過濾掉） |
| `filter_ignored(flat_blocks)` | 移除頁首等忽略區域的 block（以 bbox[1] 判斷） |
| `apply_roles(blocks)` | 依 config 規則設定 `role` 欄位（`"section"` / `"decoration"`），不覆蓋已有值 |

**`apply_roles()` 規則：**

| block_type | 條件 | 設定 role |
|-----------|------|----------|
| `SectionHeader` | 任何 SectionHeader | `"section"` |
| `Text` / `ListItem` | content 匹配 `subsection_pattern` regex | `"section"` |
| `Text` / `ListItem` | content 含任一 `decoration_patterns` 字串 | `"decoration"` |
| `Form` | content 含任一 `decoration_patterns` 字串 | `"decoration"` |

**依賴：** `pyyaml`（`pip install pyyaml`）

**版型 YAML 格式（`layout_configs/NA114.yaml` 範例）：**

```yaml
version: "NA114"
layout:
  type: "dual_column"
ignore_regions:
  - name: "page_header"
    y_max: 80
section_dividers: []          # NA114 無跨欄 SectionHeader 需要作為分節點
decoration_patterns:
  - "年___班"
  - "答對題數"
subsection_pattern: "^\\d+-\\d+"   # 匹配 "1-1 二元一次方程式"
```

---

### `src/exporter.py` — Word 輸出模組

**第三階段新增（2026-04-01）**；Phase 4 新增 `EntityReviewExporter`（2026-04-03）。

**類別：**

**`ExamExporter`** — 從 `extracted_data.json` 輸出正式 Word 文件

| 方法 | 說明 |
|------|------|
| `export()` | 主入口，載入 JSON → 設定文件 → 逐頁渲染 → 存檔 |
| `_group_into_question_units(blocks)` | 依題幹 regex 將 blocks 分組，保持整題在同頁 |
| `_add_text_paragraph(doc, content, keep_next)` | 解析 `$...$` / `$$...$$`，文字 run + OMML 公式交替輸出 |
| `_latex_to_omml(latex)` | LaTeX → MathML（latex2mathml）→ OMML（MML2OMML.XSL） |
| `_add_figure(doc, block, keep_next)` | 依 bbox pt 比例縮放插入圖片，最大寬度 240pt（≈8.5cm） |
| `_add_section_header(doc, content)` | Heading 2 樣式，段前 12pt 空間 |
| `_add_form(doc, block, keep_next)` | 面積比 ≥ 25% 輸出 Form 塌縮警告，否則正常文字輸出 |

**`EntityReviewExporter`** — 從 `question_entities.json` 輸出人工審核 Word

| 方法 | 說明 |
|------|------|
| `export()` | 主入口，依頁分節，逐 entity 渲染 |
| `_render_entity(doc, e)` | 題號標題 + stem_text + 選項 + 圖片 + OCR 問題紅字備注 + corrected_content diff |
| `_add_text(doc, content, keep_next, corrected)` | 文字段落；若 `corrected` 與 `content` 不同，輸出【原始】灰色刪除線 + 【修正】綠色粗體 |
| `_collect_issues(e)` | 蒐集 entity 內所有 block 的 `ocr_issues.note` |

**依賴：**
- `python-docx`、`latex2mathml`、`lxml`、`assets/MML2OMML.XSL`

**題目完整性保護（keep_with_next）：**
- 題幹偵測 regex：`^[（(）)\s]*\d+[\.\．]`
- 每遇到新題幹 → 開啟新群組；SectionHeader → 單獨成組

---

### `src/role_classifier.py` — AI Role 分類（Phase 4）

**第四階段新增（2026-04-02，修正 2026-04-03）**

**類別：** `RoleClassifier(config_path)`

| 方法 | 說明 |
|------|------|
| `classify_page(blocks)` | 對一頁 blocks 填入 role；Figure/Equation 直接推斷，其餘送 AI |
| `classify_all(pages)` | 逐頁呼叫 classify_page，顯示進度 |
| `_call_api(items)` | 呼叫 Anthropic API，防禦性解析 JSON（擷取 `[...]` 範圍） |

**關鍵設計：**
- `current_section` 注入：掃描同頁已有 `role="section"` 的 blocks，追蹤當前題型區段，隨每個 block 一起送 AI
- 解決問題：填充題 / 計算題無 `( )` 格式 → AI 不知所措 → `role: null`；注入 section context 後 AI 正確分類
- role 值域：`question_stem / option / section / continuation / decoration`（`continuation` 為 Phase 4 新增）
- `confidence < threshold`（預設 0.7）→ `needs_review = True`

**SYSTEM_PROMPT 關鍵規則：**
- `question_stem` 必要條件：以阿拉伯數字 + 句點開頭
- `continuation`：不以題號開頭但語意承接前一題（OCR 碎片）
- 每個 block 必須有 role，不得回傳 null

---

### `src/entity_grouper.py` — 題目實體聚合（Phase 4）

**第四階段新增（2026-04-02，修正 2026-04-03）**

**類別：** `EntityGrouper()`

**`group(pages)` 方法邏輯：**

```
對每個 block：
  section / decoration → 跳過
  AI 標 question_stem 但不符合 STEM_REGEX → 強制降級為 continuation（雙重驗證）
  continuation → 文字合併至 current.stem_text，block 存入 continuations[]
  STEM_REGEX 通過 → 開新題目實體
  option → 歸入 options[]
  figure → 歸入 figures[]
  equation → 歸入 equations[]
  其他 → 歸入 extra[]
```

**entity 輸出結構：**

| 欄位 | 說明 |
|------|------|
| `question_no` | 從 stem content 解析的題號 |
| `page` | 題幹所在頁 |
| `stem` | 原始 block dict（保留 bbox 供溯源） |
| `stem_text` | 合併 continuation 後的完整題幹文字（Phase 5 SQL 入庫用） |
| `options` | 選項 blocks |
| `figures` | 圖片 blocks |
| `equations` | 公式 blocks |
| `continuations` | OCR 碎片化接續 blocks（已合併至 stem_text） |
| `extra` | role=null 未分類 blocks |
| `has_review` | 任一 block needs_review=True |

---

### `src/content_verifier.py` — AI OCR 品質審查（Phase 4）

**第四階段新增（2026-04-02）**

**類別：** `ContentVerifier(config_path)`

| 方法 | 說明 |
|------|------|
| `verify_page(blocks)` | 對一頁 blocks 送 AI 審查，有問題的附加 `ocr_issues` 欄位 |
| `verify_all(pages)` | 逐頁呼叫，顯示進度 |
| `build_report(pages)` | 整理有問題的 block 清單，輸出 verification_report.json |

**偵測項目：** `missing_char`（缺字）/ `broken_latex`（LaTeX 殘缺）/ `incomplete_question`（題目截斷）

**不修改 content**，只附加診斷欄位，供人工審閱。

sample1 測試結果：15 個 block 有問題，包含 LaTeX 缺 +/- 符號、`(B) ∠` → 應為 `(B) 乙`、負號缺漏。

---

### `src/ocr_corrector.py` — OCR 自動修正（Phase 4.5）

**第四階段新增（2026-04-03）**

**類別：** `OcrCorrector(config_path, pdf_path)`

| 方法 | 說明 |
|------|------|
| `correct_all(pages)` | 遍歷所有頁面，對含 `ocr_issues` 的 block 執行修正，回傳修正 block 數量 |
| `_crop_block(page, bbox)` | 截取 bbox 局部（加 8pt padding，3x 放大），回傳 base64 PNG 字串 |
| `_call_vision(img_b64, ocr_text, issues)` | 傳送圖片 + OCR 文字給 Claude Vision，回傳修正後文字 |

**設計原則：**
- 僅處理含 `ocr_issues` 的 block，最小化 API 呼叫
- 修正結果寫入 `block["corrected_content"]`，原始 `content` 保留不動（供 diff 比對）
- 每 block 獨立截圖呼叫，提供最精準的視覺 context
- Vision 模型同 `ai_config.yaml` 指定（`claude-sonnet-4-6` 支援 vision）

**已知系統性問題（待二次驗證解決）：**

| 問題 | 根因 | 計畫解法 |
|------|------|---------|
| 孤立字元辨識失敗（`∠` 未修正為 `乙`） | 單 block 截圖無選項上下文 | `--second-verify`：整題圖像重驗（待實作） |
| 過度修正語意（空白間距 → 推斷負號） | prompt 未限制視覺可確認範圍 | 整題圖像 + 選項並排後可自我校正 |

---

### `experiments/` — OCR 工具實驗腳本（Phase 1 歷史記錄，不再維護）

四種工具（pymupdf4llm / PaddleOCR / Marker / Pix2Text）實驗腳本，結論見 `PROJECT_PROGRESS.md` 第一階段。

---

## 三、使用的 Python 模組

### Marker（venv_marker / Python 3.11.9）

```python
from marker.converters.pdf import PdfConverter
from marker.models import create_model_dict

model_dict = create_model_dict()
converter = PdfConverter(artifact_dict=model_dict, renderer="marker.renderers.json.JSONRenderer")
rendered = converter(pdf_path)
# rendered.children → 頁面；page.children → block 列表
```

### PyMuPDF（import 名稱為 `fitz`）

| 功能 | 用法 |
|------|------|
| 開啟 PDF | `fitz.open("檔案.pdf")` |
| 取得頁面尺寸 | `page.rect.width / height` |
| 高解析度截圖 | `page.get_pixmap(matrix=fitz.Matrix(3,3))` |
| 指定區域截圖 | `page.get_pixmap(matrix=fitz.Matrix(3,3), clip=fitz.Rect(x0,y0,x1,y1))` |
| 取得嵌入圖片 | `page.get_images(full=True)` → `page.get_image_rects(xref)` |
| 取得向量路徑 | `page.get_drawings()` |

---

## 四、目前的限制

### 已知限制（Phase 4 處理）

| 問題 | 狀態 | 後續 |
|------|------|------|
| 有外框選擇題塌縮為 Form | ⚠️ 上游 Surya 限制 | Phase 4 VLM 截圖補救 |
| 選項文字遺漏、負號缺失 | ⚠️ Marker OCR 精度 | Phase 4 評估 |
| 裝飾文字（年班號）仍輸出至 Word | ⚠️ role="decoration" 已標注 | Phase 4 過濾 |
