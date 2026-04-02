# 專案進度記錄：台灣考卷 PDF 解析工具

---

## 專案目標

將台灣考卷（掃描 PDF）自動化解析，擷取文字、數學公式、幾何圖形，最終輸出為結構化 JSON 與 Word 文件。

**六階段計畫（2026-04-01 修訂）：**

| 階段 | 重點任務 | 狀態 |
|------|---------|------|
| 第一階段 | OCR 工具評估與選定 | ✅ 結案（2026-03-29） |
| 第二階段 | Marker 管線整合，輸出結構化 JSON | ✅ 結案（2026-03-31） |
| 第三階段 | Word 輸出 + 版型配置機制 | ✅ 結案（2026-04-02） |
| 第四階段 | Role 標注 + 題目實體化（AI 介入） | ⏳ 待開始 |
| 第五階段 | SQL 題庫入庫 + 調用介面 | ⏳ 待規劃 |
| 第六階段 | 會考題本格式擴展 | ⏳ 待規劃 |

---

## 第一階段：OCR 工具評估（結案，2026-03-29）

### CLI 原型完成（2026-03-27）

| 項目 | 說明 |
|------|------|
| `src/main.py` | CLI 入口，接受 `--input` 參數，輸出 JSON 至 `data/output/` |
| `src/extractor.py` | 以 PyMuPDF 讀取 PDF，逐頁提取文字區塊與座標 |
| `src/utils.py` | 雙欄排序邏輯：以跨欄標題為分節點，左欄 → 右欄 |
| `src/visualizer.py` | 除錯工具：將區塊邊界與閱讀序號標註於 PDF 上輸出 |

### 關鍵發現：目標 PDF 為掃描影像（2026-03-27）

執行視覺化工具後，輸出 PDF 僅出現藍色中線，紅框與序號完全缺失。

**根本原因：** 目標考卷為掃描 PDF。整頁內容是嵌入的點陣圖，`get_text("blocks")` 回傳的全是 `block_type=1`（圖片區塊），文字層不存在。

**影響：**
- `extractor.py` 核心無效：掃描 PDF 沒有文字層，`extract_raw_data()` 回傳空結果
- `utils.py` `sort_blocks()` 有效：只要給它帶座標的文字區塊，排序邏輯可複用

**決策：** 專案核心管線改為以 OCR 為基礎的掃描文件處理流程。

---

### OCR 工具實驗環境（2026-03-28）

四種工具因依賴套件衝突風險高，採用**各自獨立虛擬環境**的方式並行試驗。

**環境版本確認：**

| 工具 | Python | 版本 | 備註 |
|------|--------|------|------|
| pymupdf4llm | 3.14.0 | 1.27.2.2 | rapidocr_onnxruntime 作為 OCR 後端 |
| PaddleOCR | **3.11.9** | 3.4.0 | paddlepaddle 3.3.1，繁體中文模型 `chinese_cht` |
| Marker | **3.11.9** | 1.10.2 | surya-ocr 0.17.1，Python 3.14 不相容 |
| Pix2Text | **3.11.9** | 1.1.6 | CnOCR 依賴套件與 Python 3.14 不相容 |

> **Python 版本注意：** 主力工具 Marker 使用 Python 3.11.9（路徑 `C:\Python311`），後續整個專案統一至 Python 3.11 開發環境。

---

### 實驗一：pymupdf4llm（2026-03-28）

**安裝問題：**

| 問題 | 原因 | 解法 |
|------|------|------|
| `pymupdf==1.23.8` 安裝失敗 | Python 3.14 無預編譯套件 | 改為 `pymupdf>=1.27.0 --only-binary=:all:` |
| 預設呼叫回傳空字串 | 未安裝 OCR 後端 | 加裝 `rapidocr_onnxruntime` |

**辨識品質：**

| 面向 | 結果 |
|------|------|
| 繁體中文一般文字 | 🟡 繁簡混淆（「選擇」→「暹撑」） |
| 數學公式 | ❌ 完全無法辨識分數結構 |
| 雙欄排版 | ❌ 無座標，`sort_blocks()` 無法介入 |

