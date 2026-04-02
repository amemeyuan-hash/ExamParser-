# 程式碼導覽：台灣考卷 PDF 解析工具

> 本文件說明目前各階段的程式碼架構、每個檔案的功能，以及使用到的 Python 模組。
> 目前所在分支：`ocr-experiment`（第三階段，Word 輸出進行中）

---

## 一、整體執行流程

```
使用者在終端機輸入指令
        │
        ▼
  main.py  ←── 接收 --input / --json / --word / --layout-config 參數
        │         （可加 --run-dir 指定輸出場次目錄）
        │
        ├─ [--layout-config] LayoutConfig（layout_config.py）
        │     └─ 解析版型 YAML，提供 section_dividers / filter_ignored / apply_roles
        │
        ▼
  ExamExtractor（extractor.py）
        │
        ├─ Marker PdfConverter + create_model_dict() 載入模型
        │
        ├─ 對每一頁執行：
        │     ├─ layout analysis → block（含 block_type / bbox / html）
        │     ├─ 遞迴解析 block.children 取得完整文字（_flatten_block）
        │     ├─ PyMuPDF 補建圖形（_supplement_figures，掃描 PDF 通常 0 補建）
        │     ├─ [layout_config] filter_ignored() 移除頁首等忽略區域
        │     ├─ 雙欄排序（sort_blocks，section_dividers 控制哪些 SectionHeader 為分節點）
        │     ├─ [layout_config] apply_roles() 設定 block role 欄位
        │     ├─ 圖片截取（_extract_figures，需 --figures 或 --word）
        │     └─ 圖片與題目關聯（_associate_figures）
        │
        └─ 回傳結構化資料（文字 + LaTeX + bbox + role）
        │
        ▼
  main.py 將結果存成 extracted_data.json
        │
        └─ [--word] ExamExporter（exporter.py）
                    → LaTeX → OMML，圖片嵌入，題目分組
                    → 輸出 extracted_data.docx
```

---

## 二、檔案說明

### 專案分支說明

| 分支 | 用途 |
|------|------|
| `master` | 穩定版本，存放已驗證的第一階段 CLI 原型（PyMuPDF 文字層） |
| `ocr-experiment` | 第二階段開發分支：Marker 管線整合，正式可用 |

---

### `src/main.py` — 程式進入點

**功能：** 接收使用者輸入、呼叫提取器、儲存結果。

**CLI 參數：**

```bash
python src/main.py --input data/input/sample.pdf
python src/main.py --input data/input/sample.pdf --word
python src/main.py --input data/input/sample.pdf --run-dir data/output/runs/20260331_01
python src/main.py --json data/output/extracted_data.json --word
```

| 參數 | 說明 |
|------|------|
| `--input` | PDF 路徑（與 `--json` 二擇一） |
| `--json` | 直接指定已有 JSON，配合 `--word` 跳過 OCR |
| `--figures` | 開啟圖片截取，輸出 PNG 至 `figures/` 子目錄 |
| `--run-dir` | 測試場次根目錄；自動路由輸出至 `<run-dir>/<pdf檔名>/extracted_data.json` |
| `--doclayout` | 啟用 DocLayout-YOLO 補建 Figure（需安裝 `doclayout-yolo`，預設關閉） |
| `--word` | 輸出 Word 文件（`.docx`），自動開啟圖片截取 |
| `--output-word` | 指定 Word 輸出路徑（預設與 JSON 同目錄，副檔名改為 `.docx`） |
| `--layout-config` | 版型配置 YAML 路徑（e.g. `layout_configs/NA114.yaml`）；修正排序邏輯並自動標注 role |

---

### `src/extractor.py` — 核心提取邏輯

**第二階段重寫完成（2026-03-30）**，以 Marker PdfConverter 管線取代舊有 `get_text("blocks")` 邏輯。

**核心方法：**

