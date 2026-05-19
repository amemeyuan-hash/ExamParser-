# 專案進度記錄：台灣考卷 PDF 解析工具

---

## 專案目標

將台灣考卷（掃描 PDF）自動化解析，擷取文字、數學公式、幾何圖形，最終輸出為結構化 JSON 與 Word 文件。

**九階段計畫（2026-05-19 修訂）：**

| 階段             | 重點任務                                                        | 狀態                  |
| ---------------- | --------------------------------------------------------------- | --------------------- |
| 第一階段         | OCR 工具評估與選定                                              | ✅ 結案（2026-03-29） |
| 第二階段         | Marker 管線整合，輸出結構化 JSON                                | ✅ 結案（2026-03-31） |
| 第三階段         | Word 輸出 + 版型配置機制                                        | ✅ 結案（2026-04-02） |
| 第四階段         | Role 標注 + 題目實體化 + 多源交叉驗證 + Section 標記（AI 介入） | ✅ 結案（2026-04-17） |
| 第五階段 5.1–5.4 | SQL 題庫入庫 + 出庫 CLI + 出庫 GUI + Schema HITL 補強           | ✅ 結案（2026-04-20） |
| 第五階段 5.5     | HITL 審核介面 `review_tool.py`                                  | ✅ 結案（2026-04-24） |
| 第六階段         | 會考題本格式擴展（多版型 PDF 支援）                             | ✅ 結案（2026-04-25） |
| 第七階段         | 專案全面視窗介面化（三套 GUI + math_fixer 強化）                | ✅ 結案（2026-05-03） |
| 第八階段         | 系統整合測試與正式部署                                          | ✅ 結案（2026-05-03） |
| 第九階段         | 答案鍵驗證整合 + second_verifier 接入 + GitHub 上架             | ✅ 結案（2026-05-19） |

---

## 第一階段：OCR 工具評估（結案，2026-03-29）

**關鍵發現：** 目標考卷為掃描 PDF，文字層不存在，原 PyMuPDF `get_text("blocks")` 管線無效。改為 OCR 管線，評估四種工具。

**工具比較：**

| 工具              | 繁體中文    | 數學公式    | bbox      | 適用性                |
| ----------------- | ----------- | ----------- | --------- | --------------------- |
| pymupdf4llm       | ❌ 繁簡混淆 | ❌ 完全丟失 | ❌ 無座標 | ❌                    |
| PaddleOCR         | ✅ 高準確率 | ❌ 純文字   | ✅        | 🟡 文字可用，無 LaTeX |
| **Marker 1.10.2** | ✅          | ✅ LaTeX    | ✅        | ✅ **選定**           |
| Pix2Text          | ➖          | 🟡 結構雜亂 | ➖        | ❌                    |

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

| 問題                                       | 根源               | 後續                         |
| ------------------------------------------ | ------------------ | ---------------------------- |
| 有外框選擇題塌縮為單一 Form（sample2/4/6） | Surya layout model | Phase 4 VLM 補救             |
| 選項文字偶有遺漏、負號 OCR 缺失            | Marker surya OCR   | Phase 4 評估                 |
| 小型幾何圖低於 Marker 偵測門檻             | Surya layout model | 已由 DocLayout-YOLO 補建解決 |

---

## 第三階段：Word 輸出 + 版型配置（結案，2026-04-02）

### 技術路徑

| 任務              | 方案                                                                        | 狀態        |
| ----------------- | --------------------------------------------------------------------------- | ----------- |
| LaTeX → Word 公式 | `latex2mathml` → MathML → `MML2OMML.XSL` → OMML                             | ✅ 實作完成 |
| 圖片嵌入          | python-docx `add_picture()`，依 bbox pt 比例縮放                            | ✅ 實作完成 |
| 題目跨頁防護      | `keep_with_next` 段落屬性，題幹 regex 分組                                  | ✅ 實作完成 |
| 表格數字歧義      | `_html_to_text()` 加 `</td>` → `' \| '` 分隔                                | ✅ 已修正   |
| Form 塌縮提示     | 面積比 ≥ 25% 輸出警告段落                                                   | ✅ 實作完成 |
| 章節標題分節      | `sort_blocks` SectionHeader 強制 full_width                                 | ✅ 實作完成 |
| 版型配置介入排序  | `LayoutConfig` + `layout_configs/NA114.yaml`，`section_dividers` 控制分節點 | ✅ 實作完成 |
| role 自動標注     | `LayoutConfig.apply_roles()` 依版型 YAML 填入 `section` / `decoration`      | ✅ 實作完成 |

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

| 問題                                    | 原因                                           | 後續                 |
| --------------------------------------- | ---------------------------------------------- | -------------------- |
| 部分文字 OCR 缺字（如「歲」）、負號缺漏 | Marker/Surya OCR 精度限制，exporter 層無法補救 | Phase 4 VLM 補救評估 |
| 裝飾文字（年班號）仍輸出至 Word         | `role="decoration"` 已標注，exporter 未做過濾  | Phase 4 決定是否跳過 |

### Phase 4 預留設計（已實作）

JSON 每個 block 預留 `"role": null` 欄位，供 Phase 4 AI 填入：

| role 值           | 意義                           |
| ----------------- | ------------------------------ |
| `"question_stem"` | 題幹（含題號）                 |
| `"option"`        | 選項（A/B/C/D）                |
| `"section"`       | 章節標題                       |
| `"decoration"`    | 裝飾文字（年班號、評分說明等） |
| `"figure"`        | 圖片                           |
| `"equation"`      | 獨立公式                       |
| `null`            | 未分類（Phase 4 處理前預設值） |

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