**結論：** 不適合。核心問題：預設模型以簡體中文為主，且輸出純字串無座標，無法進行版面分析。

---

### 實驗二：PaddleOCR（2026-03-29）

**安裝問題：**

| 問題 | 原因 | 解法 |
|------|------|------|
| `show_log=False` 報錯 | PaddleOCR 3.x 移除此參數 | 刪除 |
| `NotImplementedError: ConvertPirAttribute2RuntimeAttribute` | paddlepaddle 3.3.0+ oneDNN bug（Issue #77340） | 降版至 `paddlepaddle==3.2.2` |
| `too many values to unpack` | 3.x 回傳格式改為 `OCRResult` 物件 | 改用 `r['dt_polys']`、`r['rec_texts']`、`r['rec_scores']` |

**辨識品質：**

| 面向 | 結果 |
|------|------|
| 繁體中文一般文字 | ✅ 正確，高 confidence（0.99+） |
| 數學公式 | 🟡 純文字，分數結構丟失 |
| 雙欄排版 | ✅ `sort_blocks()` 正確介入 |

**結論：** 文字層符合需求，但無法輸出 LaTeX，不適合數學考卷場景。

---

### 實驗三：Marker（2026-03-29）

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

**已修正問題：**

| 問題 | 原因 | 解法 |
|------|------|------|
| `result.md` 輸出 Python 物件 repr（76965 tokens） | `str(rendered)` 輸出 `JSONBlockOutput` repr | 改為 `text, _, _ = text_from_rendered(rendered)` |

**辨識品質：**

| 面向 | 結果 |
|------|------|
| 繁體中文一般文字 | ✅ 正確 |
| 數學公式 | ✅ LaTeX 格式（`\frac{7}{2}x = \frac{2}{3}y`） |
| 表格 | ✅ HTML 格式，結構完整 |
| 版面分析 | ✅ 自動分類 PageHeader / ListGroup / SectionHeader / Equation 等 |
| 座標輸出 | ✅ 每個 block 含 float bbox |
| 執行速度 | 🔴 ~8 分鐘（CPU），GPU 環境下會顯著改善 |

**結論：** 唯一能同時輸出繁體中文 + LaTeX + bbox 的工具，是本專案的最佳選項。

**技術學習筆記：**

> **`str()` 不等於「人類可讀輸出」**：Python 的 `str()` 會呼叫物件的 `__repr__`。使用第三方函式庫時，輸出應優先查文件找到 `to_xxx()` / `render()` / `export()` 方法，而非直接用 `str()` 或 `print()`。

> **Marker JSON 的 `content-ref` 結構**：`ListGroup.html` 只有引用，實際文字在 `children` 裡。目前 `ocr_marker.py` 只提取 top-level blocks，題目文字不會出現在 result.json，但這不影響辨識品質評估，實際管線中已在 `extractor.py` 實作遞迴解析。

> **當主要輸出（result.json）已正確，次要格式輸出（result.md）有 bug 時，可優先評估現有資料再決定是否重跑**，不必每次有 bug 就重跑整個流程（~8 分鐘）。

---

### 實驗四：Pix2Text（2026-03-29）

**安裝問題：**

| 問題 | 原因 | 解法 |
|------|------|------|
| `UnicodeDecodeError: cp950` | Windows pip 用系統編碼讀取含中文注解的 requirements | 將注解改為純 ASCII |
| `fitz.Pixmap(pix, crop_rect.irect)` 報 TypeError | PyMuPDF API 版本變更 | 改用 `page.get_pixmap(matrix=mat, clip=clip_rect)` |

**辨識品質（唯一 Equation block 對照）：**

| | 內容 |
|---|---|
| Marker 輸出 | `\begin{array}{r} -x-2y+2 \\ +) \quad 3x+5y-9 \\ \hline ax+by+c \end{array}` |
| Pix2Text 輸出 | `\begin{array}{c}{\}\\ {\frac{\}{+}\ )...` （結構錯誤） |

