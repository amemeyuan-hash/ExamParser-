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

&#x20;  - \*\*目前斷點：\*\* Phase 4.5 進行中（2026-04-03）。Role 分類、OCR 驗證、實體聚合、審核 Word、OCR 自動修正（Vision）均已實作並通過 sample1 驗證。**下一步：引入更多樣本驗證通病 → 二次驗證（`--second-verify`）或 Form 塌縮補救。**

&#x20;  - \*\*Phase 4 新增模組：\*\* `src/role_classifier.py`（AI，注入 current_section）/ `src/entity_grouper.py`（規則引擎，STEM_REGEX 雙重驗證）/ `src/content_verifier.py`（AI OCR 審查）/ `src/ocr_corrector.py`（Vision 自動修正）/ `ai_config.yaml`（API 設定）

&#x20;  - \*\*OCR 修正通病：\*\* (1) 孤立字元無上下文（`∠` 未修正為 `乙`）→ 待整題圖像二次驗證解決；(2) 過度修正語意 → 同上。Review Word 已顯示 diff 供人工判斷。

&#x20;  - \*\*entity 關鍵欄位：\*\* `stem_text`（合併 continuation 後的完整題幹，Phase 5 SQL 用）；`continuations[]`（OCR 碎片溯源）；`corrected_content`（Vision 修正後文字，原始 `content` 保留）

&#x20;  - \*\*排版邏輯：\*\* 複用 `src/utils.py` 的 `sort\_blocks()`；版型由 `layout\_configs/NA114.yaml` 控制。



\---



5\. \*\*驗證協議：\*\* 撰寫功能驗證腳本前，必須先讀取被驗證的原始程式碼，確保驗證邏輯完整複製目標函式的判斷條件（包含邊界緩衝值、例外處理等），不得使用簡化近似值。



\---



\### 階段目標提醒

\- \*\*Phase 1–3：\*\* 結案。OCR 管線、Word 輸出、版型配置均完成。

\- \*\*Phase 4 (Current):\*\* Role 分類、實體聚合、OCR 驗證、Vision 自動修正（`--correct`）、Review Word diff 顯示均已實作，sample1 驗證通過（22 題，12 block 修正）。剩餘：引入更多樣本 → 二次驗證（`--second-verify`）+ Form 塌縮補救。

\- \*\*Phase 5 (Next):\*\* SQL 題庫入庫（`question_entities.json` → SQLite）。

