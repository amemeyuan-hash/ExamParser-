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

3/27 Gemini -
製作了可視化程式，來檢閱目前PDF抓取工具的效果:
視覺化腳本：src/visualizer.py
你可以直接在 src 資料夾下建立這個檔案。它會引用你現有的 utils.py 邏輯。2. 程式碼邏輯說明
這段腳本運用了 PyMuPDF 的幾個進階繪圖功能：

page.draw_rect()：傳入一個 Rect 物件，它會在 PDF 頁面上直接畫出長方形。我們用它來核對 get_text("blocks") 抓到的範圍是否精準。

page.insert_text()：這非常關鍵！因為你的 sort_blocks 重新排列了順序。透過在框框旁寫上 #1, #2, #3...，你可以一眼看出程式是否真的先讀了左欄、再讀了右欄。

color=(R, G, B)：注意這裡的數值範圍是 0 到 1 (例如 (1, 0, 0) 是純紅)，而不是常見的 0-255。

3. 如何使用與導入
   放置檔案：將 visualizer.py 放在與 utils.py 同一個目錄。

執行：在終端機執行 python src/visualizer.py。

檢視：打開 data/output/debug_visualization.pdf。

這對你的作品集有什麼加分？
你可以將「原始 PDF」與「標註後的 PDF」並列放在你的專案說明中。這能向面試官證明：你不是盲目地使用套件，而是深刻理解版面分析 (Layout Analysis) 的邏輯，並有能力開發工具來驗證自己的演算法。

程式碼 :

# src/visualizer.py

import fitz
import os
from utils import sort_blocks

def visualize_layout(input_pdf, output_pdf): # 1. 打開 PDF
doc = fitz.open(input_pdf)

    for page_index in range(len(doc)):
        page = doc[page_index]
        mid_line = page.rect.width / 2

        # 繪製中線 (藍色)
        p1 = fitz.Point(mid_line, 0)
        p2 = fitz.Point(mid_line, page.rect.height)
        page.draw_line(p1, p2, color=(0, 0, 1), width=2)

        # 獲取並排序區塊
        raw_blocks = page.get_text("blocks")
        sorted_blocks = sort_blocks(raw_blocks, mid_line)

        # 2. 遍歷排序後的區塊並繪圖
        for i, b in enumerate(sorted_blocks):
            # 只有文字區塊才標記 (block_type == 0)
            if b[6] == 0:
                rect = fitz.Rect(b[:4]) # 取得座標 (x0, y0, x1, y1)

                # 繪製紅框
                page.draw_rect(rect, color=(1, 0, 0), width=1.5)

                # 在框框左上角標註序號 (綠色文字)
                # 使用 insert_text 來顯示這是第幾個被抓到的區塊
                page.insert_text(
                    (rect.x0, rect.y0 - 2),
                    f"#{i+1}",
                    fontsize=10,
                    color=(0, 0.6, 0)
                )

    # 3. 儲存結果
    doc.save(output_pdf)
    doc.close()
    print(f"✨ 視覺化完成！請查看: {output_pdf}")

if **name** == "**main**": # 確保路徑正確
IN_PATH = "data/input/sample.pdf"
OUT_PATH = "data/output/debug_visualization.pdf"

    if os.path.exists(IN_PATH):
        visualize_layout(IN_PATH, OUT_PATH)
    else:
        print(f"錯誤：找不到輸入檔案 {IN_PATH}")