**結論：** 公式辨識品質低於 Marker，不需加入管線。

**技術學習筆記：**

> **requirements.txt 的編碼**：Windows pip 用 cp950 讀取，requirements 的注解一律使用 ASCII，不放中文。

> **PyMuPDF 裁切圖片**：舊版 `fitz.Pixmap(pix, crop_rect.irect)` 已失效，新版直接用 `page.get_pixmap(matrix=mat, clip=clip_rect)`，渲染時直接限定區域，記憶體使用更少。

---

### 社群研究報告（2026-03-28）

| 工具 | 中文支援 | 座標輸出 | 社群評價 |
|------|---------|---------|---------|
| **PaddleOCR (PP-OCRv5)** | ✅ 繁簡體 | ✅ bbox | 中文場景最推薦，企業等級準確率 |
| **Surya** | ✅ 90+ 語言 | ✅ 含版面結構 | 擅長版面理解與多欄排版 |
| **Tesseract + chi_tra** | ✅ 繁體語言包 | ✅ hOCR | 老牌工具，準確率不如現代模型 |
| **Qwen2.5-VL / LLM-based** | ✅ 極高 | ❌ 需後處理 | 最高準確率但需 GPU，不適合批次處理 |

> 社群以純文字 OCR 為評估基準，最推薦 PaddleOCR。但本專案同時包含文字與數學公式，最終選定 Marker（唯一同時輸出 LaTeX 的工具）。

---

### OCR 工具比較總結

| 工具 | 繁體中文 | 數學公式 | bbox | 速度 | 適用性 |
|------|---------|---------|------|------|--------|
| pymupdf4llm | ❌ 繁簡混淆 | ❌ 完全丟失 | ❌ 無座標 | 🟢 快 | ❌ 不適合 |
| PaddleOCR | ✅ 高準確率 | ❌ 純文字 | ✅ 有 | 🟢 快 | 🟡 文字層可用，公式不足 |
| **Marker** | ✅ 高準確率 | ✅ LaTeX | ✅ 有 | 🔴 慢 | ✅ **最完整** |
| Pix2Text | ➖ 未測 | 🟡 結構雜亂 | ➖ 未取得 | 🟡 中 | ❌ 低於 Marker |

**選定：Marker** — 四個工具中唯一能同時輸出繁體中文 + LaTeX + bbox 的工具。

---

## 第二階段：Marker 管線整合（進行中）

### 目標

將 Marker 從 `experiments/` 的獨立腳本，整合進 `src/` 的正式管線，使 `main.py` 能接收掃描 PDF 並輸出完整結構化 JSON。

### 完成項目

- [x] `src/extractor.py` 重寫完成（2026-03-30）：Marker PdfConverter 管線正常運作
- [x] 遞迴解析 `block.children` 實作（`_flatten_block()`）
- [x] `src/main.py` 更新：支援 `--figures` 截取圖片，`--run-dir` 輸出至測試場次目錄
- [x] 以 `sample.pdf` 驗證：2 頁 45 個區塊，繁體中文、LaTeX、Table 均正確輸出
- [x] 雙欄排序驗證完成（2026-03-30）：`sort_blocks()` 在 Marker bbox 上運作正常
- [x] 圖片截取與題目關聯邏輯實作完成（2026-03-30）：`_extract_figures()` + `_associate_figures()`
- [x] `visualizer.py` 更新完成（2026-03-30）：從 JSON 讀取，依 block_type 色碼標框
- [x] `main.py` 輸出格式與 JSON schema 確認一致（2026-03-30）
- [x] 多樣本測試完成（2026-03-31）：5 份樣本全部跑通，詳見 `written_record/TEST_REPORT.md`
- [x] PyMuPDF 圖形補建嘗試（2026-03-31）：get_images + get_drawings，確認對掃描 PDF 無效
- [x] DocLayout-YOLO 補建實作（2026-03-31）：新增 `--doclayout` 參數，`_supplement_figures_doclayout()` 方法，視覺化青色框

### 目前斷點

