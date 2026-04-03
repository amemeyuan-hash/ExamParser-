# 專案進度記錄：台灣考卷 PDF 解析工具

---

## 專案目標

將台灣考卷（掃描 PDF）自動化解析，擷取文字、數學公式、幾何圖形，最終輸出為結構化 JSON 與 Word 文件。

**六階段計畫（2026-04-01 修訂）：**

| 階段 | 重點任務 | 狀態 |
|------|---------|------|
| 第一階段 | OCR 工具評估與選定 | ✅ 結案（2026-03-29） |
| 第二階段 | Marker 管線整合，輸出結構化 JSON | ✅ 結案（2026-03-31） |
| 第三階段 | Word 輸出 + 版型配置機制 | ✅ 結案（2026-04-02） |
| 第四階段 | Role 標注 + 題目實體化（AI 介入） | 🔄 進行中 |
| 第五階段 | SQL 題庫入庫 + 調用介面 | ⏳ 待規劃 |
| 第六階段 | 會考題本格式擴展 | ⏳ 待規劃 |

---

## 第一階段：OCR 工具評估（結案，2026-03-29）

**關鍵發現：** 目標考卷為掃描 PDF，文字層不存在，原 PyMuPDF `get_text("blocks")` 管線無效。改為 OCR 管線，評估四種工具。

**工具比較：**

| 工具 | 繁體中文 | 數學公式 | bbox | 適用性 |
|------|---------|---------|------|--------|
| pymupdf4llm | ❌ 繁簡混淆 | ❌ 完全丟失 | ❌ 無座標 | ❌ |
| PaddleOCR | ✅ 高準確率 | ❌ 純文字 | ✅ | 🟡 文字可用，無 LaTeX |
| **Marker 1.10.2** | ✅ | ✅ LaTeX | ✅ | ✅ **選定** |
| Pix2Text | ➖ | 🟡 結構雜亂 | ➖ | ❌ |

**選定 Marker**：唯一同時輸出繁體中文 + LaTeX + bbox 的工具。執行速度約 8 分鐘/份（CPU），為已知限制。

**Marker API（1.x 正確用法）：**
```python
from marker.converters.pdf import PdfConverter
from marker.models import create_model_dict
converter = PdfConverter(artifact_dict=create_model_dict(),
                         renderer="marker.renderers.json.JSONRenderer")
rendered = converter(pdf_path)
# rendered.children → 頁面；page.children → block 列表
# ListGroup.html 只含 content-ref，實際文字在 block.children[].html
```

詳細實驗記錄見 `experiments/` 及 `TEST_REPORT.md`。

---

## 第二階段：Marker 管線整合（結案，2026-03-31）

### 完成項目

- [x] `src/extractor.py` 重寫：Marker PdfConverter 管線、遞迴解析 `_flatten_block()`
- [x] 雙欄排序、圖片截取（`_extract_figures()`）、圖片題目關聯（`_associate_figures()`）
- [x] DocLayout-YOLO 補建（`--doclayout`）：sample5 補建 0 → 17 Figure ✅
- [x] 5 份樣本全部跑通（見 TEST_REPORT.md 場次 #1–#3）

### 已知 Marker 上游限制（不在管線修正範圍內）

| 問題 | 根源 | 後續 |
|------|------|------|
| 有外框選擇題塌縮為單一 Form（sample2/4/6） | Surya layout model | Phase 4 VLM 補救 |
| 選項文字偶有遺漏、負號 OCR 缺失 | Marker surya OCR | Phase 4 評估 |
| 小型幾何圖低於 Marker 偵測門檻 | Surya layout model | 已由 DocLayout-YOLO 補建解決 |

---

## 第三階段：Word 輸出 + 版型配置（結案，2026-04-02）

### 技術路徑

