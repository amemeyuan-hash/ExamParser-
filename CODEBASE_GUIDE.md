# 程式碼導覽：台灣考卷 PDF 解析工具

> 本文件說明目前各階段的程式碼架構、每個檔案的功能，以及使用到的 Python 模組。
> 目前所在分支：`ocr-experiment`（第二階段，整合 Marker 至正式管線）

---

## 一、整體執行流程

> ⚠️ **第二階段進行中：** 下方流程為目標架構，`src/extractor.py` 正在重寫中。

```
使用者在終端機輸入指令
        │
        ▼
  main.py  ←── 接收 --input 參數（PDF 路徑）
        │
        ▼
  ExamExtractor（extractor.py）← 第二階段重寫為 Marker 管線
        │
        ├─ Marker PdfConverter 開啟 PDF
        │
        ├─ 對每一頁執行 layout analysis：
        │     ├─ 取得 block（含 block_type / bbox / html）
        │     └─ 遞迴解析 block.children 取得完整文字
        │
        └─ 回傳結構化資料（文字 + LaTeX + bbox）
        │
        ▼
  main.py 將結果存成 data/output/extracted_data.json
```

---

## 二、檔案說明

### 專案分支說明

| 分支 | 用途 |
|------|------|
| `master` | 穩定版本，存放已驗證的第一階段 CLI 原型（PyMuPDF 文字層） |
| `ocr-experiment` | 第二階段開發分支：OCR 工具試驗完成，正在將 Marker 整合至 `src/` |

---

### `experiments/ocr_*.py` — OCR 工具實驗腳本（`ocr-experiment` 分支）

四個腳本各自對應一種 OCR 工具，共用統一的輸出格式，結果存至 `data/output/ocr_{工具名}/result.json`。

| 腳本 | 工具 | Python | 虛擬環境 | 狀態 |
|------|------|--------|---------|------|
| `ocr_pymupdf4llm.py` | pymupdf4llm 1.27.2.2 | 3.14 | `venv_pymupdf4llm` | ✅ 實驗完成 |
| `ocr_paddleocr.py` | PaddleOCR 3.4.0 | **3.11.9** | `venv_paddleocr` | ✅ 實驗完成，結果良好 |
| `ocr_marker.py` | Marker 1.10.2 | **3.11.9** | `venv_marker` | ✅ 實驗完成，LaTeX 公式辨識優異 |
| `ocr_pix2text.py` | Pix2Text 1.1.6 | **3.11.9** | `venv_pix2text` | ✅ 實驗完成，公式品質低於 Marker |

> **注意：** `venv_paddleocr`、`venv_marker`、`venv_pix2text` 均須使用 `C:\Python311\python.exe` 建立，paddlepaddle、surya-ocr、CnOCR 均不支援 Python 3.14。

各腳本透過 `sys.path` 引用 `src/utils.py`，`sort_blocks()` 可直接複用。
實驗進度與結果記錄見 [PROJECT_PROGRESS.md](PROJECT_PROGRESS.md)。

**`ocr_paddleocr.py` 資料流：**
```
PDF 頁面
  → fitz.Matrix(3,3) 高解析度渲染
  → 暫存 PNG（_tmp_pageN.png，執行後自動刪除）
  → PaddleOCR(lang='chinese_cht').ocr()
  → 四邊形座標 ÷ 3 還原至 PDF 座標系
  → sort_blocks() 雙欄排序
  → result.json（含 text / bbox / confidence）
```

---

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

**第二階段重寫完成（2026-03-30）**，以 Marker PdfConverter 管線取代舊有 `get_text("blocks")` 邏輯。

**核心方法：**
- `_get_model_dict()`：延遲載入 Marker 模型，避免 import 時佔用記憶體
- `_flatten_block(block)`：遞迴展開 `ListGroup → ListItem`，過濾 PageHeader/PageFooter
- `_html_to_text(html)`：inline `<math>` 轉為 `$...$`，block `<math>` 轉為 `$$...$$`
- `_extract_figures()`：以 Marker `Figure` bbox 呼叫 `page.get_pixmap(clip=)` 截圖（排序後執行，確保序號對應閱讀順序）
- `_associate_figures()`：為每個 Figure 找最近題目；前一個為結構性 block 則改取後一個

**輸出格式（每一頁）：**