| 方法 | 說明 |
|------|------|
| `_get_model_dict()` | 延遲載入 Marker 模型，避免 import 時佔用記憶體 |
| `_flatten_block(block)` | 遞迴展開 `ListGroup → ListItem`，過濾 PageHeader/PageFooter |
| `_html_to_text(html)` | inline `<math>` 轉 `$...$`，block `<math>` 轉 `$$...$$`，移除其他 HTML 標籤 |
| `_supplement_figures(flat_blocks, page)` | 整合三個來源補建未偵測圖形（見下方說明） |
| `_supplement_figures_doclayout(page, page_area, existing_rects)` | DocLayout-YOLO ML 補建（需 `use_doclayout=True`） |
| `_extract_figures(flat_blocks, page, page_index)` | 以 Figure bbox + 8pt padding 呼叫 `page.get_pixmap(clip=)` 截圖（排序後執行，clamp 至頁面邊界） |
| `_associate_figures(blocks)` | 為每個 Figure 找最近題目；前一個為結構性 block 則改取後一個 |
| `_is_covered_by(rect, existing_rects)` | 判斷矩形是否已被現有 Figure 覆蓋（覆蓋率 ≥ 50%） |

**`_supplement_figures()` — 三個補建來源：**

| 來源 | 方法 | 對掃描 PDF | source 欄位 |
|------|------|-----------|------------|
| `pymupdf_img` | `page.get_images()` 取嵌入點陣圖 | ❌ 只有全頁底圖，過濾後結果為 0 | `"pymupdf_img"` |
| `pymupdf_draw` | `page.get_drawings()` 取向量路徑外框 | ❌ 掃描 PDF 無向量路徑，回傳空列表 | `"pymupdf_draw"` |
| `doclayout` | DocLayout-YOLO 模型推理 | ✅ 可偵測圖形區域 | `"doclayout"` |

- 來源一、二保留（對數位原生 PDF 有效），掃描考卷輸出 0 補建屬預期行為
- 來源三（DocLayout-YOLO）需傳入 `use_doclayout=True` 才啟用，模型採 lazy loading

**DocLayout-YOLO 技術細節：**
- 套件：`doclayout-yolo`（Ultralytics YOLOv10 架構，DocStructBench 訓練集）
- 模型：`juliozhao/DocLayout-YOLO-DocStructBench`（首次執行自動下載 ~100 MB）
- 信心度閾值：`conf=0.3`（低門檻，配合 `_is_covered_by()` 去重）
- 偵測標籤：只取 `"figure"` / `"picture"`（大小寫無關），其他標籤略過
- 座標轉換：1x fitz 渲染 → pixel bbox × (page.rect / pix.size) → PDF 座標

**輸出格式（每一頁）：**

```json
{
  "page": 1,
  "blocks": [
    {
      "block_type": "ListItem",
      "bbox": [x0, y0, x1, y1],
      "content": "( )1. 下列何者...",
      "image_path": null,
      "role": null
    },
    {
      "block_type": "Figure",
      "bbox": [x0, y0, x1, y1],
      "content": null,
      "image_path": "data/output/figures/figure_p1_0.png",
      "source": "doclayout",
      "related_block_index": 1,
      "related_content": "( )1.下圖是一個數學遊戲...",
      "role": null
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
| `image_path` | — | ✅ | 相對於專案根目錄的 PNG 路徑；未開啟截圖時為 `null` |
| `source` | — | ✅ | `"marker"`、`"pymupdf_img"`、`"pymupdf_draw"`、`"doclayout"` |
| `related_block_index` | — | ✅ | 關聯題目在同頁 `blocks` 陣列中的索引 |
| `related_content` | — | ✅ | 關聯題目 `content` 前 60 字（供快速人工核查） |
| `role` | ✅ | ✅ | Phase 4 AI 填入的語意角色（現為 `null`，見下方說明） |

**`role` 欄位預定值（Phase 4 填入）：**

| 值 | 意義 |
|----|------|
| `"question_stem"` | 題幹（含題號） |
| `"option"` | 選項（A/B/C/D） |
| `"section"` | 章節標題 |
| `"decoration"` | 裝飾文字（年班號、評分說明等） |
| `"figure"` | 圖片 |
| `"equation"` | 獨立公式 |
| `null` | 未分類（預設值） |

**已知 Marker OCR 限制（非 extractor.py 問題）：**

| 問題 | 說明 |
|------|------|
| 選項文字偶有遺漏 | 緊密版面區塊的辨識失準，原始 `block.html` 就已缺漏 |
| 簡單方程式無 LaTeX | MFD 只標記有分數/根號結構的公式，線性方程式不在偵測範圍 |
| 有外框區塊塌縮為 Form | 選擇題外加框線 → 整區被判為單一 Form block（sample2/4） |
| 小型幾何圖未偵測 | 寬高 < ~120pt 的圖形低於 Marker 偵測門檻（sample5） |

**已修正（第三階段）：**

- `_html_to_text()` 表格數字歧義：`</td>` → `' | '`，`</tr>` → `'\n'`，數字不再黏連。

---

### `src/visualizer.py` — 排版偵錯視覺化工具

**第二階段更新（2026-03-30）**：從 `extracted_data.json` 讀取 Marker OCR 結果，不重跑 Marker（避免 ~8 分鐘等待）。

**使用方式：**

```bash
# 指定 PDF 與 JSON（手動路徑）
python src/visualizer.py --input data/input/sample.pdf --json data/output/extracted_data.json