| 任務 | 方案 | 狀態 |
|------|------|------|
| LaTeX → Word 公式 | `latex2mathml` → MathML → `MML2OMML.XSL` → OMML | ✅ 實作完成 |
| 圖片嵌入 | python-docx `add_picture()`，依 bbox pt 比例縮放 | ✅ 實作完成 |
| 題目跨頁防護 | `keep_with_next` 段落屬性，題幹 regex 分組 | ✅ 實作完成 |
| 表格數字歧義 | `_html_to_text()` 加 `</td>` → `' \| '` 分隔 | ✅ 已修正 |
| Form 塌縮提示 | 面積比 ≥ 25% 輸出警告段落 | ✅ 實作完成 |
| 章節標題分節 | `sort_blocks` SectionHeader 強制 full_width | ✅ 實作完成 |
| 版型配置介入排序 | `LayoutConfig` + `layout_configs/NA114.yaml`，`section_dividers` 控制分節點 | ✅ 實作完成 |
| role 自動標注 | `LayoutConfig.apply_roles()` 依版型 YAML 填入 `section` / `decoration` | ✅ 實作完成 |

### 完成項目

- [x] `src/exporter.py` 實作完成（2026-04-01）：`ExamExporter` 類別，LaTeX → OMML，圖片嵌入，題目分組
- [x] `assets/MML2OMML.XSL` 從 Office 安裝目錄取得，放置 `assets/`
- [x] `src/main.py` 新增 `--word` / `--json` 參數，支援純 Word 輸出模式
- [x] `_html_to_text()` 表格分隔修正（`</td>` → `' | '`，`</tr>` → `'\n'`）
- [x] `sort_blocks()` SectionHeader 強制 full_width（2026-04-01）
- [x] `extractor.py` sort_input 傳入實際 block_type；所有 block dict 預留 `"role": null`
- [x] sample1 Word 輸出驗證（2026-04-01）：6 個 OMML 公式，2 張嵌入圖片，61 段落，章節標題位置正確
- [x] 版型配置（LayoutConfig）機制實作（2026-04-01）：`layout_configs/NA114.yaml` + `src/layout_config.py`，修正右欄 SectionHeader 題目位移 regression
- [x] 版型配置驗證（2026-04-02）：y_max 修正為 45，block 數量恢復至 45，Q5–Q8 位置正確（場次 #7）

### Phase 3 收尾（已完成）

- [x] 圖片裁切加 padding（2026-04-02）：`_extract_figures()` 加 `FIGURE_PADDING = 8 pt`，clamp 至頁面邊界；3 張 Figure 各增加 16pt 寬高，無邊界溢出

### Phase 3 已確認不修正（移至後續階段）

| 問題 | 原因 | 後續 |
|------|------|------|
| 部分文字 OCR 缺字（如「歲」）、負號缺漏 | Marker/Surya OCR 精度限制，exporter 層無法補救 | Phase 4 VLM 補救評估 |
| 裝飾文字（年班號）仍輸出至 Word | `role="decoration"` 已標注，exporter 未做過濾 | Phase 4 決定是否跳過 |

### Phase 4 預留設計（已實作）

JSON 每個 block 預留 `"role": null` 欄位，供 Phase 4 AI 填入：

| role 值 | 意義 |
|---------|------|
| `"question_stem"` | 題幹（含題號） |
| `"option"` | 選項（A/B/C/D） |
| `"section"` | 章節標題 |
| `"decoration"` | 裝飾文字（年班號、評分說明等） |
| `"figure"` | 圖片 |
| `"equation"` | 獨立公式 |
| `null` | 未分類（Phase 4 處理前預設值） |

---

## 第四階段：Role 標注 + 題目實體化（進行中，2026-04-03）

### 完成項目

- [x] `src/role_classifier.py`：AI role 分類，Figure/Equation 直接推斷，其餘送 AI
  - SYSTEM_PROMPT 含 `continuation` role 定義與「無題號開頭 = 不是 question_stem」禁止規則
  - `classify_page()` 注入 `current_section` context（掃描同頁 section block 追蹤當前題型區段）
  - 解決填充題 / 計算題 `role: null` 問題（16 個 null → 0）
- [x] `src/entity_grouper.py`：規則引擎聚合，STEM_REGEX 為最終邊界裁決
  - 雙重驗證：AI 標 `question_stem` 但無題號格式 → 強制降級為 continuation
  - `continuation` block 文字合併至 `stem_text`，保留完整題幹
  - 新欄位：`stem_text`（合併後文字）、`continuations`（溯源 blocks）
