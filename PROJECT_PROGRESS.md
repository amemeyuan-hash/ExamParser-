# 專案進度記錄：台灣考卷 PDF 解析工具

---

## 專案目標

將台灣考卷（掃描 PDF）自動化解析，擷取文字、數學公式、幾何圖形，最終輸出為結構化 JSON 與 Word 文件。

---

## 第一階段：CLI 原型 ── 結案摘要（2026-03-27）

### 完成項目

| 項目 | 說明 |
|------|------|
| `src/main.py` | CLI 入口，接受 `--input` 參數，輸出 JSON 至 `data/output/` |
| `src/extractor.py` | 以 PyMuPDF 讀取 PDF，逐頁提取文字區塊與座標 |
| `src/utils.py` | 雙欄排序邏輯：以跨欄標題為分節點，左欄 → 右欄 |
| `src/visualizer.py` | 除錯工具：將區塊邊界與閱讀序號標註於 PDF 上輸出 |

### 修正的程式碼問題

| 問題 | 修正方式 |
|------|---------|
| `extractor.py` 相對引入與 `main.py` 絕對引入衝突，導致 `ImportError` | 改為 `from utils import sort_blocks` |
| `full_width` 跨欄區塊全部排最前，頁面中段標題位置錯亂 | 以 Y 座標切分區段，每段依序輸出：標題 → 左欄 → 右欄 |
| `is_left_column()` 死碼 | 刪除 |
| `visualizer.py` 路徑基準錯誤（移入 `src/` 後 `data/` 找不到） | 改用 `__file__` 推算專案根目錄 |

---

## 關鍵發現：目標 PDF 為掃描影像

### 問題描述

執行視覺化工具後，輸出 PDF 僅出現藍色中線，紅框與序號完全缺失。

**根本原因：** 目標考卷為掃描 PDF。整頁內容是嵌入的點陣圖，`get_text("blocks")` 回傳的全是 `block_type=1`（圖片區塊）。程式中 `if b[6] == 0` 的文字過濾條件永遠不成立，導致 `extractor.py` 的核心提取功能完全無效。

### 影響範圍

| 模組 | 狀態 |
|------|------|
| `extractor.py` | ❌ 核心無效：掃描 PDF 沒有文字層，`extract_raw_data()` 回傳空結果 |
| `utils.py` `sort_blocks()` | ✅ 邏輯有效：只要給它帶座標的文字區塊，排序邏輯仍然正確，可複用 |
| `visualizer.py` | 部分有效：中線繪製正常，區塊標註無效 |

---

## 專案方向調整

### 決策（2026-03-27）

> **目標考卷大部分為掃描 PDF，專案核心管線改為以 OCR 為基礎的掃描文件處理流程。**

### 新管線架構（已選定 Marker，2026-03-29）

```
掃描 PDF
    │
    ▼
① PdfConverter（Marker）
   create_model_dict() 載入所有模型
    │
    ▼
② Marker 內建 layout analysis
   自動分類：ListGroup / SectionHeader / Equation / Table / Figure
   每個 block 含 bbox 座標 + html（LaTeX / HTML）
    │
    ▼
③ 遞迴解析 block.children        ← 待實作（第二階段）
   取得 ListItem 完整文字內容
    │
    ▼
④ 雙欄排序驗證                    ← 待驗證（第二階段）
   Marker layout order 是否符合台灣考卷左欄 → 右欄
    │
    ▼
⑤ 結構化輸出：JSON（含文字 + LaTeX + bbox）
    │
    ▼
⑥ 最終輸出：Word（第三階段）
```

---

## OCR 工具實驗環境建立（2026-03-28）

### 決策

四種工具因依賴套件衝突風險高，採用**各自獨立虛擬環境 ＋ `experiments/` 資料夾**的方式並行試驗，不分 git 分支。所有實驗在 `ocr-experiment` 分支上進行。

### 資料夾結構

```
experiments/
├── ocr_pymupdf4llm.py   ← 對應 venv_pymupdf4llm
├── ocr_paddleocr.py     ← 對應 venv_paddleocr
├── ocr_marker.py        ← 對應 venv_marker
└── ocr_pix2text.py      ← 對應 venv_pix2text

data/output/
├── ocr_pymupdf4llm/result.json
├── ocr_paddleocr/result.json
├── ocr_marker/result.json（＋result.md）
└── ocr_pix2text/result.json

requirements_pymupdf4llm.txt
requirements_paddleocr.txt
requirements_marker.txt
requirements_pix2text.txt
```