| 項目                      | 初版結果       | 修正後結果                                           |
| ------------------------- | -------------- | ---------------------------------------------------- |
| role=null block           | 16             | **0**                                                |
| question_entities 數量    | 23（含假 Q25） | **22**                                               |
| Q7 假實體 Q25             | 存在           | **消失**，stem_text 完整合併                         |
| Content Verifier 問題偵測 | —              | **15 個 block**，含 LaTeX 缺符號、OCR 錯字、題幹截斷 |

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

| 原則                 | 實作                                                       |
| -------------------- | ---------------------------------------------------------- |
| AI 只做語義判斷      | Role 分類送 AI；Figure/Equation 由 block_type 直接推斷     |
| Section context 注入 | 每個 block 附帶 current_section，解決填充 / 計算題分類失靈 |
| 規則引擎做結構裁決   | STEM_REGEX 作為題號格式最終驗證，AI 無法覆蓋               |
| confidence 門檻      | < 0.7 標記 needs_review（可於 ai_config.yaml 調整）        |
| 模型可配置           | ai_config.yaml 指定 model / api_key_env，不硬寫程式碼      |

### Phase 4.5 完成項目（2026-04-03）

- [x] `src/ocr_corrector.py`：Claude Vision 自動修正 OCR 問題 block
  - 僅處理含 `ocr_issues` 的 block，最小化 API 呼叫
  - 每 block 截取 PDF bbox 局部（3x 放大），base64 傳送
  - 修正結果寫入 `corrected_content`，保留原始 `content` 供 diff 比對
- [x] `src/main.py`：新增 `--correct` 旗標（需搭配 `--input` 提供 PDF 路徑）
- [x] `src/exporter.py`：`EntityReviewExporter._add_text()` 加入 diff 顯示
  - 有 `corrected_content` 且與原文不同時，輸出【原始】灰色刪除線 + 【修正】綠色粗體

### Phase 4.5 測試結果（sample1，2026-04-03）

| 項目                     | 結果                                     |
| ------------------------ | ---------------------------------------- |
| corrected_content 產出數 | 12 個 block                              |
| 修正正確                 | 9/12（運算符補全、缺字修正、亂碼還原）   |
| 修正失敗（未改）         | 1/12：Q7 選項(B) `∠` → 仍回傳 `∠`        |
| 過度修正                 | 1/12：填充題 Q1 空白推斷負號（語意變更） |
| Review Word diff 顯示    | ✅ 已實作                                |

### OCR 修正通病分析

| 問題             | 案例                | 根因                                      | 是否系統性 |
| ---------------- | ------------------- | ----------------------------------------- | ---------- |
| 孤立字元無法辨識 | `∠` 未修正為 `乙`   | 單 block 截圖範圍太小，無選項 ABCD 上下文 | **是**     |
| 過度修正語意     | 空白間距 → 推斷負號 | prompt 未限制「僅修正視覺可確認錯誤」     | **是**     |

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

| 樣本                 | Blocks | OCR 問題 | 修正數 | 題目實體 |
| -------------------- | ------ | -------- | ------ | -------- |
| sample2(HA114)       | 18     | 8        | 8      | 9        |
| sample3(KA114)       | 65     | 16       | 16     | 18       |
| sample4(M)           | 18     | 7        | 7      | 9        |
| sample5(NA114figure) | 74     | 16       | 16     | 22       |

**通病確認（跨 4 份樣本）：**

| 通病                              | 出現次數  | 是否系統性      |
| --------------------------------- | --------- | --------------- |
| `incomplete_question`（題幹截斷） | 32        | ✅ 全 4 份      |
| `missing_char`（缺字/符號）       | 28        | ✅ 全 4 份      |
| `broken_latex`（LaTeX 殘缺）      | 13        | ✅ 全 4 份      |
| Form 塌縮（選項全部遺失）         | sample2/4 | ✅ 已知版型通病 |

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

| 題目       | 修復前                 | 修復後       | 來源            | 信心度    |
| ---------- | ---------------------- | ------------ | --------------- | --------- |
| Q2, Q4, Q5 | 2–3 opts（殘缺）       | 4 opts       | vision_question | 0.95–0.97 |
| Q6, Q7, Q8 | 0 opts（選項塞入題幹） | 4 opts       | vision_question | 0.96–0.97 |
| Q9, Q10    | 0 opts（無法識別）     | 4 opts       | vision_page     | 0.93      |
| 其餘 14 題 | 一致                   | 直接保留 OCR | —               | 1.0       |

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

| 問題                                | 現象                                                                                          | 根因                                                                                    | 修正方式                                                       |
| ----------------------------------- | --------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------- | -------------------------------------------------------------- |
| 【解】被視為 section 邊界           | 計算題「【解】」標記導致 section_id 遞增，後續 block 被標記為新 section                       | `role="section"` 被 AI 分類填入（非 continuation）                                      | 加入 `_ANSWER_SPACE_PATTERN = re.compile(r'^【.*】')` 排除邏輯 |
| HA114 套用 NA114 yaml 的 y_max 過濾 | sample2(HA114) 的「二、非選擇題-填充」標題（y=31）被過濾掉，填充題 Q1–Q5 誤繼承選擇題 section | NA114.yaml `ignore_regions.y_max=45` 設計針對 NA114 頁首（y=43），HA114 合法內容在 y<45 | sample2 不加 `--layout-config` 重跑                            |
| sample4 選擇題全部缺失              | 10 道選擇題未出現在 question_entities.json                                                    | M 版選擇題塌縮為 Form block，未加 `--rescue-forms`                                      | sample4 補加 `--rescue-forms` 重跑                             |

### 殘留限制（架構性，未修正）