- [x] 執行 sample3 / sample5 驗證 DocLayout-YOLO 補建效果（2026-03-31）：
  - sample5：0 → 17 Figure，小型幾何圖全數補建，精準度足夠 ✅
  - sample3 P2：0 → 1 Figure，體重示意圖補建成功 ✅
  - sample3 P1 促銷海報仍未補建（個案，待大量樣本後確認是否通病）

**Phase 2 結案（2026-03-31）：圖形偵測問題已達可接受水準。**

**已知剩餘限制：**

| 優先級 | 問題 | 影響範圍 | 狀態 |
|--------|------|---------|------|
| 🔴 高 | 有外框選擇題塌縮為單一 Form | **確認為通病**（sample2/4 + sample6 P3/4/6） | Phase 3 前需評估修正（OpenCV / VLM） |
| 🟡 低 | 個別大型圖形仍有漏補（如 sample3 P1 促銷海報） | 個案 | 待更多同版型樣本確認 |
| ⚠️ 已知 | Table 欄位數字相連（`6114` 而非 `6,1,14`） | 所有含表格考卷 | Phase 3 Word 輸出前修正 |

### 圖片處理能力說明

| 能力 | 狀態 | 說明 |
|------|------|------|
| **圖片位置偵測** | ✅ Marker 內建 | layout analysis 自動輸出 `Figure` block + bbox |
| **圖片像素截取** | 需 PyMuPDF 配合 | 用 Marker 的 bbox 傳入 `page.get_pixmap(clip=bbox)` |
| **圖形內容理解** | ❌ 本階段不處理 | 第二階段只做截圖與關聯 |

### 圖片截取與題目關聯驗證（2026-03-30）

以 `sample.pdf` 驗證，3 張 PNG 截圖，全部正確關聯：

| 檔案 | 關聯題目 |
|------|---------|
| `figure_p1_0.png` | 第 1 題「下圖是一個數學遊戲」 |
| `figure_p1_1.png` | 第 5 題「有一條繩子...如下圖」 |
| `figure_p2_0.png` | 計算題第 1 題「右圖為魔法學院園遊會...宣傳單」 |

**關聯策略（`_associate_figures()`）：**
- 取排序後緊鄰的「前一個」非 Figure block
- 若前一個是結構性 block（`SectionHeader` / `Table` / `Form`），改取「後一個」非 Figure block
- **截圖時機：** `_extract_figures()` 須在 `sort_blocks()` **之後**執行，確保序號與閱讀順序一致

### Marker 已知 OCR 限制（2026-03-30）

| 問題 | 說明 | 根源 |
|------|------|------|
| **選項文字遺漏** | 緊密版面區塊辨識失準，原始 `block.html` 就已缺漏 | Marker surya OCR |
| **簡單方程式無 LaTeX** | MFD 只標記有特殊排版結構的公式 | Marker MFD |
| **有外框區塊塌縮 Form** | 有框線區域被整區判為單一 Form | Surya layout model |
| **小型幾何圖未偵測** | 寬高 < ~120pt 低於偵測門檻 | Surya layout model |

> 驗證方式：直接存取 `rendered.children` 的 `block.children` 確認原始 html，確定 extractor.py 輸出正確，問題出在上游 Marker。

---

## 第三階段：LaTeX 轉 Word（進行中）

### 目標

將 `extracted_data.json` 的結構化內容輸出為可編輯的 `.docx` Word 文件，保留：
- 題目文字與閱讀順序（雙欄 → 線性輸出）
- 數學公式（LaTeX `$...$` → Word OfficeMath）
- 圖片嵌入（Figure → 內嵌 PNG）
- 表格結構（Table HTML → Word 表格，修正數字歧義問題）

### 技術路徑（已確認）