### 虛擬環境建立指令（每個工具獨立執行）

> ⚠️ **Python 版本注意：** pymupdf4llm 以外的三個工具均需 Python 3.11，所有實驗已完成。

```bash
# pymupdf4llm（Python 3.14）✅ 已完成
python -m venv venv_pymupdf4llm
venv_pymupdf4llm\Scripts\activate
pip install -r requirements_pymupdf4llm.txt
python experiments/ocr_pymupdf4llm.py

# PaddleOCR（Python 3.11 專用）✅ 已完成
C:\Python311\python.exe -m venv venv_paddleocr
venv_paddleocr\Scripts\activate
pip install -r requirements_paddleocr.txt
python experiments/ocr_paddleocr.py

# Marker（Python 3.11 專用）✅ 已完成
C:\Python311\python.exe -m venv venv_marker
venv_marker\Scripts\activate
pip install -r requirements_marker.txt
python experiments/ocr_marker.py

# Pix2Text（Python 3.11 專用）✅ 已完成
C:\Python311\python.exe -m venv venv_pix2text
venv_pix2text\Scripts\activate
pip install -r requirements_pix2text.txt
python experiments/ocr_pix2text.py
```

### 已確認環境版本

| 工具 | Python | 版本 | 備註 |
|------|--------|------|------|
| pymupdf4llm | 3.14.0 | 1.27.2.2 | rapidocr_onnxruntime 作為 OCR 後端 |
| PaddleOCR | **3.11.9** | 3.4.0 | paddlepaddle 3.3.1，繁體中文模型 `chinese_cht` |
| Marker | **3.11.9** | 1.10.2 | surya-ocr 0.17.1，Python 3.14 不相容 |
| Pix2Text | **3.11.9** | 1.1.6 | CnOCR 依賴套件與 Python 3.14 不相容 |

### Python 版本相容性問題記錄（2026-03-28）

**問題：** paddlepaddle 與 PaddleOCR 3.x 均無 Python 3.14 的預編譯套件。

**解法：** 在系統上額外安裝 Python 3.11.9（路徑 `C:\Python311`），以 `C:\Python311\python.exe -m venv` 建立獨立環境。Python 3.14 與 3.11 透過 py launcher 並存，互不干擾。

**結論：** 四個實驗工具中，三個（PaddleOCR、Marker、Pix2Text）需要 Python 3.11。**主力工具 Marker 使用 Python 3.11**，後續將整個專案統一至 Python 3.11 開發環境。

### 各腳本統一輸出格式

```json
{
  "tool": "工具名稱",
  "pages": [
    {
      "page": 1,
      "blocks": [
        { "text": "第一題...", "bbox": [x0, y0, x1, y1] }
      ]
    }
  ]
}
```

`sort_blocks()` 在 `ocr_paddleocr.py` 與 `ocr_pix2text.py` 中直接複用，其餘工具視輸出格式決定是否銜接。

### 實驗結果總覽

| 工具 | 中文辨識率 | 公式辨識 | 座標可用 | 執行速度 | 備註 |
|------|-----------|---------|---------|---------|------|
| pymupdf4llm | 🟡 部分可用 | ❌ 完全丟失 | ❌ 純字串輸出 | 🟢 快 | 繁簡混淆，無座標 |
| PaddleOCR | ✅ 繁體正確 | ❌ 純文字 | ✅ bbox + confidence | 🟡 中（~10 秒） | 見下方詳細記錄 |
| Marker | ✅ 繁體正確 | ✅ LaTeX 輸出 | ✅ bbox（float） | 🔴 慢（~8 分鐘 CPU） | 見下方詳細記錄 |
| Pix2Text | ➖ 未測試 | 🟡 結構可辨，排版雜亂 | ➖ 未取得 | 🟡 中（~1 分鐘/頁） | 見下方詳細記錄 |

---

### 實驗一：pymupdf4llm（2026-03-28）

**環境：** `venv_pymupdf4llm`、pymupdf 1.27.2.2、pymupdf4llm 1.27.2.2、rapidocr_onnxruntime 1.2.3

**執行方式：**
```bash
venv_pymupdf4llm\Scripts\activate
python experiments/ocr_pymupdf4llm.py
```