| 限制                                       | 說明                                                                                                                                |
| ------------------------------------------ | ----------------------------------------------------------------------------------------------------------------------------------- |
| 精熟 Q1–Q5 歸入計算題 section              | sort_blocks 按 Y 軸輸出：右欄精熟題（y=504–832）位於左欄計算題（y=501）之後，assign_section_ids 線性掃描將其標為計算題 section      |
| ResultArbiter (page, question_no) key 衝突 | 同頁多 section 同號題目（如填充 Q1 + 計算 Q1）使用同 key 進行 cross_compare，造成 entity 順序干擾；需改為 (section_id, question_no) |

### 待處理（Phase 4 剩餘）

- [ ] 人工核對 sample2 / sample4 review Word（20260417_01 重跑後）
- [ ] sample5 幾何圖補建：補跑 `--input sample5 --doclayout` 重建 Figure blocks
- [ ] ResultArbiter key 改為 (section_id, question_no)，解決多 section 同號題目干擾
- [ ] OCR 孤立字元問題（`∠`→`乙`）：`--vision-rebuild` 已部分改善（單題截圖含上下文），待系統驗證
- [ ] `--second-verify`：整題圖像重驗方案（若 `--vision-rebuild` 未完全覆蓋時備用）

---

## 第五階段：SQL 題庫入庫 + 出庫（結案，2026-04-24）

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

- [x] **出庫視窗介面 Phase 5.2（2026-04-19）**：`src/db_exporter_gui.py`
  - 零額外依賴（Python 內建 tkinter）
  - 單題瀏覽器（◀ / ▶ 導航）+ 逐題勾選匯出清單
  - 樣本 Listbox（`source_file`，多選；空選 = 全部）取代版型 / 場次篩選
  - 底列：全選 / 清除選取 / 「匯出已選（N 題）」動態文字按鈕
  - 已選清單即時顯示（`已選 N 題：選1、填2…`）
  - 包含測試資料 Checkbutton、輸出路徑瀏覽（預設時間戳記檔名）

- [x] **出庫視窗優化 Phase 5.3（2026-04-20）**：`src/db_exporter_gui.py`
  - **LaTeX → Unicode 轉換**（`latex_to_unicode()` + `_convert_expr()`）
    - `$\times$` → `×`、`$\angle A$` → `∠A`、`$x^2$` → `x²`、`$60^\circ$` → `60°`
    - `$\begin{cases}...\end{cases}$` → `⎨ row1 / row2`
    - `$$...$$` 整塊 → `〔式：...〕`；OCR 殘留錯誤命令保留原文顯示
    - 關鍵修正：符號替換在 `\overline{}` 展開前執行（避免 `\bot` 後接字母被 lookahead 阻擋）
  - **結構化排版**（tkinter Text widget tags）
    - 來源列灰色 / 題號 13pt 粗體 / 選項 24px 縮排 / 警告紅色粗體
  - `db_exporter.py` 新增 `ExportFilter.source_files` 欄位 + `export_questions()` 方法
  - 匯出的 `.txt` 保留原始 LaTeX，僅瀏覽窗格做轉換

- [x] **HITL 審核介面 Phase 5.5（2026-04-21）**：`src/review_tool.py`（新建）
  - 獨立 tkinter 視窗，依 `review_priority DESC` 排序載入 `review_status < 2` 的待審題目
  - **左側**：題目截圖 Canvas（帶捲軸）+ 「生成/重新截圖」按鈕
  - **右側**（由上至下）：原始 OCR（灰底唯讀）→ 最終題幹（可編輯）→ 選項區（choice 題專用）→ 即時預覽（淺綠底）
  - **確認審核**：同時寫回 `stem_text` + 所有 `options.option_text` + `review_status=2`
  - **跳過**：不修改 DB，循環跳往下一題
  - **截圖生成**：讀 `json_path` 取 entity bbox → `fitz` 裁切 PDF（2x, 8pt padding）→ 儲存 `data/output/crops/crop_{id}.png` → 回寫 `crop_path`
  - **降級**：`fitz` 未安裝時截圖按鈕停用，文字審核功能不受影響
  - 直接 import `db_exporter_gui.latex_to_unicode` + `_STEM_PREFIX_RE` + `_OPT_PREFIX_RE` 複用，零重複實作
  - 底部進度統計：「顯示 N 題 / 已審（DB）M 題」即時更新（每次確認後查 DB 計算）

- [x] **review_tool 功能擴充（2026-04-24）**：`src/review_tool.py`（增強，結案）
  - **試卷篩選 + 重審機制**：頂部新增 `ttk.Combobox`（試卷選擇）+ `Checkbutton`（包含已審核題目）；`_apply_filter()` 動態組 WHERE clause，允許重新審閱 `review_status=2` 題目並更新文字
  - **選項審閱（選擇題專用）**：`choice` 題動態建立 A/B/C/D 各自的可編輯 Text；「確認審核」同時寫回 `options.option_text`；非選擇題顯示灰色提示，不產生輸入欄
  - **即時 LaTeX 預覽**：右側底部新增淺綠底預覽窗格；每次按鍵觸發 `<<Modified>>` → `after_idle(_update_preview)` → 套用 `latex_to_unicode()`，格式化為「題幹 + (A/B/C/D) ...」即時顯示