```json
{
  "page": 1,
  "blocks": [
    {
      "block_type": "ListItem",
      "bbox": [x0, y0, x1, y1],
      "content": "( )1. 下列何者...",
      "image_path": null
    },
    {
      "block_type": "Figure",
      "bbox": [x0, y0, x1, y1],
      "content": null,
      "image_path": "data/output/figures/figure_p1_0.png",
      "related_block_index": 1,
      "related_content": "( )1.下圖是一個數學遊戲..."
    }
  ]
}
```

**欄位說明：**

| 欄位 | 所有 block | 僅 Figure | 說明 |
|------|:---------:|:---------:|------|
| `block_type` | ✅ | ✅ | Marker 語意分類 |
| `bbox` | ✅ | ✅ | `[x0, y0, x1, y1]`，PDF 標準座標系 |
| `content` | ✅ | — | 純文字（含 LaTeX `$...$`）；Figure 固定為 `null` |
| `image_path` | — | ✅ | 相對於專案根目錄的 PNG 路徑；未開啟 `--figures` 時為 `null` |
| `related_block_index` | — | ✅ | 關聯題目在同頁 `blocks` 陣列中的索引 |
| `related_content` | — | ✅ | 關聯題目 `content` 前 60 字（供快速人工核查）
```

**已知 Marker OCR 限制（非 extractor.py 問題）：**
- 緊密版面區塊的選項文字偶有遺漏（如 `(A)` 後的中文字）
- 無特殊排版結構的線性方程式（`4x+3y=7`）不會加 `<math>` 標籤
- 預定功能基本實現後再提升辨識完整度

**⚠️ 已知 extractor.py 限制（待第三階段處理）：**
- `_html_to_text()` 把 `<table><tr><td>` 結構完全剝除，數字直接相連（如 `甲乙丙綠茶432紅茶314`）。當某格為多位數時（如 `14`），無法與連續單位數（`1`, `4`）區分，造成歧義。**第三階段 Word 輸出前須改為保留 HTML 結構或在 `<td>` 間插入分隔符。**

---

### `src/visualizer.py` — 排版偵錯視覺化工具

**第二階段更新（2026-03-30）**：改為從 `extracted_data.json` 讀取 Marker OCR 結果，不再重跑 Marker（避免 ~8 分鐘等待）。

**視覺化內容：**
- 藍色垂直線：頁面中線（雙欄判斷基準）
- 色框 + `#N TYPE` 序號標籤：依 `block_type` 區分顏色

| 顏色 | block_type |
|------|-----------|
| 紅 | ListItem |
| 綠 | SectionHeader |
| 橙 | Figure |
| 藍 | Table |
| 紫 | Equation |
| 棕 | Text |
| 灰 | Form |

**使用方式：**

```bash
# 使用預設路徑（data/input/sample.pdf + data/output/extracted_data.json）
python src/visualizer.py

# 指定不同樣本（換考卷測試時使用）
python src/visualizer.py --input data/input/other.pdf --json data/output/other.json --output data/output/other_viz.pdf
```

> 須先執行 `python src/main.py --input <pdf>` 產出對應的 `extracted_data.json`，再執行 visualizer。

**路徑設計：** 使用 `__file__` 推算專案根目錄，確保無論從哪個目錄執行都能找到正確的 `data/` 路徑：

```python
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# src/visualizer.py → src/ → 專案根目錄
```

---

### `src/utils.py` — 雙欄排序工具

**功能：** 解決台灣考卷雙欄排版問題。直接讀取 PDF 文字流，左欄第一行會和右欄第一行交錯，閱讀順序會錯亂。此函式將區塊重新分類排序。

**排序邏輯：**

```
頁面所有區塊
     │
     ├─ 跨越中線？→ full_width（大標題、分節標題）
     ├─ 在中線左側？→ left_col（左欄題目）
     └─ 在中線右側？→ right_col（右欄題目）

以 full_width 區塊的 Y 座標作為分節點，將頁面切成多個區段：
每個區段 = [full_width 標題] → 左欄（按Y軸）→ 右欄（按Y軸）
```

**視覺化範例（含頁面中段跨欄標題）：**

