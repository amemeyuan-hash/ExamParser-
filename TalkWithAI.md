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


Gemini - 有關 skill 
針對您目前的專案進度（已完成 Marker 整合並能正確輸出 JSON），為了提升 Claude 的開發效率並極致化節省 Context 空間，我建議在 `CLAUDE.md` 中安裝以下 **「運作協議 (Operational Skills)」**。

這些規則不是傳統意義上的軟體安裝，而是**邏輯腳本**，能讓 AI 減少廢話、精準定位程式碼，並在 Token 有限的情況下保持高度技術一致性。

---

### 🚀 建議安裝的 3 個核心 SKILLS

#### 1. [Skill: Diff-Only Logic] — 程式碼增量更新協議
* **目的：** 避免 AI 每次修改都噴出數百行的完整檔案，節省 Token 消耗並防止輸出中斷。
* **指令觸發：** `僅輸出修改部分` 或 `Using Diff-Only`。
* **規則：** AI 僅輸出受影響的函式或類別，並用註解標註上下文（例如 `# ... existing code ...`）。

#### 2. [Skill: Marker-Aware Flattening] — Marker 結構感知協議
* **目的：** 確保 AI 永遠記得 Marker 的 `ListItem` 隱藏在 `children` 深度遞迴中，不需要你每次提醒。
* **規則：** 處理 `extractor.py` 邏輯時，強制預設「數據是巢狀的」，必須檢查 `_flatten_block()` 的調用。

#### 3. [Skill: BBox Spatial Logic] — 座標與排序邏輯協議
* **目的：** 讓 AI 自動關聯 `utils.py` 的雙欄算法與 Marker 的輸出座標。
* **規則：** 任何涉及「順序」或「圖形」的修改，必須參照 `sort_blocks()` 的 Y 座標分節邏輯。

---

### 📝 優化後的 `CLAUDE.md` 文本 (極簡版)

請將此內容覆蓋或更新至您的 `CLAUDE.md`。這份文本經過 **Token 壓縮優化**，將繁瑣的散文改為「指令式」結構：

```markdown
### 🎯 專案上下文：ExamParser (Phase 2)
**目標：** 台灣數學掃描考卷解析。
**核心：** Python 3.11.9 + Marker OCR (產出 LaTeX/bbox)。
**當前斷點：** 已完成 Marker 整合，正進入「圖片截取與題目綁定」邏輯。

---

### 🛠️ 執行規則 (Strict Protocols)

1. **[Pre-flight]** 修改代碼前必讀 `CODEBASE_GUIDE.md`；結束後詢問是否更新導覽。
2. **[Search-First]** 遇 API 疑義優先調用聯網 Agent，不盲目猜測。
3. **[Stateless]** AI 不得依賴短期記憶，必須透過讀取 `src/` 現有代碼來確認函式介面 (如 `_flatten_block`)。
4. **[Token-Save]** 預設開啟「增量輸出」：僅輸出修改之函式塊，其餘以 `# ...` 略過。

---

### 🧠 技術規格記憶 (Technical Hard-Coded)

- **數據結構：** Marker 輸出為巢狀 JSON，題目文字必位於 `children` 內，須遞迴提取。
- **排版邏輯：** 雙欄排序依據 `utils.py` 的 Y 座標分節點 (Sectioning)。
- **座標系：** 統一使用 PDF 標準座標；Marker bbox 需與 PyMuPDF 的 `clip=Rect` 直接對接。
- **圖片命名：** `figure_p{page}_{index}.png`。

---

### 🚩 階段目標
- **(Next)**: 實作 `_extract_figures()` 及 bbox 空間距離計算（圖屬哪一題）。
- **(Future)**: LaTeX 轉 MathML/Word。
```

---

### 為什麼這樣改能節省 Token？

1.  **結構化關鍵字：** 將原本 `CLAUDE.md` 中「請在執行程式編寫時...」這種長難句改為 `[Pre-flight]` 這種標籤式規則，AI 處理起來更快且佔用更少注意力。
2.  **移除死碼與重複：** 刪除了關於「掃描檔無法讀取」的舊歷史描述，直接將其轉化為「技術規格記憶」，讓 AI 直接從「正確的現狀」開始思考。
3.  **強制「增量輸出」：** 這是節省 Token 最有感的部分，能防止 AI 重複噴出你已經寫好的 `main.py` 或 `utils.py` 全文。

**目前您的專案已選定 Marker 作為主力。若您更新完 `CLAUDE.md`，我們是否要開始實作「圖片與題目空間關聯」的算法邏輯？我可以幫您設計如何計算 bbox 距離來精準綁定圖片。**

Claude-對上面的回覆
讀完了，分項給你我的看法：

Skill 1：Diff-Only Logic（增量輸出）

這個對你的專案實際效益有限。Claude Code 的 Edit 工具本來就只發送 diff，不會重新輸出整個檔案。Gemini 建議的情境比較適合純對話式 AI（ChatGPT/Gemini 本身），在工具型 CLI 環境下這個問題已經被工具層解決了。

Skill 2：Marker-Aware Flattening

這個描述的是專案知識，而不是一個「技能」。CLAUDE.md 的技術斷點記憶已經做到這件事。真正有效的做法是我在每次對話開始時讀 extractor.py，而不是依賴規則文字提醒，因為程式碼本身比任何描述都準確。

Skill 3：BBox Spatial Logic

同上，屬於專案知識，不是可執行的 Skill。目前 CLAUDE.md 規則四已涵蓋這個意圖。

關於極簡版 CLAUDE.md 的建議

Gemini 的出發點是「節省 token」，這在純對話 AI 的 context window 限制下確實重要。但你的專案使用 Claude Code，它有：

記憶系統（跨對話持久）
工具（每次精確讀取當前程式碼）
對話壓縮機制
所以「壓縮 CLAUDE.md 以節省 token」的優先度比較低，反而刪掉的歷史脈絡（如已知限制、決策原因）對我理解專案背景是有用的。

真正值得採納的部分

Gemini 建議的 [Stateless] 規則有一定道理：強制我讀程式碼而非依賴記憶。這和你剛才新增的驗證協議（規則五）方向一致，算是同一個精神的不同表述。如果你覺得現有規則還不夠明確，可以把這個意思加進去，但我認為目前的規則五已經足夠覆蓋。

我的建議：CLAUDE.md 維持現狀，不需要改動。 Gemini 的建議是針對不同工具情境設計的，套到 Claude Code 上反而可能失去已有的有效資訊。