- [x] **聯立方程式 LaTeX 辨識改善（2026-04-25）**：修正三個模組，全部通過功能驗證
  - **`src/db_exporter_gui.py`（顯示層）**：新增 `_strip_align()` 移除 `&` 欄位對齊符號；新增 `_expand_matrix_system()` 處理格式 B（`\left\{...\right.` + matrix/array 環境）；`_convert_expr()` Step 0.5 插入格式 B 正規式；`_expand_cases()` 改用 `_strip_align` 同時清除格式 A 的 `&`
  - **格式 A** `\begin{cases} y &= 4x+8 \\ y &= 2x+3 \end{cases}` → `⎨ y = 4x+8 / y = 2x+3` ✅
  - **格式 B** `\left\{\begin{matrix}y&=&4x+8\\y&=&2x+3\end{matrix}\right.` → `⎨ y = 4x+8 / y = 2x+3` ✅
  - **`src/content_verifier.py`（偵測層）**：`broken_latex` 說明擴充，涵蓋 `\left\{` 未配對 `\right.`、`\begin{matrix}` 未關閉、聯立方程式行數偏少等截斷形式
  - **`src/ocr_corrector.py`（修正層）**：SYSTEM_PROMPT 新增聯立方程式格式說明，引導 Vision API 輸出標準 `\begin{cases}` 格式

- [x] **Schema 補強 Phase 5.4（2026-04-20）**：`src/db_init.py` + `src/db_importer.py`
  - `questions` 資料表新增 4 個 HITL 工作流欄位：
    - `review_status INTEGER DEFAULT 0` — 0=未審, 1=AI已校對, 2=人工已確認
    - `review_priority REAL` — `1 - arbiter_confidence`，越低越需優先人工審
    - `raw_stem_text TEXT` — Marker 原始 OCR 題幹（`corrected_content` 前的版本，供比對）
    - `crop_path TEXT` — 題目區域截圖路徑（初始 `NULL`，留給 Phase 5.5 `review_tool.py` 填入）
  - 新增 `idx_questions_review ON questions (review_status, review_priority)` 索引
  - `db_importer.py` 匯入時自動計算：
    - `review_status = 1` if `arbiter_confidence >= 0.95` else `0`
    - `review_priority = round(1.0 - (arbiter_confidence or 0.0), 4)`
    - `raw_stem_text` 優先取 `entity['stem']['content']`；次取 `continuations[0]['content']`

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
            │       ├─ has_review              (需人工審閱)
            │       ├─ arbiter_chosen_source
            │       ├─ arbiter_confidence
            │       ├─ review_status           (0=未審/1=AI校對/2=人工確認)
            │       ├─ review_priority         (1-confidence，越低越優先)
            │       ├─ raw_stem_text           (原始OCR題幹，供比對)
            │       └─ crop_path              (題目截圖路徑，review_tool用)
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

### 階段重新規劃（2026-04-20，參照 suggestion_3.md AI 建議）

#### 現有發展方向評估

| 建議方向                                         | 目前狀態                                      | 符合程度                  |
| ------------------------------------------------ | --------------------------------------------- | ------------------------- |
| Marker 作為 OCR 基礎（80% 準確率）               | ✅ Phase 1–3 選定，Phase 4 驗證               | ✅ 完全符合               |
| VLM 自動校對（`--correct` / `--vision-rebuild`） | ✅ Phase 4.5–4.6 已實作                       | ✅ 完全符合               |
| arbiter_confidence + has_review 欄位             | ✅ Phase 4.6 entity 已附加，Phase 5 DB 已存入 | ✅ 完全符合               |
| HITL 審核流程狀態機（review_status 0/1/2）       | ⚠️ DB schema 已補強（Phase 5.4），但介面未建  | 🔶 Schema 已就緒，UI 待建 |
| 原始 OCR 保留（raw_stem_text）供比對             | ✅ Phase 5.4 補入                             | ✅ 完全符合               |
| 人工審核介面（圖 + 可編輯文字框）                | ❌ 尚未實作                                   | ❌ 缺口 → Phase 5.5       |
| SQL 分流邏輯（信心度門檻自動標記）               | ✅ Phase 5.4 匯入時自動計算 review_priority   | ✅ 已內建                 |

#### 實行難點

| 難點                     | 說明                                                                                               |
| ------------------------ | -------------------------------------------------------------------------------------------------- |
| `crop_path` 生成         | 題目區域截圖需 `fitz` 根據 entity bbox 裁切並儲存；review_tool 需在顯示前先執行此步驟              |
| `review_status = 2` 回寫 | 人工確認後需 `UPDATE questions SET review_status=2 WHERE id=?`；需 DB write 權限（GUI 開發時注意） |
| 題目跨頁 bbox            | `crop_path` 截圖對跨頁題目需多頁拼接或只截題幹所在頁                                               |
| 題組子題展示（Phase 6）  | 會考題本引導文 + 子題的父子關係需 `parent_group_id` 支援；Phase 5 暫不實作                         |

#### 重新規劃的子階段

| 子階段    | 任務                                                                                  | 狀態    |
| --------- | ------------------------------------------------------------------------------------- | ------- |
| Phase 5.1 | DB 初始化 + 入庫程式                                                                  | ✅ 結案 |
| Phase 5.2 | CLI 出庫 + 出庫 GUI（樣本 Listbox + 單題瀏覽）                                        | ✅ 結案 |
| Phase 5.3 | GUI LaTeX → Unicode 轉換 + 結構化排版                                                 | ✅ 結案 |
| Phase 5.4 | Schema 補強（HITL 欄位：review_status / review_priority / raw_stem_text / crop_path） | ✅ 結案 |
| Phase 5.5 | `review_tool.py` — HITL 審核介面（題目原圖 + 可編輯文字框，review_status 回寫）       | ✅ 結案 |
| Phase 6   | 會考題本擴展（題組 / 單欄版型 / CAP.yaml）                                            | ✅ 結案 |

#### Phase 5.5 設計草案（`review_tool.py`）

