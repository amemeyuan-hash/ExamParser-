\### 專案上下文：台灣考卷 PDF 解析工具 (ExamParser)

\*\*目標：\*\* 解析台灣掃描版數學考卷，提取繁中文字、LaTeX 公式及幾何圖形，最終輸出 Word。

\*\*當前進度：\*\* 第二階段 (ocr-experiment)。已選定 \*\*Marker\*\* 為主力 OCR 工具（支援 LaTeX/繁中/bbox）。

\*\*環境規格：\*\* Python 3.11.9 (Marker/PaddleOCR 需求)，主邏輯位於 `src/`。



\---



\### 核心執行規則 (Strict Rules)



1\. \*\*開發規範：\*\* 編寫或修改代碼前必先查閱 `written\_record/CODEBASE\_GUIDE.md`。完成修改後須詢問使用者是否更新該導覽文件以維持同步。

2\. \*\*資訊查找：\*\* 涉及未知的套件 API 或環境相容性問題，優先調用聯網 Agent 查詢最新資訊。

3\. \*\*測試協議：\*\* 套件測試須遵循：環境可行性研究 -> 樣本功能審核 -> 完整過程記錄（主動記錄 AI 開發中的核實細節與學習筆記）。

4\. \*\*技術斷點記憶：\*\*

&#x20;  - \*\*目前斷點：\*\* Phase 6 Steps 0-4 結案（2026-04-25）。113P_Math.pdf 完整驗證：25 選擇題 + 2 非選父題 + 4 子題全部正確入庫，section_gate 過濾說明頁虛假題目。**下一步：Phase 6 Step 5（review_tool.py 群組審閱）+ Step 6（db_exporter_gui.py 父子輸出），或先測試 114P_Math.pdf，再進入 Phase 7（入庫 GUI）。**

&#x20;  - \*\*Phase 4 全部模組：\*\* `src/role_classifier.py` / `src/entity_grouper.py` / `src/content_verifier.py` / `src/ocr_corrector.py` / `src/form_rescuer.py` / `src/page_vision_rebuilder.py` / `src/result_arbiter.py` / `ai_config.yaml`

&#x20;  - \*\*`--vision-rebuild` 管線：\*\* PageVisionRebuilder（整頁偵測 + Vision）→ ResultArbiter（cross_compare → 單題截圖 → 批次評鑑）→ 覆寫 question_entities.json。entity 新增 `arbiter` 欄位（`was_divergent / chosen_source / confidence / reasoning`），向下相容 EntityReviewExporter。

&#x20;  - \*\*entity 關鍵欄位：\*\* `stem_text`（合併 continuation 後的完整題幹，Phase 5 SQL 用）；`section_id` / `section_label`（Phase 4.7 新增，Phase 5 composite key 用）；`continuations[]`（OCR 碎片溯源）；`corrected_content`（Vision 修正後文字，原始 `content` 保留）；`arbiter`（Phase 4.6 仲裁結果）

&#x20;  - \*\*排版邏輯：\*\* 複用 `src/utils.py` 的 `sort\_blocks()` + `assign\_section\_ids()`；版型由 `layout\_configs/NA114.yaml` 控制（**僅限 NA114 版型，HA114/M 不可套用**）。



\---



5\. \*\*驗證協議：\*\* 撰寫功能驗證腳本前，必須先讀取被驗證的原始程式碼，確保驗證邏輯完整複製目標函式的判斷條件（包含邊界緩衝值、例外處理等），不得使用簡化近似值。



\---



\### 階段目標提醒

\- \*\*Phase 1–3：\*\* 結案。OCR 管線、Word 輸出、版型配置均完成。

\- \*\*Phase 4 (結案):\*\* Role 分類、實體聚合、OCR 驗證、Vision 自動修正（`--correct`）、Form 塌縮補救（`--rescue-forms`）、多源交叉驗證（`--vision-rebuild`）、Section 標記（`assign_section_ids()`）均已實作。sample1（22 題）、sample2 HA114（10 題，8 道仲裁修復，信心度 0.93–0.97）驗證通過。殘留問題（ResultArbiter key、精熟題 section 誤歸）留至 Phase 5 視需求處理。

\- \*\*Phase 5 (結案):\*\* SQL 題庫入庫完成（5.1–5.5 全部結案）。`src/review_tool.py` 完整具備：依 `review_priority DESC` 排序、試卷篩選 + 包含已審核 Combobox + Checkbutton、左側截圖 Canvas、右側 raw_stem_text（唯讀）+ stem_text（可編輯）+ 選項審閱（choice 題專用 A/B/C/D 欄）+ 即時 LaTeX 預覽窗格（淺綠底，每次按鍵更新），確認後同時寫回 `stem_text` + `options.option_text` + `review_status=2`。

\- \*\*HITL Schema 欄位（Phase 5.4 新增）：\*\* `questions` 資料表含 `review_status`（0/1/2 狀態機）、`review_priority`（1-confidence）、`raw_stem_text`（原始 OCR）、`crop_path`（截圖路徑）。`db_importer.py` 匯入時自動填入前三欄；`crop_path` 由 `review_tool.py` 填入。

\- \*\*Phase 6（進行中，Steps 0-4 結案）：\*\* 會考題本格式擴展。已完成：`layout_configs/CAP.yaml`（section_gate / decoration_patterns）；`entity_grouper.py`（SUBQ_REGEX + 父子關係 + section_gate 過濾）；`db_init.py`（parent_id / subquestion_no 欄位）；`db_importer.py`（兩階段匯入）；`utils.py`（assign_section_ids decoration SectionHeader 修正）。剩餘：review_tool.py 群組審閱（Step 5）、db_exporter_gui.py 父子輸出（Step 6）。

\- \*\*Phase 7（待規劃）：\*\* 專案全面視窗介面化。**現有 GUI**：`src/db_exporter_gui.py`（出庫）、`src/review_tool.py`（人工審核）。**計畫新增**：`src/db_importer_gui.py`（入庫 GUI，tkinter，含 PDF 選擇 / 版型選擇 / 管線旗標 / 進度 Log / 背景執行）；`src/launcher.py`（整合啟動器，選用）。