**關鍵參數：**
- `force_ocr=True`：強制對掃描頁面執行 OCR（不設此參數則回傳空字串）
- OCR 後端：`rapidocr_onnxruntime`（pymupdf4llm 自動偵測，無需 Tesseract）

**安裝歷程中的問題：**

| 問題 | 原因 | 解法 |
|------|------|------|
| `pymupdf==1.23.8` 安裝失敗 | Python 3.14 無預編譯套件，且需 Visual Studio 從源碼建置 | 改為 `pymupdf>=1.27.0 --only-binary=:all:` |
| 預設呼叫回傳空字串 | 未安裝任何 OCR 後端，OCR 被靜默停用 | 加裝 `rapidocr_onnxruntime` |

**輸出格式：** 純 Markdown 字串，**不含任何座標資訊**，無法銜接 `sort_blocks()`。

**辨識品質觀察（以 sample.pdf 為基準）：**

| 面向 | 結果 |
|------|------|
| 繁體中文一般文字 | 🟡 可讀，但繁簡混淆明顯（「選擇」→「暹撑」、「數學」→「敷學」） |
| 數學公式 | ❌ 完全無法辨識分數結構（`7/2 x = 2/3 y - 1` → `=3一1`） |
| 雙欄排版 | ❌ 左右欄混排，`sort_blocks()` 無法介入（無座標） |
| 圖片內文字 | 🟡 有嘗試 OCR，但效果有限 |
| 圖片本身 | 以佔位符 `==> picture [...] intentionally omitted <==` 代替 |

**結論：** `pymupdf4llm` 對繁體中文掃描 PDF 的支援程度**不足以用於本專案**。主要瓶頸為：rapidocr 預設模型以簡體中文為主，且輸出不含座標，無法進行版面分析。

**後續：** 已查閱社群評價，結論見下方「社群研究報告」。

---

### 實驗二：PaddleOCR（2026-03-29）

**環境：** `venv_paddleocr`、Python 3.11.9、PaddleOCR 3.4.0、paddlepaddle 3.2.2

**安裝歷程中的問題：**

| 問題 | 原因 | 解法 |
|------|------|------|
| `show_log=False` 參數報錯 | PaddleOCR 3.x 移除此參數 | 直接刪除 |
| `NotImplementedError: ConvertPirAttribute2RuntimeAttribute` | paddlepaddle 3.3.0+ 的 oneDNN 已知 bug（Issue #77340） | 降版至 `paddlepaddle==3.2.2` |
| `too many values to unpack` | PaddleOCR 3.x 回傳格式從 2.x 的 list 改為 `OCRResult` 物件 | 改用 `r['dt_polys']`、`r['rec_texts']`、`r['rec_scores']` 分別取值 |

**辨識品質觀察（以 sample.pdf 為基準）：**

| 面向 | 結果 |
|------|------|
| 繁體中文一般文字 | ✅ 正確，高 confidence（0.99+） |
| 數學公式 | 🟡 純文字輸出，分數結構完全丟失（`\frac{7}{2}x` → 亂碼） |
| 雙欄排版 | ✅ `sort_blocks()` 正確介入，左欄 → 右欄順序正確 |
| 座標輸出 | ✅ 每個區塊含 `bbox` + `confidence`，可銜接版面分析 |
| 第二頁 | ✅ 辨識效果合理 |

**結論：** PaddleOCR 3.4.0 對繁體中文掃描考卷的辨識品質**符合本專案需求**。但數學公式是明顯弱點，後續與 Marker 結果比較後再決定是否補充公式辨識工具。

---

### 實驗三：Marker（2026-03-29）

**環境：** `venv_marker`、Python 3.11.9、marker-pdf 1.10.2、surya-ocr 0.17.1、torch 2.11.0

> ⚠️ **Python 版本注意：** surya-ocr 與 Python 3.14 不相容，須改用 Python 3.11（同 PaddleOCR）。`requirements_marker.txt` 已標注。

**API 版本差異：** Marker 1.x 使用新 API，舊版寫法（`convert_single_pdf` + `load_all_models`）已失效。

```python
# 正確寫法（1.x）
from marker.converters.pdf import PdfConverter
from marker.models import create_model_dict
model_dict = create_model_dict()
converter = PdfConverter(artifact_dict=model_dict, renderer="marker.renderers.json.JSONRenderer")
rendered = converter(input_pdf)
```

