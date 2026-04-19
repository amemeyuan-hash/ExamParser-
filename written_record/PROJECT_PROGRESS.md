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
| 第四階段 | Role 標注 + 題目實體化 + 多源交叉驗證 + Section 標記（AI 介入） | ✅ 結案（2026-04-17） |
| 第五階段 | SQL 題庫入庫 + 出庫介面 | ⏳ 進行中 |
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

## 第四階段：Role 標注 + 題目實體化（結案，2026-04-17）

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

### 管線架構（Phase 4.6 最終版）

```
extracted_data.json（Phase 3 輸出，role 由 layout_config 部分填入）
        ↓
Step 0（可選）：FormRescuer（--rescue-forms）
  - 偵測 Form block 面積比 ≥ 25%
  - 整塊截圖 → Claude Vision → 展開合成 blocks（source="form_rescued"）

        ↓
Step 1：Role Classifier（--classify）
  - Figure / Equation：block_type 直接推斷，不送 AI
  - 其餘 block：附帶 current_section 送 AI
  - role 值域：question_stem / option / section / continuation / decoration
  - confidence < 0.7 → needs_review = True

        ↓  （可選）
Step 2：Content Verifier（--verify）
  - 偵測 missing_char / broken_latex / incomplete_question
  - 輸出 verification_report.json（附加 ocr_issues 欄位，不修改 content）

        ↓  （可選，需 --input PDF）
Step 2b：OcrCorrector（--correct）
  - 有 ocr_issues 的 block 截圖 3x → Claude Vision 修正
  - 寫入 corrected_content，原始 content 保留

        ↓
Step 3：Entity Grouper（--group）
  - STEM_REGEX 為最終邊界裁決（覆蓋 AI 誤標）
  - continuation 文字合併至 stem_text
  - 輸出 question_entities.json（初版）

        ↓  （可選，需 --input PDF + 先執行 --group）
Step 4：Vision 整頁重建 + 多源交叉驗證（--vision-rebuild）
  - PageVisionRebuilder：偵測問題頁 → 整頁 2x 截圖 → Vision → 結構化 JSON
  - ResultArbiter：
      cross_compare → consistent（保留）/ divergent（需仲裁）
      divergent 題目：bbox 聯集 3x 截圖 → Vision 單題重建
      批次文字 API 評鑑（≤5 題/批）→ chosen_source / confidence
      entity 附加 arbiter 欄位，confidence < 0.8 → has_review = True
  - 覆寫 question_entities.json（最終版）

        ↓  （可選）
Step 5（展示）：EntityReviewExporter（--review-word）
  - 輸出人工審核 Word
  - 含 OCR 問題標注 + corrected_content diff + arbiter 來源標注（透過 source="vision_rebuilt"）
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

### 多樣本驗證結果（2026-04-13，場次 #8）

對 sample2/3/4/5 執行完整 Phase 4 管線（classify → verify → correct → group → review-word），沿用 20260330_01 OCR 輸出（跳過 Marker 重跑）。

| 樣本 | Blocks | OCR 問題 | 修正數 | 題目實體 |
|------|--------|---------|--------|---------|
| sample2(HA114) | 18 | 8 | 8 | 9 |
| sample3(KA114) | 65 | 16 | 16 | 18 |
| sample4(M) | 18 | 7 | 7 | 9 |
| sample5(NA114figure) | 74 | 16 | 16 | 22 |

**通病確認（跨 4 份樣本）：**

| 通病 | 出現次數 | 是否系統性 |
|------|---------|----------|
| `incomplete_question`（題幹截斷） | 32 | ✅ 全 4 份 |
| `missing_char`（缺字/符號） | 28 | ✅ 全 4 份 |
| `broken_latex`（LaTeX 殘缺） | 13 | ✅ 全 4 份 |
| Form 塌縮（選項全部遺失） | sample2/4 | ✅ 已知版型通病 |

**Vision 修正品質：** corrected_content 產出率 100%（每份樣本 OCR 問題數 = 修正數），基本符號補全（減號、LaTeX 格式）準確率高，但孤立字元問題（`∠`→`乙`）尚未系統驗證。

### Phase 4.6 完成項目（2026-04-14）

- [x] **Form 塌縮補救（`--rescue-forms`）**：`src/form_rescuer.py` 實作，面積比 ≥ 25% 整塊截圖 → Vision → 展開合成 blocks
  - sample2(HA114)：9 題 → 41 blocks；sample4(M)：10 題 → 50 blocks
  - 驗證通過（場次 20260413_02/03/04）

- [x] **整頁 Vision 重建（`--vision-rebuild` Step 1）**：`src/page_vision_rebuilder.py`
  - 偵測條件：`incomplete_question` 比例 ≥ 30% OR entity options 空但 stem 含 "(A)"
  - 整頁 2x 截圖 → Claude Vision → `{page_no: [{question_no, stem, options}]}`

- [x] **多源交叉驗證 + 信心度評鑑（`--vision-rebuild` Step 2）**：`src/result_arbiter.py`
  - OCR entities × Vision pages 按 (page, question_no) 配對 → consistent / divergent
  - divergent 題目：題目區域 bbox 聯集 3x 截圖 → Vision 單題重建
  - 批次文字 API 評鑑（≤5 題/批）→ chosen_source / final_stem / final_options / confidence
  - entity 新增 `arbiter` 欄位（`EntityReviewExporter` 向下相容）

- [x] `src/main.py` 新增 `--vision-rebuild` flag，插入 Step 4（`--group` 之後）

### sample2(HA114) 雙欄修復驗證（2026-04-14，場次 20260413_04）

| 題目 | 修復前 | 修復後 | 來源 | 信心度 |
|------|--------|--------|------|--------|
| Q2, Q4, Q5 | 2–3 opts（殘缺） | 4 opts | vision_question | 0.95–0.97 |
| Q6, Q7, Q8 | 0 opts（選項塞入題幹） | 4 opts | vision_question | 0.96–0.97 |
| Q9, Q10 | 0 opts（無法識別） | 4 opts | vision_page | 0.93 |
| 其餘 14 題 | 一致 | 直接保留 OCR | — | 1.0 |

**8 道題進入仲裁，全部成功修復；0 道信心度 < 0.8。**

### Phase 4.7 完成項目（2026-04-17）

- [x] **Section 標記（`assign_section_ids()`）**：`src/utils.py` 新增函式
  - 掃描已排序 blocks，依 `role=="section"` 或 `block_type=="SectionHeader"` 遞增計數
  - 排除答題空白標記（`^【.*】` regex），如「【解】」「【答】」
  - 就地（in-place）為每個 block 加入 `section_id`（int）與 `section_label`（str）
  - 呼叫位置：`extractor.extract_raw_data()` 末尾 + `entity_grouper.group()` 開頭（向後相容舊版 JSON）
  - entity dict 新增 `section_id` / `section_label` 欄位，供 Phase 5 SQL composite key 使用

- [x] **EntityReviewExporter section header 渲染**：`src/exporter.py` 更新
  - `export()` 在 section_label 變更時插入 Heading 2（靠左，段前 10pt）
  - 換頁後 sentinel 重置，確保新頁 section header 重新輸出
  - review Word 中不同 section 的題目在視覺上明確分隔

### 20260417_01 試驗發現的問題（已修正）

| 問題 | 現象 | 根因 | 修正方式 |
|------|------|------|---------|
| 【解】被視為 section 邊界 | 計算題「【解】」標記導致 section_id 遞增，後續 block 被標記為新 section | `role="section"` 被 AI 分類填入（非 continuation） | 加入 `_ANSWER_SPACE_PATTERN = re.compile(r'^【.*】')` 排除邏輯 |
| HA114 套用 NA114 yaml 的 y_max 過濾 | sample2(HA114) 的「二、非選擇題-填充」標題（y=31）被過濾掉，填充題 Q1–Q5 誤繼承選擇題 section | NA114.yaml `ignore_regions.y_max=45` 設計針對 NA114 頁首（y=43），HA114 合法內容在 y<45 | sample2 不加 `--layout-config` 重跑 |
| sample4 選擇題全部缺失 | 10 道選擇題未出現在 question_entities.json | M 版選擇題塌縮為 Form block，未加 `--rescue-forms` | sample4 補加 `--rescue-forms` 重跑 |

### 殘留限制（架構性，未修正）

| 限制 | 說明 |
|------|------|
| 精熟 Q1–Q5 歸入計算題 section | sort_blocks 按 Y 軸輸出：右欄精熟題（y=504–832）位於左欄計算題（y=501）之後，assign_section_ids 線性掃描將其標為計算題 section |
| ResultArbiter (page, question_no) key 衝突 | 同頁多 section 同號題目（如填充 Q1 + 計算 Q1）使用同 key 進行 cross_compare，造成 entity 順序干擾；需改為 (section_id, question_no) |

### 待處理（Phase 4 剩餘）

- [ ] 人工核對 sample2 / sample4 review Word（20260417_01 重跑後）
- [ ] sample5 幾何圖補建：補跑 `--input sample5 --doclayout` 重建 Figure blocks
- [ ] ResultArbiter key 改為 (section_id, question_no)，解決多 section 同號題目干擾
- [ ] OCR 孤立字元問題（`∠`→`乙`）：`--vision-rebuild` 已部分改善（單題截圖含上下文），待系統驗證
- [ ] `--second-verify`：整題圖像重驗方案（若 `--vision-rebuild` 未完全覆蓋時備用）

---

## 第五階段：SQL 題庫入庫 + 出庫（進行中，2026-04-19）

### 完成項目

- [x] **SQLite 資料庫建立（2026-04-18）**：`src/db_init.py` + `data/database/exam_test.db`
  - 4 張資料表：`exam_sources` / `questions` / `options` / `assets`
  - 5 個索引，`(source_id, section_id, question_no)` UNIQUE composite key
  - `exam_sources.is_test` / `note` 欄位標記測試資料

- [x] **入庫程式（2026-04-18）**：`src/db_importer.py`
  - 從 `question_entities.json` 批次匯入，UNIQUE 衝突自動跳過
  - `question_type` 從 `section_label` 推斷（填充 / 計算 / `(?<!非)選擇`）
  - `--test --note` 旗標標記測試資料
  - sample2(HA114) 測試匯入：20 題插入、2 題跳過（已知架構限制）、40 選項、3 圖文

- [x] **CLI 出庫程式（2026-04-19）**：`src/db_exporter.py`
  - `ExportFilter` dataclass（5 個篩選維度）+ `parse_question_nos("1-5,8,10")` 解析器
  - `DbExporter.query()` 動態 WHERE 子句，附掛 options / assets
  - `format_question()` 清除 OCR 前置殘留（`_STEM_PREFIX_RE` / `_OPT_PREFIX_RE`）
  - `format_all()` 依 (source_file, section_label) 分組輸出，含來源標頭
  - CLI 5 個篩選旗標（`--source-version` / `--run-dir` / `--type` / `--section` / `--question-nos`）

- [x] **出庫視窗介面（2026-04-19）**：`src/db_exporter_gui.py`
  - 零額外依賴（Python 內建 tkinter）
  - 啟動自動載入 DB：版型 / 場次 Listbox 動態填入，狀態列顯示題目總數
  - 版型 / 場次多選 Listbox（空選 = 全部）
  - 題型三個 Checkbutton、題號範圍 Entry、包含測試資料 Checkbutton
  - 預覽區（前 10 題 ScrolledText）、輸出路徑瀏覽（預設時間戳記檔名）
  - 完整錯誤提示（DB 不存在、輸出路徑未設定等）

---

### Schema 設計（已實作版本，取代舊初稿）

```
exam_sources     ← 考卷來源（一份 PDF + 場次 = 一筆）
    │
    └─ questions ← 每一道題
            │       ├─ source_id      (FK → exam_sources)
            │       ├─ question_no    (題號)
            │       ├─ section_id     (assign_section_ids 編號)
            │       ├─ section_label  (章節標題文字)
            │       ├─ question_type  (choice / fill_in / calculation)
            │       ├─ page           (頁碼)
            │       ├─ stem_text      (完整題幹)
            │       ├─ has_review     (需人工審閱)
            │       ├─ arbiter_chosen_source
            │       └─ arbiter_confidence
            │
            ├─ options ← 選擇題選項
            │       ├─ question_id (FK)
            │       ├─ label       (A/B/C/D)
            │       └─ option_text
            │
            └─ assets  ← 圖片與公式
                    ├─ question_id (FK)
                    ├─ asset_type  (figure / equation)
                    └─ file_path   (圖片相對路徑 / LaTeX 字串)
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