# 使用 run-dir（自動路由）
python src/visualizer.py --input data/input/sample3.pdf --run-dir data/output/runs/20260331_01
```

**視覺化色碼：**

| 顏色 | block_type | 說明 |
|------|-----------|------|
| 紅 | ListItem | — |
| 綠 | SectionHeader | — |
| 橙 | Figure | Marker 原生偵測 |
| 粉紅 | Figure (source=pymupdf_img) | PyMuPDF get_images 補建 |
| 黃綠 | Figure (source=pymupdf_draw) | PyMuPDF get_drawings 補建 |
| 青 | Figure (source=doclayout) | DocLayout-YOLO 補建 |
| 藍 | Table | — |
| 紫 | Equation | — |
| 棕 | Text | — |
| 灰 | Form | — |

---

### `src/utils.py` — 雙欄排序工具

**功能：** 解決台灣考卷雙欄排版問題。直接讀取 PDF 文字流，左欄第一行會和右欄第一行交錯，閱讀順序會錯亂。此函式將區塊重新分類排序。

**函式簽名：**

```python
sort_blocks(blocks, mid_line, section_dividers=None)
```

**`section_dividers` 參數：**

| 值 | 行為 |
|----|------|
| `None`（預設） | 所有 `SectionHeader` block 都升為 full_width 分節點（向後相容） |
| `set()`（空集合） | 沒有 SectionHeader 作為分節點；僅幾何跨欄 block 才升為 full_width |
| `{"一、選擇題", ...}` | 只有 content 完全匹配集合內字串的 SectionHeader 才升為 full_width |

**排序邏輯：**

```
頁面所有區塊
     │
     ├─ 幾何跨欄（x0 < mid-10 且 x1 > mid+10）？→ full_width
     ├─ block_type == SectionHeader 且符合 section_dividers 規則？→ full_width
     ├─ 在中線左側（x1 ≤ mid+10）？→ left_col
     └─ 其他？→ right_col