| 任務 | 方案 | 狀態 |
|------|------|------|
| LaTeX → Word 公式 | `latex2mathml` → MathML → `MML2OMML.XSL` → OMML | ✅ 實作完成 |
| 圖片嵌入 | python-docx `add_picture()`，依 bbox pt 比例縮放 | ✅ 實作完成 |
| 題目跨頁防護 | `keep_with_next` 段落屬性，題幹 regex 分組 | ✅ 實作完成 |
| 表格數字歧義 | `_html_to_text()` 加 `</td>` → `' \| '` 分隔 | ✅ 已修正 |
| Form 塌縮提示 | 面積比 ≥ 25% 輸出警告段落 | ✅ 實作完成 |
| 章節標題分節 | `sort_blocks` SectionHeader 強制 full_width | ✅ 實作完成 |
| 版型配置介入排序 | `LayoutConfig` + `layout_configs/NA114.yaml`，`section_dividers` 控制分節點 | ✅ 實作完成 |
| role 自動標注 | `LayoutConfig.apply_roles()` 依版型 YAML 填入 `section` / `decoration` | ✅ 實作完成 |

### 完成項目

- [x] `src/exporter.py` 實作完成（2026-04-01）：`ExamExporter` 類別，LaTeX → OMML，圖片嵌入，題目分組
- [x] `assets/MML2OMML.XSL` 從 Office 安裝目錄取得，放置 `assets/`
- [x] `src/main.py` 新增 `--word` / `--json` 參數，支援純 Word 輸出模式
- [x] `_html_to_text()` 表格分隔修正（`</td>` → `' | '`，`</tr>` → `'\n'`）
- [x] `sort_blocks()` SectionHeader 強制 full_width（2026-04-01）
- [x] `extractor.py` sort_input 傳入實際 block_type；所有 block dict 預留 `"role": null`
- [x] sample1 Word 輸出驗證（2026-04-01）：6 個 OMML 公式，2 張嵌入圖片，61 段落，章節標題位置正確
- [x] 版型配置（LayoutConfig）機制實作（2026-04-01）：`layout_configs/NA114.yaml` + `src/layout_config.py`，修正右欄 SectionHeader 題目位移 regression
- [x] 版型配置驗證（2026-04-02）：y_max 修正為 45，block 數量恢復至 45，Q5–Q8 位置正確（場次 #7）

### Phase 3 收尾（已完成）

- [x] 圖片裁切加 padding（2026-04-02）：`_extract_figures()` 加 `FIGURE_PADDING = 8 pt`，clamp 至頁面邊界；3 張 Figure 各增加 16pt 寬高，無邊界溢出

### Phase 3 已確認不修正（移至後續階段）

| 問題 | 原因 | 後續 |
|------|------|------|
| 部分文字 OCR 缺字（如「歲」）、負號缺漏 | Marker/Surya OCR 精度限制，exporter 層無法補救 | Phase 4 VLM 補救評估 |
| 裝飾文字（年班號）仍輸出至 Word | `role="decoration"` 已標注，exporter 未做過濾 | Phase 4 決定是否跳過 |

### Phase 4 預留設計（已實作）

JSON 每個 block 預留 `"role": null` 欄位，供 Phase 4 AI 填入：

| role 值 | 意義 |
|---------|------|
| `"question_stem"` | 題幹（含題號） |
| `"option"` | 選項（A/B/C/D） |
| `"section"` | 章節標題 |
| `"decoration"` | 裝飾文字（年班號、評分說明等） |
| `"figure"` | 圖片 |
| `"equation"` | 獨立公式 |
| `null` | 未分類（Phase 4 處理前預設值） |

---

## 第四階段：Role 標注 + 題目實體化（待開始）

### 目標

將排好順序的 blocks 升格為**題目實體（Question Entity）**：每一題對應一個完整物件，包含題幹、選項列表、圖片列表，可直接對應 SQL schema。

### 架構設計

```
Phase 3 輸出（extracted_data.json，已含 role 部分填入）
        ↓
Step 1：Role Classifier（AI）
  - 輸入：block content + bbox + block_type
  - 任務：填入 role = question_stem / option / section / decoration
  - AI 負責語義辨識；Figure/Equation 的 role 已可由 block_type 直接推斷，不需 AI

        ↓
Step 2：Entity Grouper（規則引擎）
  - 以 role == "question_stem" 為邊界切割 blocks
  - 每個實體 = { stem, options[], figures[], equations[] }
  - 規則可複用 exporter.py 現有的題幹 regex：^[（(）)\s]*\d+[\.\．]
  - 不需 AI（邊界規則是確定性的）

        ↓
Step 3：輸出 question_entities.json
  - 供 Phase 5 SQL 入庫，也可供人工審核
```