目標：對 `review_status = 0` 的題目，讓使用者快速比對截圖與 OCR 文字並確認 / 修改。

```
操作流程：
  1. 載入 DB → 依 review_priority ASC 排列（信心度最低的先審）
  2. 顯示題目截圖（crop_path）+ raw_stem_text（原始）+ stem_text（AI 校後）
  3. 使用者在可編輯文字框修改 stem_text
  4. 按確認 → UPDATE questions SET stem_text=?, review_status=2 WHERE id=?
  5. 若 crop_path 為 NULL → 即時裁切（fitz + entity bbox）並儲存

介面方案（優先順序）：
  方案 A：tkinter（零依賴，與 db_exporter_gui.py 一致）
  方案 B：簡單 CLI `python src/review_tool.py --id 123`（自動彈出截圖，等待輸入）
```

---

## 第六階段：會考題本擴展（結案，2026-04-25）

### 與一般考卷的關鍵差異

| 差異項   | 一般校用考卷   | 台灣國中會考題本         |
| -------- | -------------- | ------------------------ |
| 版面     | 雙欄           | 單欄（多為 A4 兩頁一組） |
| 題組     | 無（每題獨立） | 有（引導文 + 2–3 子題）  |
| 資訊密度 | 中             | 高（圖文更緊密）         |
| 標題格式 | 「一、選擇題」 | 更複雜的分題說明         |

### 完成進度（Steps 0-4，2026-04-25）

| 步驟   | 說明                                                                  | 狀態 |
| ------ | --------------------------------------------------------------------- | ---- |
| Step 0 | 試驗萃取（113P_Math.pdf），確認節標題文字與區塊格式                   | ✅   |
| Step 1 | 新增 `layout_configs/CAP.yaml`（section_gate / decoration_patterns）  | ✅   |
| Step 2 | 擴充 `entity_grouper.py`（SUBQ_REGEX + 父子關係 + section_gate 過濾） | ✅   |
| Step 3 | 擴充 `db_init.py`（parent_id / subquestion_no 欄位 + 更新 UNIQUE）    | ✅   |
| Step 4 | 擴充 `db_importer.py`（兩階段匯入，parent_id 回填）                   | ✅   |
| Step 5 | `review_tool.py` 群組審閱面板                                         | ✅   |
| Step 6 | `db_exporter_gui.py` 父子關係輸出                                     | ✅   |

**驗證結果（113P_Math.pdf）：**

- 選擇題 25 道（q1–q25）全部正確入庫，`question_type=choice` ✓
- 非選擇題父題 2 道（`type=open`，`parent_id=NULL`）✓
- 非選擇題子題 4 道（`type=open_subquestion`，`parent_id` 正確指向父題）✓
- 零筆作答說明頁之虛假題目（section_gate 過濾生效）✓

**關鍵實作細節：**

- `section_gate: "部分:"` 在 CAP.yaml 中定義；EntityGrouper 只在 section_label 含此字串的節收集題目
- `assign_section_ids()` 修正：`role="decoration"` 的 SectionHeader 不再作為節邊界（防止「請閱讀下列敘述後」等 SectionHeader 誤分節）
- NA114/HA114 不受影響（無 `section_gate` 設定，預設收集所有節的題目）

### 完成項目（Steps 5–6，2026-04-25）

- [x] **Step 5：`review_tool.py` 非選擇題群組審閱面板**
  - 非選擇題父題（`question_type=open`）：側欄改為「子題區」，動態列出所有子題可編輯 Text（`_load_subquestion_widgets()`）
  - 「確認審核」同時寫回父題 `stem_text` + 各子題 `stem_text` + 全體 `review_status=2`
  - 群組截圖：`_add_entity_bboxes()` 收集父題 + 所有子題 entity 的 bbox 取聯集，單次截圖呈現完整題組

- [x] **Step 6：`db_exporter_gui.py` + `db_exporter.py` 子題展開**
  - 非選擇題父題附帶 `subquestions` 列表（`_load_subquestions()`）
  - 瀏覽窗格中子題以 `(1) ... (2) ...` 格式縮排顯示
  - 匯出 Word 時子題依序展開渲染，`_SUBQ_PREFIX_RE` 去除重複子題號前綴

### 架構調整（已完成部分）

1. `layout_configs/CAP.yaml` — 單欄版型配置（section_gate / subsection_pattern / decoration_patterns）
2. `entity_grouper.py` — SUBQ_REGEX 子題邊界 + 父子關係追蹤 + section_gate 過濾
3. `db_init.py` — Schema 新增 `parent_id` / `subquestion_no`，UNIQUE 更新
4. `db_importer.py` — 兩階段匯入，`parent_id` Phase B 回填
5. `utils.py` — `assign_section_ids()` 修正 decoration SectionHeader 誤判
6. `layout_config.py` — 新增 `section_gate` 屬性
7. `src/main.py` — `--json` 模式傳遞 `section_gate` 至 EntityGrouper

---

## 第七階段：專案全面視窗介面化（結案，2026-05-03）

### 完成的三套 GUI

| 工具     | 檔案                     | 功能                                                             |
| -------- | ------------------------ | ---------------------------------------------------------------- |
| 入庫 GUI | `src/db_importer_gui.py` | PDF 選擇、版型自動偵測、管線旗標、背景執行、彩色 Log、持久化日誌 |
| 人工審核 | `src/review_tool.py`     | 題目截圖、LaTeX 即時預覽、子題群組面板、人工校正                 |
| 出庫 GUI | `src/db_exporter_gui.py` | 篩選題目、預覽、匯出 Word、子題展開渲染                          |

### Phase 7 完成項目