以 full_width 區塊的 Y 座標作為分節點，將頁面切成多個區段：
每個區段 = [full_width 標題] → 左欄（按Y軸）→ 右欄（按Y軸）
```

**設計演進（2026-04-01）：**
- 初版：SectionHeader 無條件升為 full_width
- B+A 修正：同上（所有 SectionHeader = full_width），解決章節標題夾在題目中間的問題
- 版型配置修正：改為 `section_dividers` 控制，避免「右欄 SectionHeader 切斷左欄題目」regression。
  NA114 範例：`三、計算題`（y=362，右欄）若成為分節點，會把左欄 Q5-Q8（y=463..828）推到計算題後面；使用空 `section_dividers` 後，自然左欄 → 右欄的順序即正確。

**視覺化範例：**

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

### `src/layout_config.py` — 版型配置解析器

**第三階段新增（2026-04-01）**：解析人工編寫的版型 YAML，提供排序控制與 role 標注。

**類別：** `LayoutConfig(config_path)`

| 屬性 / 方法 | 說明 |
|------------|------|
| `section_dividers` → `set` | 作為 `sort_blocks` full_width 分節點的 content 字串集合 |
| `ignore_y_max` → `float \| None` | 頁首忽略區域的 Y 上限（`y0 < y_max` 的 block 過濾掉） |
| `filter_ignored(flat_blocks)` | 移除頁首等忽略區域的 block（以 bbox[1] 判斷） |
| `apply_roles(blocks)` | 依 config 規則設定 `role` 欄位（`"section"` / `"decoration"`），不覆蓋已有值 |

**`apply_roles()` 規則：**

| block_type | 條件 | 設定 role |
|-----------|------|----------|
| `SectionHeader` | 任何 SectionHeader | `"section"` |
| `Text` / `ListItem` | content 匹配 `subsection_pattern` regex | `"section"` |
| `Text` / `ListItem` | content 含任一 `decoration_patterns` 字串 | `"decoration"` |
| `Form` | content 含任一 `decoration_patterns` 字串 | `"decoration"` |

**依賴：** `pyyaml`（`pip install pyyaml`）

**版型 YAML 格式（`layout_configs/NA114.yaml` 範例）：**

```yaml
version: "NA114"
layout:
  type: "dual_column"
ignore_regions:
  - name: "page_header"
    y_max: 80
section_dividers: []          # NA114 無跨欄 SectionHeader 需要作為分節點
decoration_patterns:
  - "年___班"
  - "答對題數"
subsection_pattern: "^\\d+-\\d+"   # 匹配 "1-1 二元一次方程式"
```

---

### `src/exporter.py` — Word 輸出模組

**第三階段新增（2026-04-01）**：將 `extracted_data.json` 轉為 `.docx` Word 文件。

**核心方法：**

| 方法 | 說明 |
|------|------|
| `export()` | 主入口，載入 JSON → 設定文件 → 逐頁渲染 → 存檔 |
| `_group_into_question_units(blocks)` | 依題幹 regex 將 blocks 分組，保持整題在同頁 |
| `_add_text_paragraph(doc, content, keep_next)` | 解析 `$...$` / `$$...$$`，文字 run + OMML 公式交替輸出 |
| `_latex_to_omml(latex)` | LaTeX → MathML（latex2mathml）→ OMML（MML2OMML.XSL） |
| `_add_figure(doc, block, keep_next)` | 依 bbox pt 比例縮放插入圖片，最大寬度 240pt（≈8.5cm） |
| `_add_section_header(doc, content)` | Heading 2 樣式，段前 12pt 空間 |
| `_add_form(doc, block, keep_next)` | 面積比 ≥ 25% 輸出 Form 塌縮警告，否則正常文字輸出 |

**依賴：**
- `python-docx`：Word 文件操作
- `latex2mathml`：LaTeX → MathML 轉換
- `lxml`：XSLT 處理（MML2OMML.XSL）
- `assets/MML2OMML.XSL`：Microsoft Office 官方 MathML→OMML XSLT（從 Office 安裝目錄取得）

**題目完整性保護（keep_with_next）：**
- 題幹偵測 regex：`^[（(）)\s]*\d+[\.\．]`（匹配 `( )1.`、`1.`、`（1）` 等）
- 每遇到新題幹 → 開啟新群組；SectionHeader → 單獨成組
- 群組內每個 block（除最後一個）設定 `keep_with_next = True`

---

### `experiments/ocr_*.py` — OCR 工具實驗腳本（歷史記錄）

四個腳本各自對應一種 OCR 工具，第一階段實驗完成後不再主動維護。結果詳見 `written_record/PROJECT_PROGRESS.md`。

| 腳本 | 工具 | 狀態 |
|------|------|------|
| `ocr_pymupdf4llm.py` | pymupdf4llm 1.27.2.2 | ✅ 實驗完成，不適合（無座標，繁簡混淆） |
| `ocr_paddleocr.py` | PaddleOCR 3.4.0 | ✅ 實驗完成，文字層良好但無 LaTeX |
| `ocr_marker.py` | Marker 1.10.2 | ✅ 實驗完成，**選定為主力工具** |
| `ocr_pix2text.py` | Pix2Text 1.1.6 | ✅ 實驗完成，公式品質低於 Marker |

---

## 三、使用的 Python 模組

### Marker（venv_marker / Python 3.11.9）

```python
from marker.converters.pdf import PdfConverter
from marker.models import create_model_dict