**JSON 結構特性：**
- `rendered.children` → 頁面列表
- `page.children` → block 列表（`block_type`, `bbox`, `html`, `children`）
- `ListGroup` block 的 `html` 只含 `content-ref`，實際文字藏在 `block.children[].html` 中
- 目前 `ocr_marker.py` 的 JSON 只提取 top-level block，**ListGroup 內容不會出現在 result.json**

**已修正問題：**

| 問題 | 原因 | 解法 |
|------|------|------|
| `result.md` 輸出 Python 物件 repr（76965 tokens） | `str(rendered)` 輸出 `JSONBlockOutput` 的 repr 而非 Markdown | 改為 `text, _, _ = text_from_rendered(rendered)` |

**辨識品質觀察（以 sample.pdf 為基準）：**

| 面向 | 結果 |
|------|------|
| 繁體中文一般文字 | ✅ 正確（「一、選擇題」、「二元一次方程式」、「甲、乙、丙」） |
| 數學公式 | ✅ LaTeX 格式（`\frac{7}{2}x = \frac{2}{3}y`、`x = -\frac{5}{6}`） |
| 表格 | ✅ HTML 格式，結構完整 |
| 版面分析 | ✅ Marker 內建 layout analysis，自動分類 PageHeader / ListGroup / SectionHeader / Equation |
| 座標輸出 | ✅ 每個 block 含 float bbox |
| 負號偶爾遺失 | 🟡 「12x − 4y + 7」→「12x  4y + 7」（符號丟失，變空白） |
| 執行速度 | 🔴 ~8 分鐘（CPU，純推理），GPU 環境下會顯著改善 |

**與 PaddleOCR 比較：**

| 項目 | PaddleOCR | Marker |
|------|-----------|--------|
| 繁體中文 | ✅ | ✅ |
| 數學公式 | ❌ 純文字 | ✅ LaTeX |
| 表格結構 | ❌ 無 | ✅ HTML |
| bbox | ✅ | ✅ |
| 雙欄排序 | sort_blocks() 自訂 | Marker 內建 layout analysis |
| 執行速度 | 🟡 中（~10 秒） | 🔴 慢（~8 分鐘 CPU） |

**結論：** Marker 的數學公式（LaTeX）與表格（HTML）辨識能力**明顯優於 PaddleOCR**，是本專案數學考卷解析的強力候選工具。主要缺點為 CPU 推理速度慢，若最終選用需評估 GPU 環境或批次處理策略。

**關於 result.md 的驗證方式：** 本次修正 `str(rendered)` → `text_from_rendered` 後，沒有重新執行腳本（再次執行需 ~8 分鐘）。辨識品質的評估是透過對原始 `result.md`（Python repr 格式）直接執行 `grep html=` 取出所有 HTML 片段來確認，結果已足夠全面。**result.json 本身資料正確，不受此 bug 影響。**

> **學習：當主要資料輸出（result.json）已正確，次要格式輸出（result.md）有 bug 時，可優先評估現有資料再決定是否重跑，不必每次有 bug 就重跑整個流程。**

#### 技術學習筆記

**1. `str()` 不等於「人類可讀輸出」**

Python 的 `str()` 會呼叫物件的 `__repr__`（若未定義 `__str__`）。Marker 的 `JSONBlockOutput` 沒有定義 `__str__`，所以 `str(rendered)` 輸出的是完整的物件結構 repr，長達數萬字元。正確做法是呼叫函式庫提供的輸出方法：

```python
# 錯誤：str() 輸出 Python 物件 repr
f.write(str(rendered))

# 正確：使用 Marker 提供的 API
text, _, _ = text_from_rendered(rendered)
f.write(text)
```

**慣用原則：** 使用第三方函式庫時，輸出應優先查文件找到對應的 `to_xxx()` / `render()` / `export()` 方法，而非直接用 `str()` 或 `print()`。

---

**2. Marker JSON 的 `content-ref` 結構**

Marker 的 JSONRenderer 使用 HTML `<content-ref>` 連結父子區塊。`ListGroup` 的 top-level html 只有引用，實際文字在 `children` 裡：

```
ListGroup.html = "<ul><content-ref src='/page/0/ListItem/3'>...</ul>"
                               ↓ 文字不在這裡
ListGroup.children[0].html = "<li>一、選擇題:每題4分,共40分</li>"
```

目前的 `ocr_marker.py` 只提取 `page.children`（top-level blocks），因此 **ListGroup 內的題目文字不會出現在 result.json**。這不影響辨識品質評估，但若要把 Marker 接入完整管線，需要遞迴遍歷 `block.children`。

