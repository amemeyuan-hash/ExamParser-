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

&#x20;  - \*\*核心管線：\*\* `src/extractor.py` 已完成重寫為 \*\*Marker PdfConverter\*\* 管線，遞迴解析、排序、圖片截取與關聯均已實作完成。

&#x20;  - \*\*目前斷點：\*\* Phase 2 結案。DocLayout-YOLO 補建（`--doclayout`）解決小型幾何圖漏判問題（sample5: 0→17 Figure）。剩餘限制：有外框版型 Form 塌縮（sample2/4）待 Phase 3 前評估。**下一步：Phase 3 LaTeX 轉 Word。**

&#x20;  - \*\*排版邏輯：\*\* 必須複用 `src/utils.py` 中的 `sort\_blocks()` 邏輯處理台灣考卷的雙欄/跨欄位排版。



\---



5\. \*\*驗證協議：\*\* 撰寫功能驗證腳本前，必須先讀取被驗證的原始程式碼，確保驗證邏輯完整複製目標函式的判斷條件（包含邊界緩衝值、例外處理等），不得使用簡化近似值。



\---



\### 階段目標提醒

\- \*\*Phase 2 (Current):\*\* 穩定 Marker 提取流程，輸出結構化 JSON (含 LaTeX, bbox)。

\- \*\*Phase 3 (Next):\*\* 實作 LaTeX 轉 Word 公式的技術路徑 (MathML/Pandoc)。