#### 入庫 GUI（`src/db_importer_gui.py`，2026-05-02）

- [x] PDF 選擇 + 版型自動偵測（掃描 `layout_configs/` 目錄）
- [x] 管線旗標 Checkbutton：`--classify` / `--verify` / `--correct` / `--math-fix` / `--group` / `--vision-rebuild`
- [x] 跳過 OCR（`--json` 模式）Checkbutton
- [x] API Key 摺疊輸入框（預設收起，展開才可見）
- [x] 背景兩階段執行（Marker OCR → Phase 4 管線，`subprocess` + thread）
- [x] 彩色 Log 窗格（error=紅、warn=橘、ok=綠、info=灰）
- [x] tqdm 進度列摺疊（`TERM=dumb`，不污染 Log）
- [x] 持久化日誌：`data/output/logs/importer_YYYYMMDD_HHMMSS.log`
- [x] 修正：MuPDF 結構樹錯誤標為橘色警告（非紅色錯誤）
- [x] 修正：GPU 冷啟動警告（首頁 Layout 辨識約 2–3 分鐘，屬正常現象）
- [x] AI 旗標啟用時彈出 API Key 未設定警告（含 `--math-fix`）

#### Phase 7a：MathFixer（`src/math_fixer.py`，2026-05-02）

- [x] 新模組：數學公式精準修復，使用數學專項 Prompt + 3x 高解析度截圖
- [x] 整合進 `src/main.py` Step 2c（`--correct` 之後、`--group` 之前）
- [x] `--math-fix` CLI 旗標（需搭配 `--input` PDF）

#### 重要 Bug 修正（2026-05-02）

- [x] **`entity_grouper.py`**：`stem_text` 改用 `corrected_content` 優先（原用 `content`，致 `--correct` / `--math-fix` 修正結果不入庫）
- [x] **`db_exporter_gui.py`**：`latex_to_unicode()` 新增 `\dfrac` 支援（原只處理 `\frac`，MathFixer/OcrCorrector 輸出的 `\dfrac{3}{8}` 預覽顯示為 `38`）

### Phase 7b：MathFixer 擴展觸發條件（2026-05-03）

解決 Q11/Q15/Q16 等「純文字數學」block 未被修正的問題（OCR 輸出 `n2`、`4 3`、`1 2`，無任何 LaTeX 標記）：

| 新條件 | 觸發模式                                 | 目標案例                               |
| ------ | ---------------------------------------- | -------------------------------------- |
| 條件 6 | 短 block（≤ 30 字元）含 `數字 空格 數字` | Q15 `(C) 4 3` → `$\dfrac{4}{3}$`       |
| 條件 7 | 含 U+2212 減號（`−`）且有字母+數字相鄰   | Q11 `n2 − n − 3` → `$n^2 - n - 3$`     |
| 條件 8 | 含選項標籤 + 數字空格數字（嵌入式分數）  | Q16 `(A) 1 2(B)...` → `$\dfrac{1}{2}$` |

**雙 Prompt 路由：**

- 純數學 block（無中文）→ `SYSTEM_PROMPT`（只輸出 LaTeX）
- 混合型 block（含中文題幹）→ `SYSTEM_PROMPT_MIXED`（保留中文，只轉換 inline 數學）

**Skip 條件強化：**