- [x] `src/content_verifier.py`：AI OCR 品質審查，輸出 `verification_report.json`
- [x] `src/exporter.py`：新增 `EntityReviewExporter`，從 `question_entities.json` 輸出人工審核 Word
- [x] `ai_config.yaml`：API 接入口（model / api_key_env / batch_size / confidence_threshold）
- [x] `src/main.py`：新增 `--classify / --verify / --group / --ai-config / --review-word` 旗標

### 測試結果（sample1 / NA114，2026-04-03）

| 項目 | 初版結果 | 修正後結果 |
|------|---------|----------|
| role=null block | 16 | **0** |
| question_entities 數量 | 23（含假 Q25） | **22** |
| Q7 假實體 Q25 | 存在 | **消失**，stem_text 完整合併 |
| Content Verifier 問題偵測 | — | **15 個 block**，含 LaTeX 缺符號、OCR 錯字、題幹截斷 |

### 管線架構

```
extracted_data.json（Phase 3 輸出，role 由 layout_config 部分填入）
        ↓
Step 1：Role Classifier（AI）
  - Figure / Equation：block_type 直接推斷，不送 AI
  - 其餘 block：附帶 current_section 送 AI
  - role 值域：question_stem / option / section / continuation / decoration
  - confidence < 0.7 → needs_review = True

        ↓  （可選）
Step 1b：Content Verifier（AI）
  - 偵測 missing_char / broken_latex / incomplete_question
  - 輸出 verification_report.json（不修改 content，只附加 ocr_issues 欄位）

        ↓
Step 2：Entity Grouper（規則引擎）
  - STEM_REGEX 為最終邊界裁決（覆蓋 AI 誤標）
  - AI 誤標 question_stem 但無題號格式 → 強制 continuation
  - continuation 文字合併至 stem_text

        ↓
Step 3：question_entities.json
  - stem / stem_text / options[] / figures[] / equations[] / continuations[]
  - 供 Phase 5 SQL 入庫

        ↓  （可選）
Step 4：EntityReviewExporter
  - 輸出人工審核 Word（含 OCR 問題標注、continuation 備注）
```

### AI 介入規則（已驗證）

| 原則 | 實作 |
|------|------|
| AI 只做語義判斷 | Role 分類送 AI；Figure/Equation 由 block_type 直接推斷 |
| Section context 注入 | 每個 block 附帶 current_section，解決填充 / 計算題分類失靈 |
| 規則引擎做結構裁決 | STEM_REGEX 作為題號格式最終驗證，AI 無法覆蓋 |
| confidence 門檻 | < 0.7 標記 needs_review（可於 ai_config.yaml 調整） |
| 模型可配置 | ai_config.yaml 指定 model / api_key_env，不硬寫程式碼 |

### Phase 4.5 完成項目（2026-04-03）

- [x] `src/ocr_corrector.py`：Claude Vision 自動修正 OCR 問題 block
  - 僅處理含 `ocr_issues` 的 block，最小化 API 呼叫
  - 每 block 截取 PDF bbox 局部（3x 放大），base64 傳送
  - 修正結果寫入 `corrected_content`，保留原始 `content` 供 diff 比對
- [x] `src/main.py`：新增 `--correct` 旗標（需搭配 `--input` 提供 PDF 路徑）
- [x] `src/exporter.py`：`EntityReviewExporter._add_text()` 加入 diff 顯示
  - 有 `corrected_content` 且與原文不同時，輸出【原始】灰色刪除線 + 【修正】綠色粗體

### Phase 4.5 測試結果（sample1，2026-04-03）

| 項目 | 結果 |
|------|------|
| corrected_content 產出數 | 12 個 block |
| 修正正確 | 9/12（運算符補全、缺字修正、亂碼還原） |
| 修正失敗（未改） | 1/12：Q7 選項(B) `∠` → 仍回傳 `∠` |
| 過度修正 | 1/12：填充題 Q1 空白推斷負號（語意變更） |
| Review Word diff 顯示 | ✅ 已實作 |

### OCR 修正通病分析

