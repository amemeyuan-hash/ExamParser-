# 程式碼導覽：台灣考卷 PDF 解析工具

> 本文件說明各階段的程式碼架構、每個檔案的功能，以及使用到的 Python 模組。
> 目前所在分支：`ocr-experiment`（Phase 7 GUI 完成 2026-05-02；`--second-verify` 整題截圖二次驗證實作 + 測試 2026-05-05；`answer_verifier.py` 答案鍵語意完整度驗證（Phase 8）實作 2026-05-09；`db_manager_gui.py` 資料庫管理介面；ResultArbiter key 修正為 (section_id, question_no)）

---

## 一、整體執行流程

```
使用者在終端機輸入指令
        │
        ▼
  main.py  ←── 接收 --input / --json / --word / --layout-config /
                        --classify / --verify / --correct / --math-fix /
                        --rescue-forms / --group / --vision-rebuild /
                        --second-verify / --review-word
        │
        ├─ [--layout-config] LayoutConfig（layout_config.py）
        │     └─ 解析版型 YAML，提供 section_dividers / filter_ignored / apply_roles
        │
        ▼
  ExamExtractor（extractor.py）  ← [--input 模式；--json 時跳過]
        │  Marker PdfConverter → 遞迴解析 → 雙欄排序 → apply_roles → 圖片截取
        └─ 輸出 extracted_data.json
        │
        ▼
  [--word] ExamExporter（exporter.py）
        └─ LaTeX → OMML，圖片嵌入，輸出 extracted_data.docx
        │
        ▼
  ── Phase 4 管線（_run_phase4） ──────────────────────────────────────
        │
        ├─ Step 0  [--rescue-forms] FormRescuer（form_rescuer.py）
        │     偵測 Form block 面積比 ≥ 25% → 整塊截圖 → Claude Vision → 展開合成 blocks
        │     （需 --input PDF；修改 extracted_data.json in-place）
        │
        ├─ Step 1  [--classify] RoleClassifier（role_classifier.py）
        │     AI 填入 role（附帶 current_section context）
        │     覆寫 extracted_data.json
        │
        ├─ Step 2  [--verify] ContentVerifier（content_verifier.py）
        │     AI 偵測 OCR 問題，輸出 verification_report.json
        │
        ├─ Step 2b [--correct] OcrCorrector（ocr_corrector.py）
        │     Claude Vision 截取 bbox 局部圖，對照 OCR 文字修正
        │     修正結果寫入 corrected_content，原始 content 保留
        │     （需 --input PDF）
        │
        ├─ Step 2c [--math-fix] MathFixer（math_fixer.py）← Phase 7a
        │     針對 Equation block 及可疑 inline LaTeX 使用數學專項 Prompt
        │     觸發條件：Equation block / broken_latex / \begin{cases} 缺 \\ /
        │               \frac 缺 }{ / $...$ 內容 < 5 字元
        │     已有較長 corrected_content 者自動跳過（不重複修正）
        │     修正結果寫入 corrected_content（需 --input PDF）
        │
        ├─ Step 3  [--group] EntityGrouper（entity_grouper.py）
        │     STEM_REGEX 裁決邊界，continuation 合併
        │     stem_text 優先採用 corrected_content（2026-05-02 修正）
        │     輸出 question_entities.json（初版）
        │
        ├─ Step 4  [--vision-rebuild] ← Phase 4.6（新）
        │     │
        │     ├─ PageVisionRebuilder（page_vision_rebuilder.py）
        │     │     偵測問題頁（incomplete_question 比例 / options 空但有 "(A)"）
        │     │     整頁 2x 截圖 → Claude Vision → 結構化題目 JSON
        │     │
        │     └─ ResultArbiter（result_arbiter.py）
        │           cross_compare：OCR entities × Vision pages → consistent / divergent
        │           對 divergent 題目：題目區域 3x 截圖 → Vision 單題重建
        │           批次文字 API 信心度評鑑（每批 ≤5 題）→ chosen_source / confidence
        │           entity 新增 arbiter 欄位；confidence < 0.8 → has_review = True
        │           覆寫 question_entities.json（最終版）
        │           （需 --input PDF；需先執行 --group）
        │
        ├─ Step 4.5 [--second-verify] ← Phase 4.5（新）
        │     SecondVerifier（second_verifier.py）
        │     觸發條件（任一）：has_review=True / arbiter.confidence<0.60 /
        │                       options 空且 stem 含 "(A)"
        │     整題 bbox 聯集截圖（3x） → Claude Vision → JSON 修正結果
        │     confidence ≥ 0.88：直接更新 stem_text / options
        │     confidence < 0.60：確保 has_review=True（不更新）
        │     entity 新增 second_verify 欄位（backward-compatible）
        │     （需 --input PDF；需先執行 --group）
        │
        └─ [--review-word] EntityReviewExporter（exporter.py）
              人工審核 Word（含 OCR 問題標注 + corrected_content diff 顯示）
  ─────────────────────────────────────────────────────────────────────
```

**常用執行指令：**

```bash
# 完整管線（新 OCR + Phase 4 全流程含 vision-rebuild + math-fix）
python src/main.py --input data/input/sample.pdf \
  --run-dir data/output/runs/20260417_01 \
  --rescue-forms --classify --verify --correct --math-fix --group --vision-rebuild --review-word

# NA114 版型（有 layout-config）
python src/main.py --input data/input/sample1(NA114).pdf \
  --run-dir data/output/runs/20260417_01 \
  --layout-config layout_configs/NA114.yaml \
  --classify --verify --correct --group --review-word

# HA114 / M 版型（有外框選擇題，需 --rescue-forms；不加 --layout-config）
python src/main.py --input data/input/sample2(HA114).pdf \
  --run-dir data/output/runs/20260417_01 \
  --rescue-forms --classify --verify --correct --group --vision-rebuild --review-word

# CAP 版型（會考題本，建議不加 --classify；rule_fallback 自動處理選項與子題）
python src/main.py --input "data/input/會考題本/113P_Math.pdf" \
  --run-dir data/output/runs/20260425_01 \
  --layout-config layout_configs/CAP.yaml \
  --group
# 重新 --group（不重跑 OCR）：
python src/main.py \
  --json data/output/extracted_data.json \
  --layout-config layout_configs/CAP.yaml \
  --group

# 沿用既有 JSON，執行 Phase 4 group + review-word（不重跑 OCR 或 AI）
python src/main.py \
  --json data/output/runs/20260417_01/sample2(HA114)/extracted_data.json \
  --input data/input/sample2(HA114).pdf \
  --group --review-word
```

> **注意：`--layout-config` 的版型 YAML 必須與樣本版型匹配。**
> `NA114.yaml` 的 `ignore_regions.y_max=45` 僅適用於 NA114 版（頁首 y=43）；
> 若套用至 HA114 或 M 版，y=31~43 的合法內容（如「二、非選擇題-填充」標題）會被誤刪。

---

## 二、檔案說明

### `src/main.py` — 程式進入點

**功能：** 接收使用者輸入、呼叫提取器、儲存結果。

**CLI 參數：**

```bash
# 完整 OCR + Phase 4 管線
python src/main.py --input data/input/sample.pdf --classify --verify --correct --group --review-word

# 沿用既有 JSON（跳過 Marker 重跑），--input 僅供 --correct 截圖用
python src/main.py \
  --json data/output/runs/20260413_01/sample2(HA114)/extracted_data.json \
  --input data/input/sample2(HA114).pdf \
  --classify --verify --correct --group --review-word

# 僅跑 OCR + Word 輸出
python src/main.py --input data/input/sample.pdf --word
python src/main.py --input data/input/sample.pdf --run-dir data/output/runs/20260331_01
python src/main.py --json data/output/extracted_data.json --word
```

| 參數 | 說明 |
|------|------|
| `--input` | PDF 路徑。單獨使用時執行 Marker OCR；與 `--json` 並用時**跳過 OCR**，僅供 `--correct` 截圖使用 |
| `--json` | 直接指定已有 JSON，跳過 OCR；可與 `--input` 並用（`--input` 此時僅為截圖來源） |
| `--figures` | 開啟圖片截取，輸出 PNG 至 `figures/` 子目錄 |
| `--run-dir` | 測試場次根目錄；自動路由輸出至 `<run-dir>/<pdf檔名>/` |
| `--doclayout` | 啟用 DocLayout-YOLO 補建 Figure |
| `--word` | 輸出 Word 文件（ExamExporter） |
| `--output-word` | 指定 Word 輸出路徑 |
| `--layout-config` | 版型配置 YAML 路徑 |
| `--rescue-forms` | Phase 4：Form 塌縮補救，面積比 ≥ 25% 的 Form block 整塊截圖送 Vision 展開（需 `--input` PDF） |
| `--classify` | Phase 4：AI role 分類（需 ai_config.yaml） |
| `--verify` | Phase 4：AI OCR 品質審查，輸出 verification_report.json |
| `--correct` | Phase 4.5：Claude Vision 自動修正 OCR 問題，寫入 corrected_content（需提供 PDF 路徑，可透過 `--input` 或 `--json + --input`） |
| `--group` | Phase 4：規則引擎聚合，輸出 question_entities.json（初版） |
| `--vision-rebuild` | Phase 4.6：整頁 Vision 重建 + 多源交叉驗證 + AI 信心度評鑑（需 `--input` PDF + 先執行 `--group`） |
| `--second-verify` | Phase 4.5：對 `has_review` 或低信心度題目截取整題 bbox 截圖送 Vision 二次驗證（需 `--input` PDF + 先執行 `--group`） |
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