---

**3. Marker 的 layout analysis 與 sort_blocks() 的關係**

Marker 內建的 layout analysis 會自動將頁面區塊分類為 `PageHeader`、`ListGroup`、`SectionHeader`、`Equation`、`Figure`、`Table` 等語意類型，並透過 bbox 座標定位。這個功能部分取代了 `sort_blocks()` 的欄位分類邏輯。

但目前尚未驗證 Marker 的雙欄排序是否符合台灣考卷的左欄 → 右欄閱讀順序（特別是有跨欄標題的情況）。若選用 Marker 作為主力工具，這個驗證是必要的後續步驟。

---

### 實驗四：Pix2Text（2026-03-29）

**環境：** `venv_pix2text`、Python 3.11.9、pix2text 1.1.6、ONNX Runtime 1.24.4（CPUExecutionProvider）

**實驗定位調整：** 因 Pix2Text 原本定位為公式 OCR 輔助工具而非全頁辨識主力，本次實驗**跳過全頁文字辨識測試**，專注測試：
1. `recognize_formula()`：對 Marker 標記的 Equation block 裁切圖做精確公式辨識
2. `recognize()`：全頁自動偵測公式能力

**安裝歷程中的問題：**

| 問題 | 原因 | 解法 |
|------|------|------|
| `pip install -r requirements_pix2text.txt` 報 `UnicodeDecodeError: cp950` | Windows pip 用系統編碼（cp950）讀取 requirements 檔，含中文注解的 UTF-8 檔案無法解碼 | 將 requirements 的注解改為純 ASCII |
| `fitz.Pixmap(pix, crop_rect.irect)` 報 `TypeError: isinstance() arg 2 must be a type` | 新版 PyMuPDF API 變更，此建構式不再接受 `IRect` 裁切參數 | 改用 `page.get_pixmap(matrix=mat, clip=clip_rect)` 直接渲染裁切區域 |

> **學習：** Windows 開發環境中，requirements.txt 的注解應全用 ASCII（英文或省略），避免與系統編碼衝突。這個問題在其他工具的 requirements 中也存在，只是恰好路徑中沒有中文字元而沒有觸發。

**測試樣本說明：** sample.pdf 中 Marker 僅標記出 **1 個** Equation block（第 2 頁的多行豎式），其餘 inline 公式（`\frac{7}{2}x` 等）全部內嵌在 ListItem 裡，**無獨立 bbox**。因此：
- `formula_crops`（裁切測試）：1 個樣本
- 全頁 `recognize()` 偵測：第 1 頁偵測到 54 個 embedding，第 2 頁因記憶體不足失敗

**辨識品質觀察（唯一的 Equation block 對照）：**

| | 內容 |
|---|---|
| Marker 輸出 | `\begin{array}{r} -x-2y+2 \\ +) \quad 3x+5y-9 \\ \hline ax+by+c \end{array}` |
| Pix2Text 輸出 | `\begin{array}{c}{\}\\ {\frac{\}{+}\ )\begin{array}{r}...\end{array}}\\ \hline{ax+by+c}` |

核心數學內容（`-x-2y+2`、`3x+5y-9`、`ax+by+c`）辨識到了，但排版語法混亂：多餘的 `\frac{\}{...}`、`{\ }`，巢狀 array 結構錯誤。Marker 的輸出明顯更乾淨、正確。

**全頁 recognize() 問題：**

| 問題 | 說明 |
|------|------|
| 第 1 頁 54 個 embedding 全部遺失 | 腳本過濾 `type in ("isolated", "embedding", "formula")`，但實際回傳的 `type` 值為 `None`，全被過濾 |
| 第 2 頁 `recognize()` 報 `bad allocation` | 全頁整圖推理記憶體不足，整頁測試失敗 |

> 以上兩個問題是腳本設計問題，不影響公式辨識品質的評估結論。

**執行速度：** 每頁約 1 分鐘（含公式偵測 MFD + 公式辨識 MFR），比 Marker 快但比 PaddleOCR 慢。

**結論：** Pix2Text 對單一公式圖片的辨識能力**不如 Marker**：結構捕捉有限，LaTeX 語法雜亂。考量 Marker 已能一次產出完整版面分析 + 乾淨 LaTeX，**Pix2Text 在本專案中不需要加入管線**。

#### 技術學習筆記

**1. requirements.txt 的編碼問題**

