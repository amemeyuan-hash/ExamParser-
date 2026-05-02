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

&#x20;  - \*\*目前斷點：\*\* Phase 7 GUI 完成（2026-05-02）。`src/db_importer_gui.py` 已實作：PDF 選擇 / 版型自動偵測 / 管線旗標（含 --math-fix）/ 跳過 OCR / 入庫設定 / API Key 摺疊輸入框 / 彩色 Log / 持久化日誌檔 / 背景兩階段執行。`suggestion_6.md` P1/P2/P3 全部結案。**同批修正：** `entity_grouper.py` stem_text 改用 `corrected_content` 優先（原用 `content`，致 --correct/--math-fix 修正不入庫）；`src/math_fixer.py`（Phase 7a）整合進 `main.py` 管線（Step 2c）。**現有 GUI**：`db_importer_gui.py`（入庫）、`review_tool.py`（審核）、`db_exporter_gui.py`（出庫）。

&#x20;  - \*\*Phase 4 + 7a 全部模組：\*\* `src/role_classifier.py` / `src/entity_grouper.py` / `src/content_verifier.py` / `src/ocr_corrector.py` / `src/math_fixer.py` / `src/form_rescuer.py` / `src/page_vision_rebuilder.py` / `src/result_arbiter.py` / `ai_config.yaml`

&#x20;  - \*\*`--vision-rebuild` 管線：\*\* PageVisionRebuilder（整頁偵測 + Vision）→ ResultArbiter（cross_compare → 單題截圖 → 批次評鑑）→ 覆寫 question_entities.json。entity 新增 `arbiter` 欄位（`was_divergent / chosen_source / confidence / reasoning`），向下相容 EntityReviewExporter。

&#x20;  - \*\*entity 關鍵欄位：\*\* `stem_text`（**corrected_content 優先**，無則用 content；Phase 5 SQL 用）；`section_id` / `section_label`（Phase 4.7 新增，Phase 5 composite key 用）；`continuations[]`（OCR 碎片溯源）；`corrected_content`（Vision/MathFixer 修正後文字，原始 `content` 保留）；`arbiter`（Phase 4.6 仲裁結果）

&#x20;  - \*\*排版邏輯：\*\* 複用 `src/utils.py` 的 `sort\_blocks()` + `assign\_section\_ids()`；版型由 `layout\_configs/NA114.yaml` 控制（**僅限 NA114 版型，HA114/M 不可套用**）。



\---



5\. \*\*驗證協議：\*\* 撰寫功能驗證腳本前，必須先讀取被驗證的原始程式碼，確保驗證邏輯完整複製目標函式的判斷條件（包含邊界緩衝值、例外處理等），不得使用簡化近似值。



\---



\### 階段目標提醒

\- \*\*Phase 1–3：\*\* 結案。OCR 管線、Word 輸出、版型配置均完成。

\- \*\*Phase 4 (結案):\*\* Role 分類、實體聚合、OCR 驗證、Vision 自動修正（`--correct`）、Form 塌縮補救（`--rescue-forms`）、多源交叉驗證（`--vision-rebuild`）、Section 標記（`assign_section_ids()`）均已實作。sample1（22 題）、sample2 HA114（10 題，8 道仲裁修復，信心度 0.93–0.97）驗證通過。殘留問題（ResultArbiter key、精熟題 section 誤歸）留至 Phase 5 視需求處理。

\- \*\*Phase 5 (結案):\*\* SQL 題庫入庫完成（5.1–5.5 全部結案）。`src/review_tool.py` 完整具備：依 `review_priority DESC` 排序、試卷篩選 + 包含已審核 Combobox + Checkbutton、左側截圖 Canvas、右側 raw_stem_text（唯讀）+ stem_text（可編輯）+ 選項審閱（choice 題專用 A/B/C/D 欄）+ 即時 LaTeX 預覽窗格（淺綠底，每次按鍵更新），確認後同時寫回 `stem_text` + `options.option_text` + `review_status=2`。

\- \*\*HITL Schema 欄位（Phase 5.4 新增）：\*\* `questions` 資料表含 `review_status`（0/1/2 狀態機）、`review_priority`（1-confidence）、`raw_stem_text`（原始 OCR）、`crop_path`（截圖路徑）。`db_importer.py` 匯入時自動填入前三欄；`crop_path` 由 `review_tool.py` 填入。

\- \*\*Phase 6（結案，Steps 0-6 全部完成，2026-04-25）：\*\* 會考題本格式擴展。`layout_configs/CAP.yaml`（section_gate / decoration_patterns）；`entity_grouper.py`（SUBQ_REGEX + 父子關係 + section_gate 過濾）；`db_init.py`（parent_id / subquestion_no）；`db_importer.py`（兩階段匯入）；`utils.py`（assign_section_ids 修正）；`review_tool.py`（子題群組面板、整組確認 review_status=2、群組截圖合併 bbox）；`db_exporter.py` + `db_exporter_gui.py`（非選擇題題型加入、子題展開渲染、_SUBQ_PREFIX_RE 去重）。

\- \*\*Phase 7（進行中）：\*\* 專案全面視窗介面化。**現有 GUI（三套均完成）**：`src/db_importer_gui.py`（入庫，含 API Key / tqdm 摺疊 / 持久化 Log / --math-fix 勾選）、`src/review_tool.py`（人工審核）、`src/db_exporter_gui.py`（出庫）。**待規劃**：`src/launcher.py`（整合啟動器，選用）。

