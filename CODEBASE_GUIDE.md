# 程式碼導覽：台灣考卷 PDF 解析工具

> 本文件說明目前第一階段的程式碼架構、每個檔案的功能，以及使用到的 Python 模組。

---

## 一、整體執行流程

```
使用者在終端機輸入指令
        │
        ▼
  main.py  ←── 接收 --input 參數（PDF 路徑）
        │
        ▼
  ExamExtractor（extractor.py）
        │
        ├─ 用 PyMuPDF 開啟 PDF
        │
        ├─ 對每一頁執行：
        │     ├─ 取得所有文字區塊（含座標）
        │     └─ 呼叫 sort_blocks()（utils.py）排序
        │
        └─ 回傳結構化資料
        │
        ▼
  main.py 將結果存成 data/output/extracted_data.json
```

---

## 二、檔案說明

### `src/main.py` — 程式進入點

**功能：** 負責接收使用者輸入、呼叫提取器、儲存結果。

```python
parser.add_argument("--input", ...)   # 讓使用者用 --input 指定 PDF 路徑
extractor = ExamExtractor(args.input) # 建立提取器物件
data = extractor.extract_raw_data()   # 執行提取
json.dump(data, f, ...)               # 將結果寫成 JSON 檔
```

**使用方式：**
```bash
python src/main.py --input data/input/sample.pdf
```

---

### `src/extractor.py` — 核心提取邏輯

**功能：** 開啟 PDF，逐頁掃描，取得每個文字區塊的「內容 + 座標」。

```python
self.doc = fitz.open(pdf_path)        # 用 PyMuPDF 開啟 PDF
mid_line = page.rect.width / 2        # 計算頁面水平中線（用來判斷左欄/右欄）
raw_blocks = page.get_text("blocks")  # 取得該頁所有文字區塊
sorted_blocks = sort_blocks(...)      # 重新排序（確保閱讀順序正確）
```

**輸出格式（每一頁）：**
```json
{
  "page": 1,
  "blocks": [
    {
      "text": "第一題 下列何者...",
      "bbox": [x0, y0, x1, y1]   // 區塊的左上角和右下角座標
    }
  ]
}
```

> `bbox` 是 bounding box 的縮寫，代表區塊在頁面上的位置（單位：像素點）。
> 這組座標未來會用來「將文字與旁邊的圖片對應起來」。

---

### `src/utils.py` — 雙欄排序工具

**功能：** 解決台灣考卷雙欄排版問題。直接讀取 PDF 文字流，左欄第一行會和右欄第一行交錯，閱讀順序會錯亂。此函式將區塊重新分類排序。

**排序邏輯：**

```
頁面所有區塊
     │
     ├─ 跨越中線？→ full_width（大標題、頁首）
     ├─ 在中線左側？→ left_col（左欄題目）
     └─ 在中線右側？→ right_col（右欄題目）

最終順序 = full_width（按Y軸）+ left_col（按Y軸）+ right_col（按Y軸）
```

**視覺化範例：**
```
┌────────────────────────────────┐
│        [大標題 - 全欄]          │  ← full_width，優先排最前
├───────────────┬────────────────┤
│ 第1題 ...     │ 第11題 ...     │
│ 第2題 ...     │ 第12題 ...     │  ← 左欄全部讀完，才讀右欄
│ 第3題 ...     │ 第13題 ...     │
└───────────────┴────────────────┘
```

---

## 三、使用的 Python 模組

### `PyMuPDF`（import 名稱為 `fitz`）

| 功能 | 用法 |
|------|------|
| 開啟 PDF | `fitz.open("檔案.pdf")` |
| 取得頁面 | `doc[0]`（第 1 頁） |
| 取得頁面尺寸 | `page.rect.width / height` |
| 取得文字區塊 | `page.get_text("blocks")` |
| 取得圖片（第二階段） | `page.get_images()` |
| 高解析度截圖（第二階段） | `page.get_pixmap(matrix=fitz.Matrix(3,3))` |

**`get_text("blocks")` 回傳的每筆資料格式：**
```
(x0, y0, x1, y1, "文字內容", block_no, block_type)
  └─座標─┘          └─內容─┘              └─類型─┘
                                    0 = 文字區塊
                                    1 = 圖片區塊
```

---

## 四、目前的限制（第一階段尚未處理）

| 問題 | 原因 | 預計在哪個階段解決 |
|------|------|--------------------|
| 數學公式變成亂碼 | PyMuPDF 無法重組符號為 LaTeX | 第二階段（Pix2Text） |
| 圖片尚未提取 | 目前只處理 `block_type == 0`（文字） | 第二階段 |
| 文字與圖片未關聯 | bbox 已儲存，但關聯邏輯未寫 | 第二階段 |
| 無法輸出 Word | 只輸出 JSON | 第三階段 |

---

## 五、已知的程式碼問題（需修正才能執行）

**問題：** `extractor.py` 第 3 行使用相對引入：
```python
from .utils import sort_blocks   # ← 這個 . 代表「同套件內」
```

直接用 `python src/main.py` 執行會報錯，因為 `src/` 目前沒有 `__init__.py`，Python 不認為它是一個套件。

**修正方法（兩擇一）：**
1. 在 `src/` 資料夾新增空白的 `__init__.py` 檔，並從專案根目錄執行 `python -m src.main`
2. 將 `extractor.py` 的引入改為 `from utils import sort_blocks`（絕對引入）