- 舊邏輯：`corrected_content` 長度 ≥ content → 無條件跳過
- 新邏輯：`corrected_content` 存在且含 `$` 或 `\` → 才跳過；無 LaTeX 標記的舊修正仍允許 math_fix 介入

### 整合啟動器

`src/launcher.py`：選用，Phase 7 末期評估，目前三套 GUI 各自獨立執行即可。

---

## 第八階段：系統整合測試與正式部署（結案，2026-05-03）

### 完成項目

#### Step 8.1：E2E 煙霧測試腳本（`tests/smoke_test.py`）

- [x] 支援 `--format na114|ha114|cap --all`（三種版型）
- [x] `--skip-ocr` 模式（重用既有 JSON，加快速度）
- [x] 自動驗收 5 項指標：blocks 數 > 0、question_entities 存在且不為空、題數達到最低門檻、question_no 不重複、stem_text 覆蓋率 ≥ 80%
- [x] 輸出至 `data/output/smoke_tests/<timestamp>/`

#### Step 8.2：GUI 異常處理補強（4 個檔案）

| 檔案                     | 修正內容                                                                                                  |
| ------------------------ | --------------------------------------------------------------------------------------------------------- |
| `src/main.py`            | 頂層 `try/except`：crash 改為 `❌ 執行失敗：{e}` + `sys.exit(1)`                                          |
| `src/db_importer_gui.py` | stdout 讀取迴圈加 `try/except OSError`；log 檔 open 失敗時 fallback 至 `io.StringIO()`（in-memory）       |
| `src/db_exporter_gui.py` | `OperationalError` 依錯誤類型給出中文提示（「結構不符，請重新入庫」）；`makedirs` 加 `try/except OSError` |
| `src/review_tool.py`     | `_load_db()` 例外後明確 `self._conn = None` 並關閉舊連線，防止後續連鎖崩潰                                |

#### Step 8.3：部署環境整理

- [x] `requirements_marker.txt`：補全所有套件版本號（驗證日期 2026-05-03）
- [x] `INSTALL.md`：Python 3.11 安裝 → venv 建立 → API Key 設定 → DB 初始化 → 煙霧測試驗收（含常見問題表）

#### Step 8.4：應用程式圖標與桌面捷徑

**圖標**（`assets/icons/`）：

| 檔案           | 對應 GUI | 圖示說明           |
| -------------- | -------- | ------------------ |
| `importer.ico` | 入庫     | 數學試卷流入資料庫 |
| `review.ico`   | 審核     | 放大鏡審閱公式     |
| `exporter.ico` | 出庫     | 印表機輸出試卷     |

- 來源：使用者提供三張 1376×768 插圖 PNG（`assets/icons/input/output/review.png`）
- `create_icons.py`：置中裁切為正方形 → 各尺寸獨立 resize → 手動組裝 ICO 二進位（6 尺寸：16/32/48/64/128/256px，全 PNG 壓縮格式）
  - PIL 的 `sizes=` 與 `append_images=` 對 ICO 均有缺陷（只寫入單幀），改以手動組裝確保 Windows 正確讀取每個尺寸
- [x] 三個 `.bat` 啟動器（`launch_importer/review/exporter.bat`，使用 `pythonw.exe` 不顯示終端機視窗）
- [x] `setup_desktop_shortcuts.ps1`：一鍵在桌面建立帶客製圖標的 `.lnk` 捷徑，`WindowStyle=7` 防止 cmd 視窗閃爍

#### Step 8.5：使用說明文件（`docs/user_guide.md`）

- [x] 三套 GUI 完整操作流程（入庫 / 審核 / 出庫）
- [x] 管線旗標對照表（功能 + 是否需要 API）
- [x] CLI 進階使用（含常用指令範例）
- [x] 版型對應表（NA114 / CAP / HA114 / KA114）

---

## 第九階段：答案鍵驗證整合 + GitHub 上架（結案，2026-05-19）

### 完成項目

#### Step 9.1：`--second-verify` 管線整合

- [x] `src/db_importer_gui.py`：新增第 8 個管線旗標 Checkbutton（`--second-verify`），納入 AI 旗標警告判斷與管線指令組裝
  - **注意：** `main.py` 的 Step 4.5 執行邏輯在 Phase 8 期間已實作（行 364–386），Phase 9 補完 GUI 接入

#### Step 9.2：`answer_verifier` 整合確認

探索後確認所有整合已在 Phase 8 末期完成，無需額外修改：

| 項目 | 狀態 |
| ---- | ---- |
| `db_init.py` schema（correct_answer / answer_verify_status / corrected_text） | ✅ 已含 |
| `review_tool.py` 答案鍵 UI（`_show_answer_key_section()`） | ✅ 已實作 |
| `review_tool.py` corrected_text diff 顯示 | ✅ 已實作 |
| `db_exporter.py` + GUI 優先讀 corrected_text | ✅ 已實作 |
| `ai_config.yaml` answer_verify 區塊 | ✅ 已含 |

#### Step 9.3：`db_manager_gui.py` 完成確認

探索後確認 UI 全部功能已完成（Treeview + 分組 + 刪除 + 統計），`launch_manager.bat` 與 `setup_desktop_shortcuts.ps1` 均已就緒。

#### Step 9.4：GitHub 上架整備

- [x] `LICENSE`：新建 GPL-3.0 授權（含第三方套件聲明：Marker / anthropic / PyMuPDF / PaddleOCR）
- [x] `README.md`：完整重寫（中英雙語），涵蓋三套 GUI、8 個管線旗標、版型支援表、安裝快速導覽
- [x] `.gitignore`：已排除 data/database/ / data/output/ / venv_*/ / *.db
- [x] `written_record/CODEBASE_GUIDE.md`：旗標計數更新為 7

#### Step 9.5：整合測試驗收

| 測試 | 結果 |
| ---- | ---- |
| `tests/test_second_verifier_unit.py`（22 tests） | ✅ 全部通過 |
| `src/answer_verifier.py --dry-run` | ✅ exit code 0，Layer 1 規則正常執行 |

---

### Step 9.1：`second_verifier` 管線整合（`--second-verify`）

**目標**：對 `has_review=True` 或仲裁信心度偏低的題目，執行整題截圖 Vision 二次驗證。

#### 待完成項目

- [ ] `src/main.py`：新增 `--second-verify` 旗標（Step 2d，插入 `--group` 之前，需搭配 `--input` PDF）
- [ ] `src/db_importer_gui.py`：管線旗標列新增 `--second-verify` Checkbutton
- [ ] 端到端測試：以 sample1 / sample2 的 `question_entities.json` 驗證觸發邏輯與修正結果

#### 模組規格（已實作）

| 觸發條件（任一）                      | 說明                 |
| ------------------------------------- | -------------------- |
| `has_review=True`                     | OCR block 品質有疑慮 |
| `arbiter.confidence < 0.60`           | Vision 仲裁信心偏低  |
| `options` 為空且 `stem_text` 含 `(A)` | 選項未提取成功       |

信心度決策：

- `≥ 0.88`：更新 `stem_text` + `options`（`corrected_content` 優先）
- `0.60–0.88`：只記錄 `second_verify` 欄位，不更新文字
- `< 0.60`：確保 `has_review=True`（送人工審核）

---

### Step 9.2：`answer_verifier` 整合收尾

**目標**：完成答案鍵語意完整度驗證的端到端流程（從 review_tool 標記答案 → CLI 驗證 → review_tool 顯示 diff → 出庫採用修正值）。

#### 待完成項目

**9.2a Schema 更新（`src/db_init.py`）**

- [ ] `questions` 表 `CREATE TABLE` 直接含三欄：`correct_answer TEXT`、`answer_verify_status INTEGER DEFAULT 0`、`answer_verify_note TEXT`
- [ ] `options` 表 `CREATE TABLE` 直接含：`corrected_text TEXT`

**9.2b `review_tool.py` 答案鍵標記 UI**

- [ ] 選擇題顯示「答案鍵標記」LabelFrame（A/B/C/D RadioButton + 驗證狀態 Label）
- [ ] 顯示 `answer_verify_status`（0=未驗證 / 1=通過 / 2=AI疑慮 / 3=結構錯誤）
- [ ] 選項有 `corrected_text` 時顯示三路選擇（原始 / AI建議 / 手動輸入）；信心度 ≥ 0.80 預設選 AI建議
- [ ] 確認審核時同步寫回 `correct_answer` + 選項 `corrected_text` 決定
- [ ] 排序調整：`answer_verify_status IN (2, 3)` 的題目優先浮上

**9.2c `db_exporter.py` + `db_exporter_gui.py` 出庫整合**

- [ ] 選項文字優先讀 `corrected_text`（若非 NULL），與 `questions.corrected_content` 設計哲學對稱
- [ ] `LaTeX → Unicode` 轉換同步套用於 `corrected_text`

**9.2d `ai_config.yaml` 新增 `answer_verify` 區塊**

```yaml
answer_verify:
  batch_size: 5
  confidence_threshold_suggest: 0.80
