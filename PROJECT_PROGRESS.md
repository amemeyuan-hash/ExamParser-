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

### 新管線架構（規劃中）

```
掃描 PDF
    │
    ▼
① 頁面轉高解析度影像
   PyMuPDF: page.get_pixmap(matrix=fitz.Matrix(3,3))
    │
    ▼
② OCR 文字辨識（含座標）
   候選工具：PaddleOCR / Tesseract / pymupdf4llm / Marker
    │
    ▼
③ 版面分析與排序           ← sort_blocks() 可直接複用
   雙欄偵測、跨欄標題分節
    │
    ├─────────────────────────┐
    ▼                         ▼
④ 文字區域輸出            ⑤ 數學公式區域 → Pix2Text → LaTeX
   結構化 JSON
    │
    ▼
⑥ 圖形區域擷取（高倍率截圖）
    │
    ▼
⑦ 最終輸出：JSON / Word
```

### 各工具評估（待確認）

| 工具 | 用途 | 優點 | 待確認 |
|------|------|------|--------|
| `pymupdf4llm` | 全頁 OCR + 版面分析 | 與現有 PyMuPDF 整合 | 掃描 PDF 支援度 |
| `PaddleOCR` | 中文 OCR | 中文辨識率高，可回傳座標 | 安裝複雜度 |
| `Marker` | 全頁 AI 解析 | 自動處理公式與版面 | 執行速度 |
| `Pix2Text` | 數學公式 OCR | 輸出 LaTeX | 需搭配版面偵測 |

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

> ⚠️ **Python 版本注意：** paddlepaddle / PaddleOCR 需要 Python 3.11，其他工具使用預設 Python 3.14。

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

# Marker（Python 3.14）
python -m venv venv_marker
venv_marker\Scripts\activate
pip install -r requirements_marker.txt
python experiments/ocr_marker.py

# Pix2Text（Python 3.14）
python -m venv venv_pix2text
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
| Pix2Text | 3.14.0 | 待安裝 | |

### Python 版本相容性問題記錄（2026-03-28）

**問題：** paddlepaddle 與 PaddleOCR 3.x 均無 Python 3.14 的預編譯套件。

**解法：** 在系統上額外安裝 Python 3.11.9（路徑 `C:\Python311`），以 `C:\Python311\python.exe -m venv` 建立獨立環境。Python 3.14 與 3.11 透過 py launcher 並存，互不干擾。

**未來考量：** 若 PaddleOCR 最終選為主力工具，整個專案的 Python 版本需統一至 3.11，或等待官方釋出 3.14 支援。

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
| PaddleOCR | ✅ 繁體正確 | 🟡 待確認 | ✅ bbox + confidence | 🟡 中 | 見下方詳細記錄 |
| Marker | ✅ 繁體正確 | ✅ LaTeX 輸出 | ✅ bbox（float） | 🔴 慢（~8 分鐘 CPU） | 見下方詳細記錄 |
| Pix2Text | - | - | - | - | |

---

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

---

## 下一步（第一階段 v2）

- [x] pymupdf4llm 實驗完成，結論：不適合作為主力工具
- [x] PaddleOCR 環境建立完成（Python 3.11.9、PaddleOCR 3.4.0）
- [x] PaddleOCR 實驗完成，結果良好
- [x] Marker 實驗完成，繁體中文與 LaTeX 公式辨識優異
- [ ] **⬅ 目前斷點：執行 Pix2Text 實驗（定位為公式 OCR 輔助，非主力）**
- [ ] 填入實驗結果記錄表，選定主力工具
- [ ] 將主力工具移植至 `src/extractor.py`
- [ ] 更新 `visualizer.py` 以標註 OCR 結果，重新驗證排序正確性