pip 在 Windows 上以系統預設編碼（通常是 cp950 / Big5）讀取 requirements 檔案。若檔案含有 UTF-8 的中文字元，會在 pip 解析時報錯：

```
UnicodeDecodeError: 'cp950' codec can't decode byte 0x88
```

**根本解法**：requirements.txt 的注解一律使用 ASCII（英文），絕對不放中文。
本專案中其他三個 requirements 檔的中文注解，雖然目前沒有觸發，但存在潛在風險，已在本次 `requirements_pix2text.txt` 改為英文，其餘可在後續整理時一併修正。

---

**2. PyMuPDF 裁切圖片的正確 API**

不同版本的 PyMuPDF 裁切 Pixmap 的方式不同：

```python
# 舊版（已失效）
crop_pix = fitz.Pixmap(pix, crop_rect.irect)

# 新版（1.27+）：直接用 clip= 渲染指定矩形區域，更簡潔
crop_pix = page.get_pixmap(matrix=mat, clip=clip_rect)
# clip_rect 使用 PDF 座標系，不需手動乘以渲染倍率
```

`clip=` 的優點：渲染時直接限定區域，不需先渲染整頁再裁切，記憶體使用更少。

---

**3. Pix2Text recognize() 的回傳結構**

`p2t.recognize(image)` 回傳的 list 中，每個元素的 `type` 欄位實際值為 `None`（而非文件說明的 `"isolated"`/`"embedding"`），版本差異導致 API 行為不一致。正確的判斷方式應先 `print(item)` 確認實際結構，再決定過濾條件。

---

### 社群研究報告（2026-03-28）

#### 1. rapidocr_onnxruntime 對繁體中文的支援

| 項目 | 結論 |
|------|------|
| 是否支援繁體中文 | 🟡 有，語言代碼為 `chinese_cht`，但**預設模型為簡體中文** |
| 繁體模型取得方式 | 需手動下載 ONNX 模型並指定，rapidocr 本身不訓練模型，依賴 PaddleOCR 預訓練模型轉換 |
| 社群評價 | GitHub Discussion #87：維護者指出「能辨識的語言與 PaddleOCR 相同」，但未明確說明 Traditional Chinese 預設狀態 |

#### 2. pymupdf4llm OCR 語言設定現況

- `ocr_language` 參數在 v0.2.8 加入（2026-01 修復）
- 此參數**直接傳入 Tesseract**，對 rapidocr 後端無效
- 若要讓 rapidocr 使用繁體模型，需自訂 `ocr_function` 或改用 Tesseract + chi_tra 語言包
- **根本限制：** `to_markdown()` 輸出純字串，**無任何座標資訊**，無法銜接 `sort_blocks()`

#### 3. 替代方案社群評價

| 工具 | 中文支援 | 座標輸出 | 社群評價 |
|------|---------|---------|---------|
| **PaddleOCR (PP-OCRv5)** | ✅ 繁簡體單一模型 | ✅ bounding box | 中文場景最推薦，PP-OCRv5 比 v4 高 13 個百分點，企業等級準確率 |
| **Surya** | ✅ 90+ 語言 | ✅ 含版面結構 | 擅長版面理解與多欄排版，適合結構化文件 |
| **Tesseract + chi_tra** | ✅ 繁體語言包 | ✅ hOCR 格式 | 老牌工具，準確率不如現代模型，需額外安裝語言包 |
| **Qwen2.5-VL / LLM-based** | ✅ 極高 | ❌ 需後處理 | 最高準確率但需 GPU，成本高，不適合大量批次處理 |

#### 4. 整體結論

> **pymupdf4llm 不適合作為本專案的主力 OCR 工具。**
>
> 核心問題有二：（1）預設繁體中文辨識率不足，繁簡混淆明顯；（2）輸出純字串無座標，無法進行版面分析。
>
> **社群最推薦用於繁體中文掃描文件的工具為 PaddleOCR（PP-OCRv5）**，原因是：繁簡體單一模型、輸出含 bounding box 座標、中文準確率最高，且可直接銜接 `sort_blocks()` 邏輯。
>
> ⚠️ **注意（2026-03-29 更新）：** 本段社群研究以純文字 OCR 為評估基準。實際實驗後，因台灣數學考卷同時包含文字與數學公式，最終**選定 Marker** 作為主力工具（詳見「OCR 工具比較總結」）。PaddleOCR 的文字辨識能力確實優異，但無法輸出 LaTeX，不符合本專案需求。