```

**9.2e 端到端測試**

- [ ] `--dry-run`：驗收 Layer 1 規則檢查，零 API 費用
- [ ] 完整流程：標記答案鍵 → `python src/answer_verifier.py` → review_tool 查看 diff → 出庫驗收

規格詳見 `written_record/VERIFY_ANSWERS_SPEC.md`。

---

### Step 9.3：`db_manager_gui.py` 完成

**目標**：提供資料庫層級的管理功能（考卷分組、刪除、schema 遷移），獨立於入庫/審核/出庫三套流程之外。

#### 待完成項目

- [ ] 考卷來源列表（`exam_sources`）+ 分組標籤（`group_name`）編輯
- [ ] 刪除考卷來源（cascade 刪除 questions / options / assets）
- [ ] DB 統計儀表板（題數 / 已審 / 未審 / 各版型分布）
- [ ] 桌面捷徑 + 圖標（`assets/icons/manager.ico`，檔案已存在）
- [ ] `launch_manager.bat` + `setup_desktop_shortcuts.ps1` 補入 manager 捷徑

---

### Step 9.4：GitHub 上架整備

#### 9.4a 倉庫清理

- [ ] `.gitignore` 補強：
  - `data/database/*.db`（含真實考卷資料）
  - `data/input/`（原始 PDF，版權敏感）
  - `data/output/`（OCR 輸出，體積大）
  - `.env` / API Key 相關檔案
  - `venv_marker/`、`__pycache__/`
- [ ] 確認所有 `assets/icons/input/` 原始圖片不含版權素材
- [ ] 移除或匿名化測試資料庫（`data/database/exam_test.db`）中的真實考卷內容

#### 9.4b README.md 撰寫

- [ ] 專案簡介（繁體中文為主，英文摘要）
- [ ] 功能概覽截圖（三套 GUI）
- [ ] 快速上手流程（安裝 → 入庫 → 審核 → 出庫）
- [ ] 版型支援表（NA114 / HA114 / CAP / KA114）
- [ ] 技術架構圖（Marker OCR → Phase 4 管線 → SQLite → GUI）
- [ ] 授權聲明

#### 9.4c 授權與合規

- [ ] 選定授權條款（建議 MIT License，允許學術/商業使用）
- [ ] 確認第三方套件授權相容性：Marker（GPL-3.0-only）→ 若以 GPL 授權則無衝突；若需 MIT 則需確認 Marker 使用方式

  > **注意**：Marker 授權為 GPL-3.0，若倉庫開源且包含整合 Marker 的程式碼，衍生作品須以 GPL-3.0 授權。建議在 README 中明確說明授權邊界。

- [ ] `LICENSE` 檔案
- [ ] `NOTICE` 或 `THIRD_PARTY_LICENSES.md`（列出 Marker、PaddleOCR、python-docx 等主要套件）

#### 9.4d 文件整備

- [ ] `README.md`（倉庫首頁）
- [ ] `INSTALL.md`（已有，確認與最新環境一致）
- [ ] `docs/user_guide.md`（已有，確認截圖路徑正確）
- [ ] `written_record/CODEBASE_GUIDE.md`（補充 Phase 9 新模組）
- [ ] 移除開發中間產物（`suggestion_*.md`、`VERIFY_ANSWERS_SPEC.md` 移至 `docs/` 或刪除）

#### 9.4e 發布前驗收

- [ ] `tests/smoke_test.py --all`：三種版型全部通過
- [ ] `python src/answer_verifier.py --dry-run`：Layer 1 規則通過
- [ ] 確認 `.gitignore` 已排除所有敏感資料後，`git status` 無意外暴露檔案
- [ ] GitHub Actions CI（選用）：`python -m pytest tests/test_second_verifier_unit.py`

---

### Phase 9 優先順序

| 優先 | 任務                         | 原因                                                          |
| ---- | ---------------------------- | ------------------------------------------------------------- |
| P1   | 9.2 answer_verifier 整合     | 核心功能缺口，`src/answer_verifier.py` 已實作但無法端到端使用 |
| P1   | 9.4a .gitignore + 倉庫清理   | 上架前必做，避免意外洩漏考卷資料                              |
| P2   | 9.1 second_verifier 管線接入 | 模組完成，接入成本低（只需 main.py 新增旗標）                 |
| P2   | 9.4b README.md               | 作品集展示核心                                                |
| P3   | 9.3 db_manager_gui 完成      | 功能選用，不影響主要工作流                                    |
| P3   | 9.4c 授權合規                | 確認 Marker GPL-3.0 邊界後決定授權方式                        |
