#### 🏗️ 核心架構：

###### 混合式解析流程 (Hybrid Pipeline)為了同時兼顧「雙欄排版」、「LaTeX 公式」與「高解析度圖形」，建議採用的邏輯如下：

1. 佈局偵測與座標切分 (Layout Analysis)
   處理雙欄排版不能直接讀取文字流，否則左欄第一行會跟右欄第一行連在一起。
   邏輯：使用 pdfplumber 獲取每一頁的 words 座標。計算頁面中線（通常是 $x$ 座標的中點），將文字區塊標記為 left_col 或 right_col。
   單/雙欄自動判定：掃描頁面中間區域是否有明顯的垂直空白帶（Gutter）。如果有，則執行雙欄邏輯；如果文字橫跨中線，則判定為單欄。
2. 數學公式與文字擷取 (Mathematical OCR)
   傳統的 PyPDF2 或 pdfplumber 無法將符號組合成 $\\frac{a}{b}$ 這種格式。推薦工具：Pix2Text 或 Marker。這類工具基於 AI 模型，能自動辨識圖片中的數學公式並轉換為 LaTeX 語法。
   實作方法：先將 PDF 轉為高解析度圖片，再讓 AI 偵測哪些區塊是「純文字」，哪些是「公式塊」。
   優點：輸出的 LaTeX 可以直接放入 Word (利用 Word 內建的 $Alt + =$ 插入公式功能) 或 Markdown 編輯器。
3. 高清晰幾何圖形擷取 (Vector \& Image Extraction)
   邏輯：利用 PyMuPDF (fitz) 偵測頁面中的 Image 物件或 Drawing (向量路徑)。
   保證清晰度：
   直接提取：如果是嵌入的位圖，直接提取原始解析度。
   區域截圖：如果是向量繪圖（常見於數學幾何題），則根據題目座標進行「高倍率渲染截圖」。例如設定 matrix = fitz.Matrix(3, 3) (即 300 DPI) 進行截圖，確保縮放不失真。

分階段實作進度表 (2026 更新版)階段重點任務推薦工具

第一階段：CLI 原型實作雙欄偵測、文字與圖片基礎提取。PyMuPDF4LLM, pdfplumber

第二階段：公式與關聯整合 Pix2Text 進行公式轉 LaTeX；實作座標關聯演算法。Pix2Text, Marker

第三階段：Word 導出建立 Word 模板，處理 LaTeX 轉 OfficeMath，實作自動排版。python-docx, mammoth

第四階段：AI 審查串接 API 進行題目邏輯檢查與錯誤標記。Gemini API, Sympy

階段,重點任務,推薦工具

第一階段：CLI 原型,實作雙欄偵測、文字與圖片基礎提取。,"PyMuPDF4LLM, pdfplumber"

第二階段：公式與關聯,整合 Pix2Text 進行公式轉 LaTeX；實作座標關聯演算法。,"Pix2Text, Marker"

第三階段：Word 導出,建立 Word 模板，處理 LaTeX 轉 OfficeMath，實作自動排版。,"python-docx, mammoth"

第四階段：AI 審查,串接 API 進行題目邏輯檢查與錯誤標記。,"Gemini API, Sympy"