### `src/utils.py` — 雙欄排序 + Section 標記工具

**功能：** 解決台灣考卷雙欄排版問題。直接讀取 PDF 文字流，左欄第一行會和右欄第一行交錯，閱讀順序會錯亂。此函式將區塊重新分類排序。另提供 `assign_section_ids()` 為每個 block 加入 section 索引。

**函式簽名：**

```python
sort_blocks(blocks, mid_line, section_dividers=None)
assign_section_ids(pages: list) -> None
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

---

**`assign_section_ids(pages)` — Section 標記（Phase 4.7 新增，2026-04-17）：**

掃描 pages 中所有已排序 block，維護全域遞增計數器，就地（in-place）為每個 block 加入 `section_id`（int）和 `section_label`（str）欄位。

**Section 邊界偵測規則：**

| 條件 | 是否為 section 邊界 |
|------|-------------------|
| `block["role"] == "section"` | ✅ 是 |
| `block["block_type"] == "SectionHeader"` 且 `role != "continuation"` | ✅ 是 |
| content 符合 `^【.*】`（如「【解】」「【答】」） | ❌ 否（排除答題空白標記） |

**設計特點：**
- **冪等**：多次呼叫結果一致（已有 section_id 的 block 會被覆寫為相同值）
- **向後相容**：舊版 extracted_data.json（無 section_id）可在 `entity_grouper.group()` 開頭補算
- **雙管道偵測**：同時檢測 `role` 和 `block_type`，無論是否跑過 `--classify` 都能正確標記

**呼叫位置：**
1. `extractor.py`：`extract_raw_data()` 末尾（extracted_data.json 直接帶 section_id）
2. `entity_grouper.py`：`group()` 開頭（向後相容舊版 JSON）

**殘留限制：**
sort_blocks 採「左欄全部 → 右欄全部」輸出（NA114 yaml 的 `section_dividers: []`）。若右欄有獨立 section 且其 Y 座標落在左欄某 section 邊界之後，assign_section_ids 的線性掃描會將右欄 blocks 誤歸入左欄的 section。
例：HA114 p.2 右欄「(B) 學力精熟題」（y=439）的 Q1–Q5 在排序後出現在左欄「三、計算題」（y=501）之前，會被標為計算題的 section（y 軸先於計算題）。此問題屬 sort_blocks 空間排序架構性限制，需改用語意分欄方能根治。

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
| `section_gate` → `str \| None` | EntityGrouper 的節標籤過濾字串（Phase 6 新增） |
| `rule_fallback` → `bool` | 啟用 EntityGrouper 的規則備援分類（Phase 6 修正，2026-04-28） |
| `ignore_y_max` → `float \| None` | 頁首忽略區域的 Y 上限（`y0 < y_max` 的 block 過濾掉） |
| `filter_ignored(flat_blocks)` | 移除頁首等忽略區域的 block（以 bbox[1] 判斷） |
| `apply_roles(blocks)` | 依 config 規則設定 `role` 欄位（`"section"` / `"decoration"`）；`SectionHeader` 的 decoration 判斷優先覆寫舊有 role，其他型別不覆蓋 |

**`apply_roles()` 規則：**

| block_type | 條件 | 設定 role |
|-----------|------|----------|
| `SectionHeader` | content 含任一 `decoration_patterns` | `"decoration"`（**覆寫既有 role**，包含先前標為 `"section"` 的 block） |
| `SectionHeader` | 其他（無 decoration 匹配且 role 為 None） | `"section"` |
| `Text` / `ListItem` | content 匹配 `subsection_pattern` regex（role 為 None） | `"section"` |
| `Text` / `ListItem` | content 含任一 `decoration_patterns`（role 為 None） | `"decoration"` |
| `Form` | content 含任一 `decoration_patterns`（role 為 None） | `"decoration"` |

> **SectionHeader 覆寫設計（2026-04-29 修正）：**
> 原設計「已有 role 不覆蓋」導致以下問題：若 OCR 後 `extracted_data.json` 中某 SectionHeader
> 已被標為 `"section"`（如題組引言），後續更新 `decoration_patterns` 再重跑 `--json --group`
> 時，該 block 的舊 role 不會被修正，`section_gate` 因而繼續過濾後續題目。
> 新設計：`SectionHeader` 型別的 `decoration_patterns` 檢查永遠執行，不受 role 已有值影響。
> 觸發情境：114P_Math `請閱讀下列選文後,回答 24 ~ 25 題` 誤標 section → Q24/Q25 被 section_gate 過濾。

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

**CAP 版型 YAML（`layout_configs/CAP.yaml`）重要欄位：**

```yaml
version: "CAP"
section_gate: "部分:"          # 只在含「部分:」的節中收集題目（過濾說明頁）
subsection_pattern: "^第[一二三四]部分"
rule_fallback: true            # 啟用規則備援：role=None 自動識別選項 + 接續文字
decoration_patterns:
  - "參考公式"                  # 末頁公式
  - "請閱讀下列"                # 題組引言（含「敘述後」/「選文後」等變體）
  # ... 其他說明頁標題
```

> **`rule_fallback: true` 效果：**
> 1. `role=None` 且內容符合 `(A)/(B)/(C)/(D)` → 自動歸為選項（不需 AI 分類）
> 2. `role=None` 且有文字內容 → 合入題幹 `stem_text`（補救題幹截斷問題）
> 3. 後處理：從 `stem_text` 拆解嵌入式選項（OCR 將題幹 + 選項塞入同一 block 時）
>
> **注意**：`rule_fallback` 應在 AI classification（`--classify`）**未執行**時使用；
> 若已執行 `--classify`，AI 角色優先，`rule_fallback` 對有 AI 角色的 block 無作用。
> 對於 `$(A)\,\frac{...}$` 等 LaTeX 格式選項，嵌入拆分**不執行**（保留完整 LaTeX）。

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
| `export()` | 主入口；依頁插入 Heading 1，依 section_label 變更插入 Heading 2，逐 entity 渲染 |
| `_render_entity(doc, e)` | 題號標題 + stem_text + 選項 + 圖片 + OCR 問題紅字備注 + corrected_content diff |
| `_add_text(doc, content, keep_next, corrected)` | 文字段落；若 `corrected` 與 `content` 不同，輸出【原始】灰色刪除線 + 【修正】綠色粗體 |
| `_collect_issues(e)` | 蒐集 entity 內所有 block 的 `ocr_issues.note` |

**section header 渲染邏輯：**
- 每個新頁面插入 Heading 1（`── 第 N 頁 ──`，置中）
- 換頁後 section_label sentinel 重置，確保新頁開頭重印 section header
- entity 的 `section_label` 非空且與前一個不同時，插入 Heading 2（靠左）
- 同名 section 跨頁：換頁後視為新 section，Heading 2 重複輸出（方便人工核對）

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

### `src/entity_grouper.py` — 題目實體聚合（Phase 4，修正 2026-04-28）

**第四階段新增（2026-04-02，修正 2026-04-03）**；**Phase 6 擴充（子題偵測）**；**2026-04-28 新增 rule_fallback 模式**

**類別：** `EntityGrouper()`

**`group(pages, section_gate=None, use_rule_fallback=False)` 方法邏輯：**

```
對每個 block：
  section / decoration → 跳過
  AI 標 question_stem 但不符合 STEM_REGEX → 強制降級為 continuation（雙重驗證）
  continuation → 文字合併至 current.stem_text，block 存入 continuations[]
  in_open + SUBQ_REGEX + current_parent_no 有值 → 建立子題 entity（Phase 6）
  STEM_REGEX 通過 + section_gate 過濾 → 開新題目實體
  ── use_rule_fallback=True 時的備援分類（role=None block）──
  role=None + OPT_PREFIX_RE 匹配 → 自動歸為 option（不論是否啟用 rule_fallback）
  role=None + 有文字內容 → 視為 continuation 合入 stem_text（use_rule_fallback=True 時）
  ──────────────────────────────────────────────────────────────
  role=option → 歸入 options[]
  role=figure → 歸入 figures[]
  role=equation → 歸入 equations[]
  其他（role=null 未分類）→ 歸入 extra[]

use_rule_fallback=True 時，最後執行後處理：
  _split_embedded_options()：從 stem_text 拆解嵌入式選項 (A)(B)(C)(D)
    ← 適用於 OCR 將題幹 + 選項並排在同一 block 的情況
    ← 不分割 LaTeX 環境內的 $(A)\,...$（負向後顧 (?<!\$) 保護）