model_dict = create_model_dict()
converter = PdfConverter(artifact_dict=model_dict, renderer="marker.renderers.json.JSONRenderer")
rendered = converter(pdf_path)
# rendered.children → 頁面；page.children → block 列表
```

### PyMuPDF（import 名稱為 `fitz`）

| 功能 | 用法 |
|------|------|
| 開啟 PDF | `fitz.open("檔案.pdf")` |
| 取得頁面尺寸 | `page.rect.width / height` |
| 高解析度截圖 | `page.get_pixmap(matrix=fitz.Matrix(3,3))` |
| 指定區域截圖 | `page.get_pixmap(matrix=fitz.Matrix(3,3), clip=fitz.Rect(x0,y0,x1,y1))` |
| 取得嵌入圖片 | `page.get_images(full=True)` → `page.get_image_rects(xref)` |
| 取得向量路徑 | `page.get_drawings()` |

---

## 四、目前的限制

### 功能限制（待後續階段處理）

| 問題 | 狀態 | 解決方式 |
|------|------|---------|
| 無法讀取掃描文字 | ✅ 已解決（第二階段） | Marker PdfConverter OCR 管線 |
| 數學公式變成亂碼 | ✅ 已解決（第二階段） | Marker 輸出標準 LaTeX |
| 圖片尚未提取 | ✅ 已解決（第二階段） | Marker bbox → PyMuPDF `get_pixmap(clip=)` 截圖 |
| 文字與圖片未關聯 | ✅ 已解決（第二階段） | `_associate_figures()` 前後鄰近策略 |
| 有外框考卷 Form 塌縮 | ⚠️ 已知限制 | Marker/Surya 上游模型問題；待評估（OpenCV 預處理 / VLM 救援） |
| 圖形偵測漏判 | 🔄 改善中 | `--doclayout` 啟用 DocLayout-YOLO 補建（待測試驗證效果） |
| Table 純文字數字歧義 | ⚠️ 待第三階段處理 | `_html_to_text()` 改為保留 HTML 或插入分隔符 |
| 無法輸出 Word | ✅ 已解決（第三階段） | `src/exporter.py`，`--word` 參數 |
| 章節標題夾在題目中間 | ✅ 已解決（第三階段） | `sort_blocks` SectionHeader 強制 full_width |
| 右欄 SectionHeader 切斷左欄題目 | ✅ 已解決（第三階段） | `section_dividers` 參數 + 版型配置 YAML |
| 圖片裁切無留白 | ✅ 已解決（第三階段） | `_extract_figures()` 加 8pt padding，clamp 至頁面邊界 |

---

## 五、已知的程式碼問題

### ✅ 已修正

| 問題 | 修正方式 |
|------|---------|
| `extractor.py` 相對引入衝突導致 `ImportError` | 改為 `from utils import sort_blocks`（絕對引入） |
| `full_width` 區塊全部排最前，頁面中段標題位置錯亂 | 以 Y 座標切分區段，每段依序輸出左欄 → 右欄 |
| `is_left_column()` 死碼 | 已刪除 |
| `visualizer.py` 路徑基準錯誤 | 改用 `BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))` |
| 缺少 `.gitignore`，虛擬環境被 git 追蹤 | 建立 `.gitignore`，排除 `venv_*/`、`data/output/`、`__pycache__/` |
| 批次測試各樣本共用同一 JSON 導致資料競爭 | 改用 `--run-dir`，為每份樣本建立獨立輸出目錄 |
| `image_path` 輸出絕對路徑 | `ExamExtractor` 加入 `image_path_base` 參數，使用 `os.path.relpath()` |

> **學習筆記：** 建立專案的第一步應先建立 `.gitignore`，尤其是有虛擬環境的 Python 專案。判斷標準：**「能重新產生的東西不入版控」**。