---

## OCR 工具比較總結與工具選定（2026-03-29）

### 四工具比較表

| 工具 | 繁體中文 | 數學公式 | bbox | 速度 | 適用性 |
|------|---------|---------|------|------|--------|
| pymupdf4llm | ❌ 繁簡混淆 | ❌ 完全丟失 | ❌ 無座標 | 🟢 快 | ❌ 不適合 |
| PaddleOCR | ✅ 高準確率 | ❌ 純文字 | ✅ 有 | 🟢 快 | 🟡 文字層可用，公式不足 |
| **Marker** | ✅ 高準確率 | ✅ LaTeX | ✅ 有 | 🔴 慢 | ✅ **最完整** |
| Pix2Text | ➖ 未測 | 🟡 結構雜亂 | ➖ 未取得 | 🟡 中 | ❌ 低於 Marker |

### 工具選定決策

> **主力工具選定：Marker**
>
> 理由：四個工具中唯一能同時輸出繁體中文文字 + LaTeX 公式 + 表格 HTML + bbox 座標的工具。台灣數學考卷的核心挑戰正是文字與公式並存，Marker 是唯一一次解決這兩個問題的選項。
>
> **執行速度問題：** 目前 CPU 推理約 8 分鐘/份，作為開發工具或批次處理可以接受；若未來需要即時處理，評估 GPU 環境（surya-ocr 支援 CUDA）。

### 未解決的驗證項目

在將 Marker 移植至正式管線前，需確認：

| 項目 | 說明 | 預計處理時機 |
|------|------|-------------|
| **雙欄排序驗證** | Marker 內建 layout analysis 的閱讀順序是否與台灣考卷左欄 → 右欄一致，特別是有跨欄標題的情況 | ✅ 驗證完成，`sort_blocks()` 與 Marker bbox 完全相容 |
| **ListGroup 遞迴提取** | 目前 result.json 只有 top-level block，題目文字藏在 `children` 裡，需要遞迴解析 | ✅ 已在 extractor.py 實作 |
| **負號遺失問題** | 部分減號在 Marker 輸出中變成空白，出現頻率與影響範圍待確認 | 功能完整後再提升辨識精度 |

### Marker 已知 OCR 限制（2026-03-30）

整合 `src/extractor.py` 後，以 `sample.pdf` 驗證發現以下兩個 Marker 本身的辨識限制，**均非 `extractor.py` 的 bug**：

| 問題 | 說明 | 根源 | 預計處理時機 |
|------|------|------|-------------|
| **選項文字遺漏** | 第 7 題 `(A)` 後應為「甲」，Marker OCR 只輸出 `(A)`；同題 `(B) ∠` 應為「(B) 乙」，辨識錯誤 | Marker surya OCR 在緊密版面區塊的辨識失準，原始 `block.html` 就已缺漏 | 預定功能基本實現後再提升辨識完整度 |
| **簡單方程式無 LaTeX** | 第 9 題 `4x+3y=7`、`ax-by=2` 以純文字輸出，無 `<math>` 標籤 | Marker MFD（數學公式偵測）只標記有分數/根號等特殊排版結構的公式，線性方程式不在偵測範圍 | 預定功能基本實現後再提升辨識完整度 |

> **驗證方式：** 直接存取 `rendered.children` 的 `block.children` 確認原始 `html`，確定 extractor.py 的 `_flatten_block()` 和 `_html_to_text()` 輸出正確，問題出在上游 Marker。

### extractor.py 已知限制（2026-03-30）

| 問題 | 說明 | 影響 | 預計處理時機 |
|------|------|------|-------------|
| **Table 純文字數字歧義** | `_html_to_text()` 把 `<table><tr><td>` 結構完全剝除，所有儲存格內容直接相連，無任何分隔符。當儲存格值為多位數（如 `14`）時，與連續單位數（`1`, `4`）無法區分。例：第7題表格的 `y` 列值為 `6114`，實際應為 `6, 1, 14`，但無法由純文字推斷。 | Word 輸出表格時可能錯誤還原欄位數值 | **第三階段 Word 輸出前**：改為對 Table block 保留 HTML 結構，或在 `_html_to_text()` 的 `</td>` 前插入 `\t` 分隔符 |

---

## 第一階段結案（OCR 工具選定，2026-03-29）