```

**module-level 正規表達式：**

| 常數 | 模式 | 用途 |
|------|------|------|
| `STEM_REGEX` | `^[（(）)\s]*\d+[\.\．]` | 題幹邊界 |
| `SUBQ_REGEX` | `^[（(]\s*\d+\s*[）)]` | 子題邊界（Phase 6） |
| `OPT_PREFIX_RE` | `^[（(]\s*[A-D]\s*[)）]` | 選項識別備援（2026-04-28） |
| `_FIND_A_RE` | `(?<!\$)\s*[（(]\s*A\s*[)）]` | 嵌入選項起始偵測（非 LaTeX） |
| `_OPT_SEGS_RE` | `([（(]\s*[A-D]\s*[)）])\s*` | 嵌入選項分割 |

**`use_rule_fallback` 設計原則（2026-04-28 新增）：**

- **適用情境**：CAP 版型（會考題本）在未執行 `--classify` 時，絕大多數 block `role=None`
- **option 識別**：即使未啟用 rule_fallback，`role=None` 且符合 `(A)/(B)/(C)/(D)` 格式的 block 也自動升為 option（全域安全改動）
- **continuation 合入**：僅在 `use_rule_fallback=True` 時生效，避免影響 NA114/HA114 等有 AI 角色的版型
- **嵌入選項拆分**：`_split_embedded_options()` 僅在 `use_rule_fallback=True` 時執行，避免破壞其他版型；LaTeX 選項（`$(A)\,...`）不拆分，保留原始 stem_text
- **觸發方式**：由 `layout_config.py` 的 `rule_fallback` 屬性控制，寫入 `CAP.yaml`

**entity 輸出結構：**

| 欄位 | 說明 |
|------|------|
| `question_no` | 從 stem content 解析的題號 |
| `subquestion_no` | 子題序號（Phase 6）；`null` = 一般題目 |
| `parent_question_no` | 父題 question_no（Phase 6）；`null` = 頂層題目 |
| `is_group_header` | True = 非選擇題引導文（Phase 6） |
| `section_id` | 題目所屬 section 的全域遞增編號（Phase 4.7） |
| `section_label` | 題目所屬 section 的標題文字（Phase 4.7） |
| `page` | 題幹所在頁 |
| `stem` | 原始 block dict（保留 bbox 供溯源） |
| `stem_text` | 合併 continuation 後的完整題幹文字（Phase 5 SQL 入庫用） |
| `options` | 選項 blocks（AI 分類 + OPT_PREFIX_RE 備援 + 嵌入拆分） |
| `figures` | 圖片 blocks |
| `equations` | 公式 blocks |
| `continuations` | OCR 碎片化接續 blocks（已合併至 stem_text） |
| `extra` | role=null 未分類 blocks（use_rule_fallback=True 時僅含圖形 figure） |
| `has_review` | 任一 block needs_review=True |
| `arbiter` | Phase 4.6 仲裁結果（was_divergent / chosen_source / confidence / reasoning） |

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

`broken_latex` 偵測範圍（2026-04-25 擴充）：括號未閉合、命令截斷（`\fra`、`\sqr`）；**聯立方程式截斷**：`\left\{` 未配對 `\right.`、`\begin{cases}` 未配對 `\end{cases}`、`\begin{matrix}` 未配對 `\end{matrix}`、方程式行數明顯偏少（如聯立方程僅剩一行）。

**不修改 content**，只附加診斷欄位，供人工審閱。

sample1 測試結果：15 個 block 有問題，包含 LaTeX 缺 +/- 符號、`(B) ∠` → 應為 `(B) 乙`、負號缺漏。

---

### `src/form_rescuer.py` — Form 塌縮補救（Phase 4）

**第四階段新增（2026-04-13）**

**類別：** `FormRescuer(config_path, pdf_path)`

| 方法 | 說明 |
|------|------|
| `rescue_all(pages)` | 遍歷所有頁面，偵測面積比 ≥ 25% 的 Form block，執行補救，回傳補救 block 數量 |
| `_crop_form(page, bbox, page_w, page_h)` | 整塊 Form 截圖（2x 放大，12pt padding），回傳 base64 PNG |
| `_call_vision(img_b64)` | 送 Claude Vision，回傳結構化題目清單 |
| `_expand_to_blocks(questions, form_bbox, page_no)` | Vision 結果展開為合成 ListItem blocks（`source="form_rescued"`） |

**使用時機：** HA114 / M 版等有外框選擇題版型，Marker 將整區塌縮為單一 Form block 時。

---

### `src/page_vision_rebuilder.py` — 整頁 Vision 重建（Phase 4.6）

**第四階段新增（2026-04-14）**

**類別：** `PageVisionRebuilder(config_path, pdf_path, incomplete_ratio_threshold=0.3)`

| 方法 | 說明 |
|------|------|
| `rebuild_pages(pages, entities)` | 偵測問題頁，整頁截圖送 Vision，回傳 `{page_no: [{question_no, stem, options, source}]}` |
| `_should_rebuild_page(page_obj, entities_on_page)` | 判斷頁面是否需重建（OR 邏輯，見下） |
| `_crop_full_page(page)` | 整頁 2x 截圖，回傳 base64 PNG |
| `_call_vision_page(img_b64, page_no)` | 整頁送 Vision，回傳 `[{question_no, stem, options, source="vision_page"}]` |

**偵測條件（OR 邏輯）：**
1. 該頁 `question_stem` blocks 中，含 `incomplete_question` issue 的比例 ≥ 閾值（預設 0.3）
2. 任一 entity 的 `options: []` 且 `stem_text` 含 `"(A)"`（選項被塞入題幹）

**Vision Prompt 重點：** 明確說明雙欄版型（「先辨識左欄再辨識右欄」）、強調「選項必須各自獨立拆開」。

---

### `src/result_arbiter.py` — 多源交叉驗證 + 信心度評鑑（Phase 4.6）

**第四階段新增（2026-04-14）**

**類別：** `ResultArbiter(config_path, pdf_path, question_crop_scale=3.0, question_crop_padding=8, confidence_threshold=0.8)`

| 方法 | 說明 |
|------|------|
| `arbitrate(ocr_entities, vision_pages)` | 主入口：cross_compare → 單題 Vision 重建 → 批次評鑑 → 最終 entity list |
| `_cross_compare(ocr_entities, vision_pages)` | 按 (page, question_no) 配對，分為 consistent / divergent；同頁存在多大題重號（section_id 不同）時直接標 consistent，跳過 Vision 仲裁（2026-05-04 修正） |
| `_merge_bboxes(bboxes)` | 多個 bbox 取聯集矩形 |
| `_crop_question_region(page, entity)` | stem+options+continuations+equations bbox 聯集，3x 截圖 |
| `_call_vision_question(img_b64, question_no)` | 單題截圖送 Vision，回傳 `{stem, options}` |
| `_batch_confidence_eval(divergent)` | 批次（≤5 題）純文字 API 評鑑，回傳最終選擇 |
| `_build_final_entity(ocr_entity, arb)` | 合併評鑑結果，更新 stem_text / options，附加 `arbiter` 欄位 |

**divergent 判定邏輯：**
- `options: []` 且 `stem_text` 含 `"(A)"` → 強制 divergent（雙欄問題直接特徵）
- 否則：stem 文字相似度（`difflib.SequenceMatcher`，忽略 LaTeX token）< 0.8，或 options 數量不符

**評鑑 API：** 批次純文字（非 Vision），每批 ≤5 題，候選版本 ocr_original / ocr_corrected / vision_page / vision_question

**最終排序：** `(section_id, question_no)` 升冪（2026-05-04 修正，原為 `(page, question_no)`，多大題重號時順序不穩定）

**輸出 entity 新增欄位：**

```python
"arbiter": {
    "was_divergent": bool,       # 是否進入仲裁流程
    "chosen_source": str,        # ocr_original | ocr_corrected | vision_page | vision_question | merged
    "confidence": float,         # 0.0~1.0
    "reasoning": str,            # AI 說明
    "candidates": dict,          # 各來源原始文字
}
```

`EntityReviewExporter` 不讀取 `arbiter` 欄位，向下完全相容。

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
- **SYSTEM_PROMPT（2026-04-25 更新）**：新增聯立方程式格式說明，引導 Vision 輸出標準 `\begin{cases}` 格式（每個方程式以 `\\` 分隔），避免輸出 `\left\{...\right.` 格式 B

**已知系統性問題：**

| 問題 | 根因 | 解法 |
|------|------|-----|
| 孤立字元辨識失敗（`∠` 未修正為 `乙`） | 單 block 截圖無選項上下文 | ✅ `--second-verify` 整題截圖（2026-05-05 實作）；`tests/scan_ocr_chars.py` 可掃描現有 JSON |
| 過度修正語意（空白間距 → 推斷負號） | prompt 未限制視覺可確認範圍 | 整題圖像 + 選項並排後可自我校正 |

---

### `src/second_verifier.py` — 整題截圖 Vision 二次驗證（Phase 4.5，2026-05-05）

**類別：** `SecondVerifier(config_path, pdf_path, confidence_update=0.88, confidence_flag=0.60)`

**觸發條件（`_select_targets`，任一成立）：**

| 條件 | 說明 |
|------|------|
| `entity["has_review"] == True` | OCR block 被 ContentVerifier 標記或 arbiter 低信心 |
| `arbiter.confidence < 0.60` | Vision 仲裁信心度偏低 |
| `options == [] AND "(A)" in stem_text` | 選項被塞入題幹，未正確拆分 |

| 方法 | 說明 |
|------|------|
| `verify(entities)` | 主入口；in-place 修改後回傳 entities |
| `_select_targets(entities)` | 回傳需驗證的 entity 索引清單 |
| `_crop(page, entity)` | stem + options + continuations + equations bbox 聯集，3x 截圖，回傳 base64 PNG；頁碼越界時回傳 None |
| `_call_vision(img_b64, entity)` | 圖片 + OCR 文字 JSON 送 Vision，回傳修正結果 dict 或 None |
| `_apply(entity, result)` | 依信心度區間更新 entity |

**信心度三區間行為：**

| 區間 | 行為 |
|------|------|
| `≥ 0.88`（`conf_update`） | 更新 `stem_text` / `options`（呼叫 `_rebuild_option_blocks`） |
| `0.60 ~ 0.88` | 僅寫入 `second_verify` 欄位，不更新題幹 |
| `< 0.60`（`conf_flag`） | 確保 `has_review=True`，不更新題幹 |

**entity 新增欄位：**

```python
"second_verify": {
    "stem":       "Vision 修正後題幹",
    "options":    ["(A) ...", "(B) ...", "(C) ...", "(D) ..."],
    "confidence": 0.94,
    "changes":    "修正了 ∠ → 乙"  # 或 null
}
```

**`_rebuild_option_blocks(orig, new_texts)`：**
- 保留原 block 的 bbox 等元資料，只更新 `content`
- 移除舊 `corrected_content`（以 Vision 結果為準）
- 原 options 數量不足時，建立 `source="second_verify"` 的新 block
- 空字串文字跳過

**安全設計：**
- 頁碼超出 PDF 範圍時 `verify()` 跳過並列印訊息，不 crash（2026-05-05 修正）
- Vision 失敗或回傳非 JSON 時，`_call_vision` 回傳 None，`verify()` 跳過該題
- `EntityReviewExporter` / `db_importer.py` 完全向下相容（新欄位不影響既有讀取）

**典型呼叫：**

```bash
# 搭配完整管線
python src/main.py --input sample.pdf --classify --correct --group --vision-rebuild --second-verify

# 對已有 entities 補跑（不重跑 OCR）
python src/main.py --json extracted_data.json --input sample.pdf --second-verify
```

---

### `src/answer_verifier.py` — 選擇題答案鍵語意完整度驗證（Phase 8，2026-05-09）

**用途：** 對入庫後已標記 `correct_answer` 的選擇題，從「題目邏輯」角度驗證選項文字是否完整（OCR 截斷、分數斷裂等），並將 AI 修正建議寫入 `options.corrected_text`。

**CLI 用法：**

```bash
python src/answer_verifier.py --db data/database/exam.db          # 標準執行
python src/answer_verifier.py --db data/database/exam.db --dry-run  # 只跑 Layer 1，零 API
python src/answer_verifier.py --db data/database/exam.db --full     # 跳過啟發式，每題送 AI
python src/answer_verifier.py --db data/database/exam.db --source-id 3
python src/answer_verifier.py --db data/database/exam.db --re-verify
```

**三層驗證流程：**

| 層 | 觸發 | API | 輸出 |
|----|------|-----|------|
| Layer 1：規則檢查 | 全題 | 0 | status=3（標籤重複/缺失/空白） |
| Layer 2A：啟發式篩選 | 通過 L1 | 0 | status=1（無嫌疑模式） |
| Layer 2B：AI 批次驗證 | 觸發嫌疑 | ≤5題/批 | status=1/2，corrected_text |

**嫌疑模式（Layer 2A，任一觸發）：**
- 孤立數字（如 `"3"`）
- 兩數字間空格（`"4 3"`，分數 OCR 斷裂）
- 以運算符開頭
- 文字過短（≤3 字元）
- 純數字/符號組合

**DB Schema 新增（Phase 8）：**

| 欄位 | 資料表 | 說明 |
|------|--------|------|
| `correct_answer` | `questions` | 'A'/'B'/'C'/'D'，review_tool 標記 |
| `answer_verify_status` | `questions` | 0=未驗證 / 1=通過 / 2=AI疑慮 / 3=規則錯誤 |
| `answer_verify_note` | `questions` | AI 回傳 JSON 描述（verdict / confidence / issues）|
| `corrected_text` | `options` | AI 推測完整文字，NULL 表示無建議 |

**信心度決策：**
- `confidence ≥ 0.80`：`review_tool` UI 預設「採用 AI 建議」
- 低於 0.80：UI 預設「保留原文」（人工主動才採用）
- 只要 AI 有 `suggested_corrections`，`corrected_text` 一律寫入（無信心度閾值）

**輸出：** `data/output/answer_verify_report.json`（含每題 verdict / confidence / issues）

**Migration 冪等性：** `db_manager_gui.py` 的 `_ensure_schema()` 自動加入四個 ALTER TABLE，可對舊 DB 重複執行。

---

### `experiments/` — OCR 工具實驗腳本（Phase 1 歷史記錄，不再維護）

四種工具（pymupdf4llm / PaddleOCR / Marker / Pix2Text）實驗腳本，結論見 `PROJECT_PROGRESS.md` 第一階段。

---

### `src/db_init.py` — SQLite 資料庫初始化（Phase 5）

**第五階段新增（2026-04-18）**

**唯一對外函式：** `init_db(db_path: str) -> None`

若資料庫不存在則自動建立目錄並執行 DDL；若已存在則跳過（冪等）。

**Schema 四張表：**

| 資料表 | 說明 | 關鍵欄位 |
|--------|------|---------|
| `exam_sources` | 每份考卷一筆（PDF + 場次） | `source_version`、`run_dir`、`is_test`、`note` |
| `questions` | 每道題目 | `UNIQUE(source_id, section_id, question_no)`；`question_type`（choice / fill_in / calculation）；Phase 8 新增：`correct_answer`、`answer_verify_status`、`answer_verify_note` |
| `options` | 選擇題選項 | `label`（A/B/C/D）、`option_text`；Phase 8 新增：`corrected_text`（AI 修正建議） |
| `assets` | 圖片與公式 | `asset_type`（figure / equation）、`file_path`（路徑或 LaTeX） |

**`questions` 資料表 HITL 工作流欄位（Phase 5.4 新增）：**

| 欄位 | 型態 | 說明 |
|------|------|------|
| `review_status` | `INTEGER DEFAULT 0` | 0=未審, 1=AI已校對（confidence≥0.95）, 2=人工已確認 |
| `review_priority` | `REAL` | `1 - arbiter_confidence`；越低越優先審（未知信心度 → 1.0 最高優先） |
| `raw_stem_text` | `TEXT` | Marker 原始 OCR 題幹（`stem['content']`，校正前版本，供 review_tool 比對） |
| `crop_path` | `TEXT NULL` | 題目區域截圖路徑（Phase 5.5 `review_tool.py` 填入） |

**6 個索引：** `questions(source_id)`、`questions(question_type)`、`questions(source_id, section_id)`、`questions(review_status, review_priority)`、`options(question_id)`、`assets(question_id)`

```bash
# 手動重建空資料庫（通常不需直接執行，由 db_importer.py 自動呼叫）
python src/db_init.py
```

---

### `src/db_importer.py` — 題目入庫（Phase 5）

**第五階段新增（2026-04-18）**

將 `question_entities.json` 批次匯入 SQLite，支援標記測試資料與備註。

**CLI 用法：**

```bash
python src/db_importer.py \
    --json  data/output/runs/20260417_01/sample2(HA114)/question_entities.json \
    --db    data/database/exam_test.db \
    --source-file  "sample2(HA114).pdf" \
    --source-version HA114 \
    --run-dir 20260417_01

# 標記為測試資料（之後可 DELETE FROM exam_sources WHERE is_test=1 移除）
python src/db_importer.py ... --test --note "2026-04-18 sample2 pipeline 驗證用"
```

| 參數 | 說明 |
|------|------|
| `--json` | `question_entities.json` 路徑（必填） |
| `--db` | 資料庫路徑（預設 `data/database/exam_test.db`） |
| `--source-file` | 原始 PDF 檔名（必填，寫入 `exam_sources`） |
| `--source-version` | 版型代號（HA114 / NA114 / ...） |
| `--run-dir` | 場次目錄名稱 |
| `--test` | 標記 `is_test=1`（測試資料，預設 0） |
| `--note` | 人工備註文字 |

**核心函式：**

| 函式 | 說明 |
|------|------|
| `infer_question_type(section_label)` | 從 section_label 推斷題型；`(?<!非)選擇` 負向後視排除「非選擇題-填充」誤判 |
| `parse_option_label(content)` | 從選項內容解析 A/B/C/D 標籤 |
| `import_entities(conn, entities, source_id)` | 批次插入三張表；UNIQUE 衝突自動跳過並計數；Phase 5.4 自動計算 HITL 欄位（見下） |
| `run_import(...)` | 主入口：讀 JSON → 呼叫 `init_db` → 插入 exam_sources → 呼叫 `import_entities` |

**HITL 欄位計算邏輯（Phase 5.4 新增，在 `import_entities()` 中執行）：**

| 欄位 | 計算方式 |
|------|---------|
| `review_status` | `arbiter_confidence >= 0.95` → `1`（AI 已校對）；否則 `0`（未審） |
| `review_priority` | `round(1.0 - (arbiter_confidence or 0.0), 4)`；信心度未知（`None`）→ `1.0` 最高優先 |
| `raw_stem_text` | 優先取 `entity['stem']['content']`（Marker 原始文字）；次取 `continuations[0]['content']` |
| `crop_path` | 固定為 `None`（Phase 5.5 `review_tool.py` 填入） |

---

### `src/db_exporter.py` — 題目出庫 CLI（Phase 5.2）

**第五階段新增（2026-04-19）**

從 SQLite 依篩選條件查詢題目，輸出結構化純文字題目檔（`.txt`）。

**CLI 用法：**

```bash
# 基本出庫（自動命名輸出檔）
python src/db_exporter.py --db data/database/exam_test.db

# 指定版型 + 題型 + 題號範圍
python src/db_exporter.py \
    --db data/database/exam_test.db \
    --source-version HA114 \
    --type choice fill_in \
    --question-nos 1-5,8,10 \
    --output data/output/export/questions.txt

# 含測試資料
python src/db_exporter.py --include-test
```

| 參數 | 說明 | 預設 |
|------|------|------|
| `--db` | 資料庫路徑 | `data/database/exam_test.db` |
| `--source-version` | 版型篩選（可多選） | 全部 |
| `--run-dir` | 場次篩選（可多選） | 全部 |
| `--type` | 題型（choice / fill_in / calculation，可多選） | 全部 |
| `--section` | section_label 關鍵字模糊比對（可多選） | 全部 |
| `--question-nos` | 題號範圍（如 `1-5,8,10`） | 全部 |
| `--include-test` | 包含 is_test=1 的測試資料 | 排除 |
| `--output` | 輸出路徑（`.txt`） | 自動命名 |

**`DbExporter` 類別 API：**

| 方法 | 說明 |
|------|------|
| `query(f: ExportFilter)` | 動態 WHERE + JOIN，附掛 options / assets，回傳 `list[dict]` |
| `format_question(q)` | 單題格式化：`{no}. {stem}` → 選項行 → 圖片/公式標注 → ⚠ 審閱標記 |
| `format_all(questions)` | 依 `(source_file, section_label)` 分組，加標頭與 section 分節 |
| `export(f, output_path)` | `query → format_all → 寫入 UTF-8 txt`，回傳 `{'questions': int, 'output': str}` |

**純文字輸出格式：**

```
# ExamParser 出庫 — 2026-04-19 14:30
# 來源：sample2(HA114).pdf  版型：HA114  場次：20260417_01

【選擇題】

1. 利用加減消去法解聯立方程式...
   (A) ①式×3-②式×2
   (B) ①式×3+②式×2
   (C) ①式×4+②式×5
   (D) ①式×4-②式×5

【填充題】

1. 若聯立方程式...
   [圖：data/output/runs/.../figure_p1_0.png]
   ⚠ 本題含 OCR 疑問，建議人工核對
```

---

### `src/db_exporter_gui.py` — 出庫視窗介面（Phase 5.3）

**第五階段新增（2026-04-19），Phase 5.3 改版（2026-04-20）**；**零額外依賴**（僅使用 Python 內建 `tkinter`）。

**啟動方式：**

```bash
python src/db_exporter_gui.py
```

**視窗版面：**

```
┌─────────────────────────────────────────────────────────────────┐
│  ExamParser 出庫工具                                             │
├──────────────────────────────────────────────────────────────────┤
│ 資料庫  [data/database/exam_test.db________________] [瀏覽] [載入]│
├──────────────────────────┬───────────────────────────────────────┤
│ ┌── 篩選條件 ──────────┐ │ ┌── 題目瀏覽 ──────────────────────┐  │
│ │ 題型                 │ │ │ [◀上一題] [3 / 20] [下一題▶]     │  │
│ │  ☑ 選擇題            │ │ │ ☑ 加入匯出清單                   │  │
│ │  ☑ 填充題            │ ├─┤──────────────────────────────────┤  │
│ │  ☑ 計算題            │ │ │ [sample2(HA114).pdf ...]  ← 灰色 │  │
│ │                      │ │ │                                  │  │
│ │ 樣本（多選；空=全部）│ │ │ 3.  利用加減消去法...  ← 大粗體  │  │
│ │ ┌──────────────┐     │ │ │   ⎨ 2x+5y=3 / 3x-4y=-9          │  │
│ │ │sample2(HA114)│     │ │ │   (A) ①式×3－②式×2  ← 縮排      │  │
│ │ │sample4(M)    │     │ │ │   (B) ①式×3＋②式×2              │  │
│ │ └──────────────┘     │ │ │   ⚠ OCR 疑問  ← 紅色粗體        │  │
│ │                      │ │ └──────────────────────────────────┘  │
│ │ 題號範圍             │ │ ┌── 已選清單 ──────────────────────┐  │
│ │ [1-5,8,10_________] │ │ │ 已選 4 題：選1、填2、計1、選3     │  │
│ │ ☐ 包含測試資料        │ │ └──────────────────────────────────┘  │
│ │ 輸出路徑             │ │                                       │
│ │ [___________][瀏覽]  │ │                                       │
│ └──────────────────────┘ │                                       │
├──────────────────────────┴───────────────────────────────────────┤
│  [載入題目]  [全選]  [清除選取]  [匯出已選（4 題）]  就緒...      │
└──────────────────────────────────────────────────────────────────┘
```

**操作流程：**

1. **載入資料庫**：啟動時自動讀取預設路徑；可點「瀏覽」更換，點「載入」重新填入樣本清單。

2. **設定篩選條件**：
   - **題型** — 三個 Checkbutton，預設全選。
   - **樣本**（Listbox，多選）— 從 `exam_sources.source_file` 動態載入；空選 = 全部樣本。
   - **題號範圍** — 輸入如 `1-5,8,10`；留空 = 全部題號。
   - **包含測試資料** — 勾選後含入 `is_test=1` 的資料（預設排除）。

3. **載入題目**：點「載入題目」→ 查詢 DB → 顯示第一道題目，狀態列顯示總數。

4. **逐題瀏覽與勾選**：
   - 點「◀ 上一題 / 下一題 ▶」逐題瀏覽。
   - 勾選「加入匯出清單」將當前題目加入已選；切換題目時自動同步勾選狀態。
   - 題目以**結構化排版**顯示（見下方說明）。
   - 底部「已選清單」即時更新（`已選 N 題：選1、填2…`）。

5. **批次操作**：「全選」一次選取所有載入題目；「清除選取」重設。

6. **匯出**：點「匯出已選（N 題）」→ 驗證路徑 → 寫入 `.txt`（含原始 LaTeX）→ 彈出完成對話框。

**結構化排版（tkinter Text tags）：**

| Tag | 樣式 | 套用對象 |
|-----|------|---------|
| `source` | JhengHei 9pt、灰色 `#888888` | 來源資訊列（檔名、版型、場次、頁碼） |
| `qno` | JhengHei 13pt 粗體 | 題號（如 `3.`） |
| `stem` | JhengHei 10pt | 題幹文字 |
| `option` | JhengHei 10pt、左縮排 24px | 選項行（A/B/C/D） |
| `asset` | JhengHei 9pt 斜體、灰色 `#555555` | 圖片 `[圖：...]` / 公式 `[式：...]` |
| `warning` | JhengHei 10pt 粗體、紅色 `#c0392b` | `⚠ 本題含 OCR 疑問` |
| `math` | Courier New 10pt、藍色 `#1a5276` | 保留（供未來使用） |

**LaTeX → Unicode 轉換（僅限瀏覽窗格，匯出 .txt 保留原始 LaTeX）：**

| 模組函式 | 說明 |
|---------|------|
| `latex_to_unicode(text)` | 頂層入口：依序處理 `$$...$$`（→ `〔式：...〕`）與 `$...$`（直接替換） |
| `_convert_expr(s)` | 單一運算式轉換，12 步處理流程 |
| `_strip_align(text)` | 移除 LaTeX `&` 欄位對齊符號並壓縮連續空白，供聯立方程式展開使用 |
| `_expand_matrix_system(m)` | 展開格式 B（`\left\{...\right[.)]`）聯立方程式，清除 matrix/array 環境與 `&` 對齊 |

**`_convert_expr()` 處理步驟（2026-04-25 更新）：**

| Step | 說明 |
|------|------|
| 0 | `\\\\` → `\x00`（行分隔符暫存） |
| **0.5（新）** | `\left\{...\right[.)]` → `⎨ r1 / r2`（格式 B 聯立方程式，呼叫 `_expand_matrix_system`） |
| 1 | `\begin{cases}...\end{cases}` → `⎨ r1 / r2`（格式 A，`&` 對齊符號同時清除） |
| 2–11 | 分數、根號、符號、上下標、`\overline`/`\underline`、`\text`、清除殘餘命令等 |

**轉換範例：**

| 原始 LaTeX | 顯示 |
|-----------|------|
| `$\times$` | `×` |
| `$\angle A$` | `∠ A` |
| `$60^\circ$` | `60°` |
| `$x^2$` | `x²` |
| `$x_1$` | `x₁` |
| `$\frac{1}{2}$` | `1/2` |
| `$\overline{AC}\bot\overline{BC}$` | `AC⊥BC` |
| `$\begin{cases}2x+5y=3\\3x-4y=-9\end{cases}$` | `⎨ 2x+5y=3 / 3x-4y=-9` |
| `$\begin{cases}y &= 4x+8\\y &= 2x+3\end{cases}$` | `⎨ y = 4x+8 / y = 2x+3`（& 清除） |
| `$\left\{\begin{matrix}y&=&4x+8\\y&=&2x+3\end{matrix}\right.$` | `⎨ y = 4x+8 / y = 2x+3`（格式 B） |
| `$$lac{b}{\angle B}$$`（OCR 錯誤） | `〔式：lacb∠ B〕` |

> **關鍵設計**：符號替換（步驟 3）在 `\overline{}` 展開（步驟 6）**之前**執行，
> 確保 `\overline{AC}\bot\overline{BC}` 中的 `\bot` 後接反斜線而非字母，能被 lookahead 正確匹配。
> 格式 B（Step 0.5）必須在格式 A（Step 1）前執行，避免 `\begin{matrix}` 殘留干擾後續步驟。

**`ExporterApp` 類別方法：**

| 方法 | 說明 |
|------|------|
| `_build_top()` | 頂部資料庫路徑列 |
| `_build_main()` | PanedWindow：左欄（270px 固定）篩選區 + 右欄（自動伸縮）瀏覽區 |
| `_build_filters(parent)` | 題型 Checkbutton、樣本 Listbox、題號 Entry、包含測試 Checkbutton、輸出路徑 Entry |
| `_build_browser(parent)` | 導航列 + ScrolledText（設定 7 個 tags）+ 已選清單 Label |
| `_build_bottom()` | 載入題目 + 全選 + 清除選取 + 匯出已選（N 題）+ 狀態列 |
| `_load_db()` | 連接 DB → 填入樣本 Listbox → 更新狀態列 |
| `_load_questions()` | `query(filter) → _questions[]`，重置 idx / selected，顯示第一題 |
| `_prev_question()` / `_next_question()` | 上下題導航 |
| `_on_select_toggle()` | 勾選狀態同步至 `_selected` set |
| `_select_all()` / `_clear_selection()` | 批次選取 / 清除 |
| `_render_question(idx)` | 結構化寫入 Text widget（LaTeX 轉換 + 各欄位加 tag） |
| `_on_export()` | 從 `_selected` 取題目 → `export_questions()` → 彈出成功訊息 |
| `_build_filter()` | 讀取所有 widget 值 → 回傳 `ExportFilter(source_files=...)` |
| `_update_selection_ui()` | 更新「匯出已選（N 題）」按鈕文字 + 已選清單 Label |

**邊界情況處理：**

| 情況 | 處理方式 |
|------|---------|
| 資料庫不存在 | 狀態列顯示錯誤訊息，不 crash |
| 載入後 0 題符合 | 顯示「無符合條件的題目」，導航按鈕不作用 |
| 樣本 Listbox 無選取 | 視為不加篩選（查詢全部樣本） |
| 題號範圍格式錯誤 | `parse_question_nos()` 回傳 `[]`，不限制題號 |
| 未選取任何題目就點匯出 | `showwarning` 提示，不執行 |
| 未設定輸出路徑就點匯出 | `showwarning` 提示，不執行 |

---

### `src/review_tool.py` — HITL 人工審核介面（Phase 5.5，2026-04-24 結案）

**依賴：** tkinter（內建）、`fitz`（截圖用，可降級）、`db_exporter_gui`（LaTeX 轉換複用）。

**啟動方式：**

```bash
# 建議在 venv_marker 環境執行（含 fitz，截圖功能完整）
python src/review_tool.py
```

**視窗版面：**

```
┌──────────────────────────────────────────────────────────────────────┐
│  ExamParser 人工審核工具（Phase 5.5）                                 │
├───────────────────────────────────────────────────────────────────────┤
│  資料庫  [data/database/exam_test.db____________________] [瀏覽][載入]│
│  PDF目錄 [data/input/___________________________________] [瀏覽]      │
│  試卷篩選 [全部 ▼]   ☐ 包含已審核題目（status=2）                     │
├───────────────────────────────────────────────────────────────────────┤
│  [◀ 上一題]  3 / 45  [下一題 ▶]   信心度: 0.72 ｜ 來源: vision       │
│  sample2(HA114).pdf  頁2  Q5  【一、選擇題】                          │
├──────────────────────┬────────────────────────────────────────────────┤
│  題目截圖（Canvas）   │  ┌─ 原始 OCR（唯讀灰底）──────────────────┐   │
│                       │  │  raw_stem_text + LaTeX 已轉 Unicode    │   │
│  [生成/重新截圖]      │  └─────────────────────────────────────── ┘   │
│                       │  ┌─ 最終題幹（可修改）────────────────────┐   │
│                       │  │  stem_text 編輯框（白底）               │   │
│                       │  └────────────────────────────────────────┘   │
│                       │  ┌─ 選項（選擇題）────────────────────────┐   │
│                       │  │  A: [可編輯]  B: [可編輯]              │   │
│                       │  │  C: [可編輯]  D: [可編輯]              │   │
│                       │  └────────────────────────────────────────┘   │
│                       │  ┌─ 預覽（LaTeX 已轉換，淺綠底）──────────┐   │
│                       │  │  題幹可閱讀形式                         │   │
│                       │  │  (A) 選項A  (B) 選項B  ...             │   │
│                       │  └────────────────────────────────────────┘   │
├──────────────────────┴────────────────────────────────────────────────┤
│  [✓ 確認審核]  [→ 跳過]  ｜  顯示 45 題 / 已審（DB）12 題   就緒... │
└───────────────────────────────────────────────────────────────────────┘
```

**操作流程：**

1. **載入資料庫**：啟動時自動載入預設路徑。可從「試卷篩選」下拉選擇特定試卷，或勾選「包含已審核題目」重新審閱 `status=2` 的題目。

2. **設定 PDF 目錄**：截圖功能需指向原始 PDF 所在目錄（預設 `data/input/`）；文字審核不需 PDF。

3. **逐題審核**：
   - 上方灰色區域顯示 **Marker 原始 OCR**（`raw_stem_text`，唯讀）。
   - 下方白色框為 **AI 校正後題幹**（`stem_text`，可編輯）。
   - **選擇題**：下方出現 A/B/C/D 各自的可編輯框（`options.option_text`）。
   - **預覽窗格**：每次按鍵即時更新，顯示 LaTeX 轉換後的可閱讀形式。
   - 點「生成/重新截圖」→ 讀取 JSON 找 entity bbox → `fitz` 裁切 PDF → 圖片顯示於左側。

4. **確認審核**：點「✓ 確認審核」→ 同時寫回 `stem_text` + 所有 `options.option_text` + `review_status=2`。

5. **跳過**：`review_status` 不變，直接跳往下一題（循環）。

**篩選機制（`_apply_filter()`）：**

```sql
-- 動態 WHERE（source_file 篩選 + include_reviewed 開關）
SELECT q.id, q.question_no, q.section_id, q.section_label,
       q.question_type, q.page, q.stem_text, q.raw_stem_text,
       q.has_review, q.arbiter_confidence, q.review_status,
       q.review_priority, q.crop_path,
       s.source_file, s.source_version, s.run_dir, s.json_path
FROM questions q JOIN exam_sources s ON s.id = q.source_id
[WHERE s.source_file = ? AND q.review_status < 2]  -- 動態組合
ORDER BY q.review_priority DESC, q.id ASC
```

**截圖生成邏輯（`_generate_crop(q)`）：**

| 步驟 | 說明 |
|------|------|
| 1 | 讀取 `exam_sources.json_path`（`question_entities.json`） |
| 2 | 找 `question_no == q.question_no AND section_id == q.section_id` 的 entity |
| 3 | 取 `stem.bbox` + `options[].bbox` + `continuations[].bbox` 的聯集矩形 |
| 4 | 在 `pdf_dir_var` 目錄下找 `source_file` 對應的 PDF |
| 5 | `fitz.open(pdf) → page[page-1] → get_pixmap(Matrix(2,2), clip=Rect(+8pt padding))` |
| 6 | `pix.save("data/output/crops/crop_{id}.png")` |
| 7 | `UPDATE questions SET crop_path = ? WHERE id = ?` |

截圖以 **2x 倍率**、**8pt padding** 儲存（與 `form_rescuer.py` 一致）。

**`ReviewApp` 主要方法：**

| 方法 | 說明 |
|------|------|
| `_load_db()` | 連線 → 填充試卷 Combobox → 呼叫 `_apply_filter()` |
| `_apply_filter()` | 依 `source_var` + `include_reviewed_var` 動態組 SQL，刷新題目清單 |
| `_show_question(idx)` | 更新導航 + 填文字區 + 呼叫 `_load_options()` + 截圖 + 預覽 |
| `_load_options(qid, qtype)` | choice → 動態建立 A/B/C/D Text；非 choice → 顯示提示 |
| `_load_or_generate_crop(q)` | 有 `crop_path` 就讀，無則呼叫 `_generate_crop`（靜默失敗） |
| `_generate_crop(q)` | JSON 解析 → bbox 聯集 → fitz 截圖 → 儲存 + UPDATE DB |
| `_display_image(png_path)` | `base64` 讀 PNG → `tk.PhotoImage` → Canvas（含捲軸） |
| `_on_stem_modified()` | `edit_text` 修改事件 → 重置 modified flag → `after_idle(_update_preview)` |
| `_on_opt_modified()` | 選項 Text 修改事件 → 同上 |
| `_update_preview()` | 讀 `edit_text` + `_option_data`，套用 `latex_to_unicode()`，寫入預覽窗格 |
| `_confirm()` | 寫回 `stem_text` + `options` + `review_status=2`；依篩選模式決定是否移出清單 |
| `_skip()` | 循環前進，不修改 DB |
| `_update_progress()` | 查 DB 取 `COUNT(*) WHERE review_status=2` 顯示準確已審數 |

**LaTeX 轉換來源：**

```python
from db_exporter_gui import latex_to_unicode, _STEM_PREFIX_RE, _OPT_PREFIX_RE
```
直接 import 模組頂層函式，不重複實作。預覽格式：`_STEM_PREFIX_RE.sub()` 移除題號前綴；`_OPT_PREFIX_RE.sub()` 移除 `(A)` 等標籤後再加 `(label)` 前綴輸出。

**即時預覽機制（`<<Modified>>` 陷阱）：**

tkinter `Text` 的 `<<Modified>>` 事件只在 modified flag 從 `False → True` 時觸發一次。
handler 必須呼叫 `widget.edit_modified(False)` 重置，否則後續按鍵不再觸發。
`after_idle()` 確保在當前事件全部完成後才讀取 widget 內容，避免讀到中間狀態。

**邊界情況處理：**

| 情況 | 處理方式 |
|------|---------|
| 資料庫不存在 | 狀態列顯示錯誤，不 crash |
| 篩選條件下無題目 | Canvas + 文字區顯示「目前篩選條件下無題目」，導航停用 |
| `fitz` 未安裝 | 截圖按鈕停用；文字審核功能正常運作 |
| `json_path` 不存在 / 格式錯誤 | Canvas 顯示「JSON 不可用」，文字審核不受影響 |
| PDF 找不到 | Canvas 顯示「找不到 PDF」，文字審核不受影響 |
| entity 在 JSON 中找不到 | Canvas 顯示「題目資料不可用」 |
| 選擇題在 DB 中無選項記錄 | 選項區顯示灰色提示，不 crash |
| `stem_text` 編輯框留空後點確認 | `showwarning` 提示，不執行寫入 |
| 視窗中途關閉 | `WM_DELETE_WINDOW` 確保 `_conn.close()` |
| 切題時預覽 widget 短暫不存在 | `try/except tk.TclError` 靜默忽略 |

**`crop_path` 回寫 DB 機制：**
截圖成功後自動 `UPDATE questions SET crop_path = ?`，下次開啟工具直接讀取，不重新生成。

---

### `src/db_importer_gui.py` — 入庫視窗介面（Phase 7，2026-04-29）

**零額外依賴**（僅使用 Python 內建 `tkinter`）；透過 `subprocess` 呼叫 `venv_marker` 環境的 Python 執行管線，支援背景執行 + 即時 Log 串流。

**啟動方式：**

```bash
python src/db_importer_gui.py
```

**視窗版面：**

```
┌─────────────────────────────────────────────────────────────────┐
│  ExamParser 入庫工具（Phase 7）                                   │
├──────────────────────────────────────────────────────────────────┤
│ ┌── 輸入設定 ─────────────────────────────────────────────────┐  │
│ │ PDF 路徑   [________________________________] [瀏覽]         │  │
│ │ 版型配置   [layout_configs/CAP.yaml_________] [瀏覽] [自動]  │  │
│ │ 場次目錄   [data/output/runs/20260429_02____] [瀏覽] [自動]  │  │
│ │ 資料庫     [data/database/exam_test.db______] [瀏覽]         │  │
│ └─────────────────────────────────────────────────────────────┘  │
│ ┌── Phase 4 管線旗標 ─────────────────────────────────────────┐  │
│ │ ☐ --rescue-forms ─ HA114/M 補救   ☐ --classify ─ AI 分類   │  │
│ │ ☐ --verify ─ AI 審查              ☐ --correct ─ Vision 修正 │  │
│ │ ☑ --group ─ 規則聚合（必選）      ☐ --vision-rebuild ─ 慢   │  │
│ │ ☐ 跳過 OCR（沿用現有 extracted_data.json）                   │  │
│ └─────────────────────────────────────────────────────────────┘  │
│ ┌── 入庫設定 ─────────────────────────────────────────────────┐  │
│ │ 版型代號 [CAP__]  備註 [______________________]              │  │
│ │ ☐ 標記為測試資料 (is_test=1)                                 │  │
│ └─────────────────────────────────────────────────────────────┘  │
│ ┌── 進度 Log（深色背景，彩色標注）──────────────────────────────┐ │
│ │  =====  Stage 1：OCR + Phase 4 管線  =====                   │ │
│ │  $ python src/main.py --input ... --group                     │ │
│ │  Recognizing Layout: 100%|████| 13/13                         │ │
│ │  ✓ Stage 1 完成                                               │ │
│ │  =====  Stage 2：題庫入庫  =====                              │ │
│ │  ✓ 入庫完成                                                   │ │
│ └──────────────────────────────────────────────────────────────┘ │
├──────────────────────────────────────────────────────────────────┤
│  [▶ 開始執行]  [■ 中止]   就緒                                   │
└──────────────────────────────────────────────────────────────────┘
```

**操作流程：**

1. **選擇 PDF**：點「瀏覽」選取 PDF 檔，視窗自動偵測版型代號（CAP/NA114/HA114/M）並填入版型 YAML 路徑。
2. **確認旗標**：預設只勾 `--group`；HA114/M 版需加 `--rescue-forms`；若有 ANTHROPIC_API_KEY 可勾 `--classify`。
3. **填入庫設定**：確認版型代號，選填備註，測試資料勾 `is_test`。
4. **開始執行**：點「▶ 開始執行」→ 背景執行兩個階段 → Log 即時串流。
5. **完成提示**：Stage 2 成功後彈出 messagebox，建議前往 `review_tool.py` 審核。

**版型自動偵測規則（`_guess_version`）：**

| PDF 檔名包含 | 偵測版型 | 對應 YAML |
|------------|---------|----------|
| 3位數字 + `P`（如 `113P`, `114P`） | CAP | `layout_configs/CAP.yaml` |
| `NA114` | NA114 | `layout_configs/NA114.yaml` |
| `HA114` | HA114 | （無對應 YAML，手動選） |
| `(M)` | M | （無對應 YAML，手動選） |

**兩階段管線設計：**

| 階段 | 呼叫 | 說明 |
|------|------|------|
| Stage 1 | `python src/main.py` | OCR + Phase 4（含 `--group`） |
| Stage 2 | `python src/db_importer.py` | 將 `question_entities.json` 入庫 |

Stage 2 僅在 Stage 1 成功（exit=0）且 `question_entities.json` 存在時自動執行。

**「跳過 OCR」模式：**
勾選後，Stage 1 改用 `--json <rundir>/<pdf_stem>/extracted_data.json` 代替 `--input <pdf>`，不重跑 Marker（節省 5–10 分鐘），適合 `--group` 參數調整後重試。

**Log 色彩對應：**

| 色彩 | 觸發條件 |
|------|---------|
| 綠色（`ok`） | 含 `✓`、`完成`、`done`、`已匯入` |
| 黃色（`warn`） | 含 `warning`、`⚠`、`警告`、`跳過` |
| 紅色（`error`）| 含 `error`、`Traceback`、`✗`、`找不到`、`失敗` |
| 藍色（`info`） | 含縮排或 `Phase` 前綴的行 |
| 紫色粗體（`stage`）| Stage 分隔線與標題 |

**`ImporterApp` 主要方法：**

| 方法 | 說明 |
|------|------|
| `_build_paths(parent)` | PDF / 版型 / 場次 / DB 四列路徑輸入 + 瀏覽按鈕 |
| `_build_flags(parent)` | 7 個管線旗標 Checkbutton（含 --second-verify）+ 跳過 OCR 開關 |
| `_build_import_settings(parent)` | 版型代號、備註、測試資料旗標 |
| `_build_log(parent)` | 深色 ScrolledText + 5 個色彩 tag |
| `_on_pdf_changed(*_)` | PDF 路徑變動時自動填版型代號 + YAML 路徑 |
| `_start()` | 驗證輸入 → 清 Log → 啟動背景 Thread |
| `_stop()` | 呼叫 `proc.terminate()` 中止子行程 |
| `_pipeline()` | 背景執行緒：Stage 1 → Stage 2 |
| `_run_subprocess(cmd)` | `Popen` + `readline` 迴圈串流至 Log，回傳 exit code |
| `_log(text, tag)` | `root.after(0, ...)` 執行緒安全更新 Log |
| `_next_rundir()` | 產生 `data/output/runs/YYYYMMDD_NN`（自動遞增避免衝突） |

---

### `src/db_manager_gui.py` — 資料庫批次管理介面（Phase 7，2026-05-05）

**零額外依賴**（僅使用 Python 內建 `tkinter`）。

**啟動方式：**

```bash
python src/db_manager_gui.py
# 或透過桌面捷徑 ExamParser - Manager
```

**視窗版面：**

```
┌─────────────────────────────────────────────────────────────────┐
│  ExamParser — 資料庫管理員                                        │
├──────────────────────────────────────────────────────────────────┤
│ 資料庫路徑  [data/database/exam_test.db____________] [瀏覽][載入] │
├──────────────────────────────────────────────────────────────────┤
│ 📁 未分組                                                         │
│   sample1(NA114).pdf   NA114  20260417_01  22  18  2026-04-17    │
│   sample2(HA114).pdf   HA114  20260418_01  10   8  2026-04-18    │
│ 📁 112年會考                                                      │
│   112S_Math.pdf        CAP    20260501_01  25  25  2026-05-01    │
├──────────────────────────────────────────────────────────────────┤
│ [整批刪除]  [設定群組]  [清除群組]   共 3 個批次，57 道頂層題目    │
└──────────────────────────────────────────────────────────────────┘
```

**Treeview 結構：**
- 群組節點：`iid = "group::{group_name}"`，字型加粗，資料夾 emoji
- 來源節點：`iid = "src::{source_id}"`，`ttk.Treeview` 子節點，顯示版本 / 場次 / 題數 / 已審核數 / 匯入時間

**Schema Migration（`_ensure_schema`）：**
`exam_sources` 表加入 `group_name TEXT`，首次開啟舊資料庫時自動執行 `ALTER TABLE ADD COLUMN`（冪等）。

**主要操作：**

| 按鈕 | 說明 |
|------|------|
| 整批刪除 | 確認後對選取的 source_id 執行 `DELETE FROM exam_sources`，CASCADE 連帶刪除 questions / options / assets |
| 設定群組 | `simpledialog.askstring` 輸入群組名；留空 → 清除群組（等同「清除群組」按鈕） |
| 清除群組 | 將選取批次的 `group_name` 設為 `NULL`，移回「未分組」 |

**`DbManagerApp` 主要方法：**

| 方法 | 說明 |
|------|------|
| `_ensure_schema(conn)` | Schema migration（module-level 函式） |
| `_load_data()` | `GROUP BY source_id` 查詢，重建 Treeview（群組 → 來源） |
| `_get_selected_source_ids()` | 過濾選取項，只取 `src::` 前綴的節點 |
| `_on_delete()` | 統計題目數後二次確認，CASCADE DELETE |
| `_on_set_group()` | askstring → UPDATE group_name |
| `_on_clear_group()` | UPDATE group_name = NULL |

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

### 已知限制

| 問題 | 狀態 | 後續 |
|------|------|------|
| 雙欄版型選項被塞入 `question_stem` block | ✅ Phase 4.6 `--vision-rebuild` 已解決 |
| 有外框選擇題塌縮為 Form（無外框） | ✅ Phase 4 `--rescue-forms` 已解決 |
| 選項文字遺漏、負號缺失 | ✅ `--correct` 修正，`--vision-rebuild` 二次驗證 |
| CAP 版型：OCR 將題幹 + 選項塞入同一 block，或選項 block `role=None` | ✅ `rule_fallback: true`（2026-04-28）解決 23/25 道選擇題；Q1 LaTeX 選項保留人工審核，Q4 純圖示選項無法提取 |
| CAP 版型：題組引言 SectionHeader 因版本措辭差異（「敘述後」vs「選文後」）未被 decoration_patterns 匹配，誤切 section 導致 section_gate 過濾後續題目（114P Q24/Q25） | ✅ `CAP.yaml` 改為 `"請閱讀下列"`（更通用前綴）；`apply_roles()` 修正為對 SectionHeader 的 decoration 判斷永遠優先執行（2026-04-29） |
| CAP 版型（114P_Math）Q3 缺第 (D) 選項 | ⚠️ Marker OCR miss，p2 原始 block 就只有 (A)(B)(C)；`review_priority=1.0` 於審核工具置頂 | 人工審核補齊 |
| 孤立字元辨識失敗（`∠`→`乙`）| ⚠️ `--vision-rebuild` 單題截圖可部分改善；`tests/scan_ocr_chars.py` 可掃描現有 JSON 找出疑似誤讀（2026-05-04 新增） | ✅ `--second-verify` 整題截圖重驗（2026-05-05 實作，信心度 0.88 門檻自動更新） |
| 裝飾文字（年班號）仍輸出 | ⚠️ `role="decoration"` 已標注 | Phase 5 過濾 |
| 多 section 同頁同題號（如填充 Q1 + 計算 Q1）section 標記偶有誤歸 | ⚠️ sort_blocks 空間排序架構限制；精熟題 Q1–Q5 可能歸入計算題 section | 需語意分欄方能根治 |
| ResultArbiter cross_compare 以 (page, question_no) 為 key | ✅ 2026-05-04 修正：同頁多大題重號時直接跳過 Vision 仲裁；最終排序改為 (section_id, question_no) | — |
| `--layout-config` 版型必須與樣本版型匹配 | ⚠️ NA114.yaml 的 y_max=45 若套用至 HA114/M 版，會誤刪 y<45 的合法 section block | 每個版型必須使用對應 YAML，不可混用 |
| CAP 版型在執行 `--classify` 後再 `--group`：AI 將 `(1)/(2)` 子題標為 `continuation`，導致子題合入父題 stem_text | ⚠️ AI 分類對子題格式理解不足，`rule_fallback` 無法補救（AI 角色優先） | 建議 CAP 版型直接用 `--group`（不加 `--classify`），`rule_fallback` 即可完整處理所有選項與子題 |

---

## 五、測試與驗收工具（Phase 8，2026-05-03）

| 腳本 | 執行方式 | 說明 |
|------|---------|------|
| `tests/smoke_test.py` | `python tests/smoke_test.py --format na114\|ha114\|cap` 或 `--all` | E2E 煙霧測試：管線輸出 + 7 項品質驗收（blocks、entities、題數、(section_id,q_no) 唯一性、stem_text 覆蓋率、OCR 字元替換、LaTeX 選用） |
| `tests/scan_ocr_chars.py` | `python tests/scan_ocr_chars.py [dir_or_json]` | 掃描 extracted_data.json 的已知 OCR 字元替換（`∠→乙` 等），報告疑似位置與修正建議；退出碼 1 表示有發現 |
| `tests/test_second_verifier_unit.py` | `python tests/test_second_verifier_unit.py` | `SecondVerifier` 單元測試（22 tests，mock Vision API，0 token）；涵蓋觸發條件 T1–T4、信心度三區間 T5–T7、選項重建 T8–T9、API 失敗 T10、頁碼越界 T11 |

**smoke_test 驗收項目（run_scenario）：**

| # | 檢查 | 通過條件 |
|---|------|---------|
| 1 | extracted_data.json 可解析 | blocks > 0 |
| 2 | question_entities.json 可解析 | entities > 0 |
| 3 | 題數達標 | ≥ `min_q`（na114:15、ha114:5、cap:20） |
| 4 | 複合鍵不重複 | `(section_id, question_no)` 全局唯一 |
| 5 | stem_text 覆蓋率 | ≥ 80% |
| 6 | OCR 字元替換 | 無 `∠→乙` 等已知替換模式 |
| 7 | LaTeX（選用）| 至少 1 題含 `$`（僅 `need_latex=True` 場景） |