| 問題 | 案例 | 根因 | 是否系統性 |
|------|------|------|----------|
| 孤立字元無法辨識 | `∠` 未修正為 `乙` | 單 block 截圖範圍太小，無選項 ABCD 上下文 | **是** |
| 過度修正語意 | 空白間距 → 推斷負號 | prompt 未限制「僅修正視覺可確認錯誤」 | **是** |

### 二次驗證設計（暫不實作，待更多樣本）

**方案 A：整題圖像驗證**（不需答案卷）
- 以 entity 為單位截取完整題目區域（stem 頂 → 最後 option 底）
- 送 Vision：完整圖片 + 所有 corrected_content → 輸出最終修正建議
- 解決小 block 無 context 問題（`∠/乙` 在 ABCD 並排時可正確判斷）
- CLI：`--second-verify`（待實作）

**方案 B：答案卷驗算**（需 answer_key.json）
- 使用者提供 `{"Q1": "C", "Q2": "D", ...}`，AI 驗算修正後題目並比對
- 可抓出過度修正語意的錯誤
- CLI：`--verify-answers`（待規劃）

**建議執行序列：**
```
第一輪：--verify --correct      ← 已完成
第二輪：--second-verify         ← 整題圖像重驗（待實作）
第三輪：--verify-answers        ← 答案卷驗算（待規劃）
```

### 待處理（Phase 4 剩餘）

- [ ] Form 塌縮補救：偵測 Form block 面積比 ≥ 25% → Claude Vision API 直接輸出題目 JSON
- [ ] OCR 二次驗證（--second-verify）：整題圖像重驗，解決孤立字元誤判
- [ ] 引入更多樣本驗證 ocr_corrector 系統性通病

---

## 第五階段：SQL 題庫入庫（待規劃）

### 目標

將 `question_entities.json` 永久儲存至 SQL 題庫，支援跨考卷的題目查詢與新考卷編排。

### Schema 設計（初稿）

```
QuestionGroups      ← 題組（一段引導文 + 多個子題，會考題本用）
    │
    ├─ Questions     ← 每一道題
    │       ├─ source_version  (NA114 / HA114 / ...)
    │       ├─ source_file     (原始 PDF 檔名)
    │       ├─ question_type   (choice / fill_in / calculation)
    │       ├─ stem_text       (題幹純文字)
    │       ├─ stem_latex      (題幹內 LaTeX，若有)
    │       ├─ knowledge_tag   (Phase 4 AI 標注，如「二元一次方程式」)
    │       └─ parent_group_id (FK → QuestionGroups，一般題為 null)
    │
    ├─ Options       ← 選擇題選項
    │       ├─ question_id (FK)
    │       ├─ label        (A / B / C / D)
    │       └─ option_text
    │
    └─ Assets        ← 圖片與公式
            ├─ question_id (FK)
            ├─ asset_type  (figure / equation)
            └─ file_path   (PNG 相對路徑)
```

**`parent_group_id` 說明：** 普通考卷的題目此欄為 `null`；會考題本的題組子題填入 `QuestionGroups.id`。現在設計時就加入此欄，未來擴展零改動。

### 實作工具

- **SQLite**（Python 內建 `sqlite3`）：無需額外安裝，適合單機題庫
- 若未來需要多人共用或網頁調用，再遷移至 PostgreSQL

---

## 第六階段：會考題本擴展（待規劃）

### 與一般考卷的關鍵差異

| 差異項 | 一般校用考卷 | 台灣國中會考題本 |
|--------|-----------|----------------|
| 版面 | 雙欄 | 單欄（多為 A4 兩頁一組） |
| 題組 | 無（每題獨立） | 有（引導文 + 2–3 子題） |
| 資訊密度 | 中 | 高（圖文更緊密） |
| 標題格式 | 「一、選擇題」 | 更複雜的分題說明 |

### 需要的架構調整

1. `layout_configs/CAP.yaml` — 單欄版型配置（`layout.type: single_column`）
2. Entity Grouper 加入題組邏輯：偵測「引導文」→ 聚合後續子題到同一 `QuestionGroup`
3. SQL 的 `QuestionGroups` 表在 Phase 5 已預留，此階段直接使用