```
┌────────────────────────────────┐
│        [大標題A - 全欄]         │  ← 區段一開始
├───────────────┬────────────────┤
│ 第1題 ...     │ 第11題 ...     │
│ 第2題 ...     │ 第12題 ...     │
├───────────────┴────────────────┤
│      [分節標題B - 全欄]         │  ← 區段二開始
├───────────────┬────────────────┤
│ 第3題 ...     │ 第13題 ...     │
└───────────────┴────────────────┘

輸出順序：大標題A → 第1題 → 第2題 → 第11題 → 第12題
         → 分節標題B → 第3題 → 第13題
```

---

## 三、使用的 Python 模組

### `PyMuPDF`（import 名稱為 `fitz`）

| 功能                     | 用法                                       |
| ------------------------ | ------------------------------------------ |
| 開啟 PDF                 | `fitz.open("檔案.pdf")`                    |
| 取得頁面                 | `doc[0]`（第 1 頁）                        |
| 取得頁面尺寸             | `page.rect.width / height`                 |
| 取得文字區塊             | `page.get_text("blocks")`                  |
| 取得圖片（第二階段）     | `page.get_images()`                        |
| 高解析度截圖 | `page.get_pixmap(matrix=fitz.Matrix(3,3))` |
| 指定區域截圖（Figure 截取） | `page.get_pixmap(matrix=fitz.Matrix(3,3), clip=fitz.Rect(x0,y0,x1,y1))` |

**`get_text("blocks")` 回傳的每筆資料格式：**

```
(x0, y0, x1, y1, "文字內容", block_no, block_type)
  └─座標─┘          └─內容─┘              └─類型─┘
                                    0 = 文字區塊
                                    1 = 圖片區塊
```

---

## 四、目前的限制

### 根本限制（方向調整）

> **目標考卷為掃描 PDF。** `get_text("blocks")` 對掃描 PDF 只回傳圖片區塊（`block_type=1`），無法取得任何文字內容。`extractor.py` 的核心功能目前完全無效。
>
> **專案已決定改為 OCR 管線**，詳見 [PROJECT_PROGRESS.md](PROJECT_PROGRESS.md)。

### 功能限制（待後續階段處理）

| 問題             | 狀態                                       | 解決方式               |
| ---------------- | ------------------------------------------ | ---------------------- |
| 無法讀取掃描文字 | ✅ 已解決（第二階段）                       | Marker PdfConverter OCR 管線 |
| 數學公式變成亂碼 | ✅ 已解決（第二階段）                       | Marker 輸出標準 LaTeX  |
| 圖片尚未提取     | ✅ 已解決（第二階段）                       | Marker 偵測 Figure bbox → PyMuPDF `get_pixmap(clip=)` 截圖 |
| 文字與圖片未關聯 | ✅ 已解決（第二階段）                       | `_associate_figures()`：前一個非 Figure block；若為結構性 block 則取後一個 |
| Table 純文字數字歧義 | ⚠️ 已知問題，待第三階段處理            | `_html_to_text()` 改為保留 HTML 或插入 `<td>` 分隔符 |
| 無法輸出 Word    | ⏳ 待處理                                  | 第三階段               |

---

## 五、已知的程式碼問題

### ✅ 已修正

| 問題 | 修正方式 |
|------|---------|
| `extractor.py` 使用相對引入 `from .utils import sort_blocks`，與 `main.py` 的絕對引入衝突，導致執行時 `ImportError` | 改為 `from utils import sort_blocks`（絕對引入） |
| `full_width` 區塊全部排在最前，導致頁面中段的跨欄標題閱讀順序錯亂 | 以 `full_width` 的 Y 座標作為分節點，區段內依序輸出左欄 → 右欄 |
| `is_left_column()` 函式從未被呼叫，為死碼 | 已刪除 |
| `visualizer.py` 初始位於根目錄，`from utils import sort_blocks` 找不到 `src/utils.py`；移入 `src/` 後路徑基準改變，`data/` 路徑失效 | 移入 `src/`；改用 `BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))` 固定指向專案根目錄 |
| 缺少 `.gitignore`，虛擬環境（venv_* 合計 ~1.4GB）被 git 視為待追蹤檔案，導致 commit 操作報錯 | 建立 `.gitignore`，排除 `venv_*/`、`data/output/`、`__pycache__/`、`.claude/`、`.vscode/` |

> **學習筆記：** 建立專案的第一步應先建立 `.gitignore`，尤其是有虛擬環境的 Python 專案。venv 只是執行環境，透過 `requirements*.txt` 即可重建，不需要也不應該入版控。判斷標準：**「能重新產生的東西不入版控」**。