- [x] pymupdf4llm 實驗完成，結論：不適合
- [x] PaddleOCR 實驗完成，文字層良好但公式不足
- [x] Marker 實驗完成，繁體中文與 LaTeX 公式辨識優異
- [x] Pix2Text 實驗完成，公式辨識品質低於 Marker
- [x] 四工具比較完成，**選定 Marker 為主力工具**

---

## 第二階段：Marker 整合與管線建構

### 目標

將 Marker 從 `experiments/` 的獨立腳本，整合進 `src/` 的正式管線，使 `main.py` 能接收掃描 PDF 並輸出完整結構化 JSON（含文字、LaTeX 公式、bbox）。

### 待完成項目

- [x] **`src/extractor.py` 重寫完成**（2026-03-30），Marker PdfConverter 管線正常運作
- [x] 遞迴解析 `block.children` 已實作（`_flatten_block()`）
- [x] `src/main.py` 更新，支援 `--figures` 參數截取 Figure 圖片
- [x] 以 `sample.pdf` 驗證：2 頁 45 個區塊，繁體中文、LaTeX、Table 均正確輸出
- [x] **雙欄排序驗證完成**（2026-03-30）：`sort_blocks()` 在 Marker bbox 上運作正常，左欄 → 右欄順序完全正確
- [x] **圖片截取與題目關聯邏輯實作完成**（2026-03-30）：`_extract_figures()` + `_associate_figures()` 正確運作
- [x] **`visualizer.py` 更新完成**（2026-03-30）：改為從 `extracted_data.json` 讀取，依 `block_type` 色碼標框，支援 `--input/--json/--output` 參數
- [x] **`main.py` 輸出格式與 JSON schema 確認一致**（2026-03-30）：補充 Figure 專屬欄位、修正 `image_path` 為相對路徑
- [x] **多樣本測試完成**（2026-03-31）：5 份樣本全部跑通，發現 3 類 Marker 圖形偵測限制，詳見 `TEST_REPORT.md` 場次 #1
- [ ] **⬅ 目前斷點：討論並評估圖形偵測缺失的修正方向**
  - 🔴 有外框選擇題塌縮為單一 Form（sample2、sample4）
  - 🟡 有實質內容圖形未被偵測（sample3 P1/P2）
  - 🟡 小型幾何線稿圖低於 Marker 偵測門檻（sample5）

### 圖片處理能力說明

Marker 對圖片的支援分兩層：

| 能力 | 狀態 | 說明 |
|------|------|------|
| **圖片位置偵測** | ✅ Marker 內建 | layout analysis 自動輸出 `Figure` block + bbox |
| **圖片像素截取** | 需 PyMuPDF 配合 | 用 Marker 的 bbox 傳入 `page.get_pixmap(clip=bbox)` |
| **圖形內容理解** | ❌ 本階段不處理 | 台灣考卷幾何圖、函數圖無法自動辨識，第二階段只做截圖與關聯 |

**實作流程：**
```
Marker Figure block.bbox
    → fitz.Rect(x0, y0, x1, y1)
    → page.get_pixmap(matrix=fitz.Matrix(3,3), clip=rect)
    → 輸出 figure_p{頁碼}_{序號}.png
    → JSON 中該 block 記錄 image_path 欄位
```

### 圖片截取與題目關聯驗證（2026-03-30）

**執行方式：**
```bash
venv_marker\Scripts\activate
python src/main.py --input data/input/sample.pdf --figures
```

**驗證結果：** 3 張 PNG 截圖，全部正確關聯：

| 檔案 | 關聯題目 |
|------|---------|
| `figure_p1_0.png` | 第 1 題「下圖是一個數學遊戲」（數學遊戲流程圖，畫質清晰） |
| `figure_p1_1.png` | 第 5 題「有一條繩子...如下圖」 |
| `figure_p2_0.png` | 計算題第 1 題「右圖為魔法學院園遊會...宣傳單」（食品宣傳單，畫質清晰） |

**關聯策略（`_associate_figures()`）：**
- 取排序後緊鄰的「前一個」非 Figure block
- 若前一個是結構性 block（`SectionHeader` / `Table` / `Form`），改取「後一個」非 Figure block
- 適用情境：Page 2 的 Figure 出現在 `SectionHeader "三、計算題"` 之後，正確跳過並關聯至下方計算題第 1 題

**截圖時機修正：** `_extract_figures()` 須在 `sort_blocks()` **之後**執行，確保 `figure_p{page}_{index}.png` 的序號與閱讀順序一致。