### AI 介入規則（Phase 4 原則）

| 原則 | 說明 |
|------|------|
| AI 只做語義判斷 | Role 分類（question_stem vs option vs decoration）屬語義辨識，適合 AI |
| 規則引擎做結構切割 | 題號邊界（regex）、Figure/Equation 判定屬確定性規則，不需 AI |
| AI 輸出需有 confidence | 每個 role 標注附信心分數，低信心的 block 標記為人工審核對象 |
| 批次輸入最小化 token | 每次 API 呼叫只傳同一頁的 content 列表，不傳全文件 |
| 版型 YAML 的地位下降 | Phase 4 AI 直接填 role，YAML 退為邊緣案例的 manual override |

### Form 塌縮補救（Phase 4 延伸）

已知 HA114/M 版型有 Form 塌縮問題。Phase 4 AI 處理時：
- 偵測 `block_type == "Form"` 且面積比 ≥ 25%（現有 exporter 警告條件）
- 將 Form 截圖傳入 Claude API，Prompt 要求直接輸出題目 JSON array
- 輸出結果替換原始 Form block，再進入 Entity Grouper

詳見 `STRATEGY_NOTES.md` 第五節。

---

## 第五階段：SQL 題庫入庫（待規劃）

### 目標

將 `question_entities.json` 永久儲存至 SQL 題庫，支援跨考卷的題目查詢與新考卷編排。

### Schema 設計（初稿）

```
QuestionGroups      ← 題組（一段引導文 + 多個子題，會考題本用）
    │
    ├─ Questions     ← 每一道題
    │       ├─ source_version  (NA114 / HA114 / ...)
    │       ├─ source_file     (原始 PDF 檔名)
    │       ├─ question_type   (choice / fill_in / calculation)
    │       ├─ stem_text       (題幹純文字)
    │       ├─ stem_latex      (題幹內 LaTeX，若有)
    │       ├─ knowledge_tag   (Phase 4 AI 標注，如「二元一次方程式」)
    │       └─ parent_group_id (FK → QuestionGroups，一般題為 null)
    │
    ├─ Options       ← 選擇題選項
    │       ├─ question_id (FK)
    │       ├─ label        (A / B / C / D)
    │       └─ option_text
    │
    └─ Assets        ← 圖片與公式
            ├─ question_id (FK)
            ├─ asset_type  (figure / equation)
            └─ file_path   (PNG 相對路徑)
```

**`parent_group_id` 說明：** 普通考卷的題目此欄為 `null`；會考題本的題組子題填入 `QuestionGroups.id`。現在設計時就加入此欄，未來擴展零改動。

### 實作工具

- **SQLite**（Python 內建 `sqlite3`）：無需額外安裝，適合單機題庫
- 若未來需要多人共用或網頁調用，再遷移至 PostgreSQL

---

## 第六階段：會考題本擴展（待規劃）

### 與一般考卷的關鍵差異

| 差異項 | 一般校用考卷 | 台灣國中會考題本 |
|--------|-----------|----------------|
| 版面 | 雙欄 | 單欄（多為 A4 兩頁一組） |
| 題組 | 無（每題獨立） | 有（引導文 + 2–3 子題） |
| 資訊密度 | 中 | 高（圖文更緊密） |
| 標題格式 | 「一、選擇題」 | 更複雜的分題說明 |

### 需要的架構調整

1. `layout_configs/CAP.yaml` — 單欄版型配置（`layout.type: single_column`）
2. Entity Grouper 加入題組邏輯：偵測「引導文」→ 聚合後續子題到同一 `QuestionGroup`
3. SQL 的 `QuestionGroups` 表在 Phase 5 已預留，此階段直接使用
