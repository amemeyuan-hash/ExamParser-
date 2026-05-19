# ExamParser — 使用者操作手冊

> 版本：Phase 8（2026-05-03）  
> 適用對象：需要將掃描版考卷 PDF 解析入庫並匯出 Word 的使用者

---

## 整體工作流程

```
PDF 考卷
   │
   ▼
【入庫 GUI】db_importer_gui.py
   ├─ OCR 辨識（Marker）
   ├─ AI 角色分類 / OCR 校正 / 數學公式修復
   └─ 寫入 SQLite 題庫
   │
   ▼
【審核 GUI】review_tool.py
   ├─ 依信心度排序顯示低品質題目
   ├─ 對照截圖人工校正 stem_text / 選項
   └─ 設定 review_status = 2（已審核）
   │
   ▼
【出庫 GUI】db_exporter_gui.py
   ├─ 篩選版本 / 題型 / 題號範圍
   └─ 匯出 Word (.docx)
```

---

## 一、入庫 GUI（db_importer_gui.py）

### 啟動

```powershell
.\venv_marker\Scripts\Activate.ps1
python src/db_importer_gui.py
```

### 主要欄位說明

| 欄位 | 說明 |
|------|------|
| PDF 路徑 | 待解析的考卷 PDF 路徑，點「瀏覽」選取 |
| 版型配置 | 自動依 PDF 檔名推測（NA114 / CAP 等）；可手動選擇 |
| 場次目錄 | 輸出的根目錄，建議用 `data/output/runs/`；子目錄自動命名 |
| 資料庫路徑 | SQLite 檔案（預設 `data/database/exam_test.db`）|
| API Key | 使用 AI 功能時必填；支援直接輸入或從環境變數讀取 |

### 管線旗標說明

| 旗標 | 功能 | 是否需要 API |
|------|------|------------|
| `--rescue-forms` | 修復 HA114/M 版型的折疊選項塊 | 是 |
| `--classify` | AI 角色分類（題幹/選項/裝飾）| 是 |
| `--verify` | OCR 品質稽核，標記可疑 block | 是 |
| `--correct` | Vision API 校正已標記 block | 是 |
| `--math-fix` | 數學公式精準修復（分式/上標/聯立方程）| 是 |
| `--group` | 規則聚合：blocks → 題目實體 | 否 |
| `--vision-rebuild` | 整頁 Vision 重建 + 交叉驗證 | 是 |

**建議最小組合：** `--classify --group`（不需 API，快速驗收格式）  
**完整組合：** `--classify --verify --correct --math-fix --group`

### 跳過 OCR

勾選「跳過 OCR」後，系統改用場次目錄內既有的 `extracted_data.json`，  
直接執行 Phase 4 以後的步驟（分類、校正、聚合）。適合：
- 已完成 OCR，只需重跑分類或校正的情況
- 在不同參數下快速重新聚合

### 執行流程

1. Stage 1：呼叫 `src/main.py` 執行 OCR + Phase 4 管線（彩色 Log 即時輸出）
2. Stage 2：呼叫 `src/db_importer.py` 將 `question_entities.json` 寫入 SQLite

### 常見問題

| 現象 | 原因與解決 |
|------|-----------|
| 首頁等待 2–3 分鐘 | GPU 冷啟動，屬正常現象 |
| `ANTHROPIC_API_KEY 未設定` 警告 | 勾選了 AI 旗標但未輸入 API Key |
| Stage 1 失敗（exit=1） | 查看 Log 末端錯誤；多為路徑不存在或版型設定錯誤 |
| `no such table` | 未初始化 DB，執行 `python src/db_init.py` |

---

## 二、審核 GUI（review_tool.py）

### 啟動

```powershell
.\venv_marker\Scripts\Activate.ps1
python src/review_tool.py
```

### 介面說明

- **左側**：題目截圖（PDF 原圖裁切）
- **右側上**：`raw_stem_text`（唯讀，OCR 原始輸出）
- **右側中**：`stem_text`（可編輯，AI 校正後版本）
- **右側下**：LaTeX 即時預覽（綠底，每次按鍵更新）
- **選項欄**：choice 題的 A/B/C/D 選項，各自可編輯

### 操作步驟

1. 選擇資料庫（或使用預設路徑自動載入）
2. 系統依 **review_priority 由高至低** 顯示（信心度最低的先審）
3. 對照截圖確認 `stem_text` 是否正確
4. 如有錯誤，直接在可編輯框修改
5. 點「確認」→ 寫回 DB，`review_status` 設為 2（已審核）
6. 自動跳至下一題

### 特殊題型：題組（非選擇題）

對含子題的父題，介面下方會出現子題群組面板：
- 各子題各自有獨立可編輯框
- 按「確認」一次寫回全部子題

### 截圖生成

- 系統自動嘗試從 PDF + bbox 裁切截圖
- 若截圖不可用，可按「生成截圖」手動觸發
- 需設定「PDF 目錄」欄位（含原始 PDF 的資料夾）

---

## 三、出庫 GUI（db_exporter_gui.py）

### 啟動

```powershell
.\venv_marker\Scripts\Activate.ps1
python src/db_exporter_gui.py
```

### 操作步驟

1. 「瀏覽」選取 SQLite 資料庫 → 「載入」
2. 在 Listbox 選取目標試卷（可複選）
3. 設定篩選條件：
   - **題型**：choice（選擇題）/ open（非選擇題）/ 全部
   - **題號範圍**：起訖題號（留空代表全部）
4. 「載入題目」→ 逐題瀏覽，勾選要匯出的題目
5. 「全選 / 全取消」快速操作
6. 「匯出 Word」→ 選擇儲存路徑 → 生成 `.docx`

### Word 輸出格式

- 選擇題：`1. [題幹]\n(A) ... (B) ... (C) ... (D) ...`
- 非選擇題：父題題幹 + 縮排子題
- LaTeX 轉換為 OMML 數學格式（Microsoft Word 可直接顯示）

---

## 四、CLI 進階使用（src/main.py）

不使用 GUI 時，可直接呼叫 CLI：

```powershell
.\venv_marker\Scripts\Activate.ps1

# 完整管線（OCR + 分類 + 數學修復 + 聚合）
python src/main.py \
  --input "data/input/會考題本/112S_Math.pdf" \
  --run-dir "data/output/runs/20260503_01" \
  --layout-config "layout_configs/CAP.yaml" \
  --classify --correct --math-fix --group

# 跳過 OCR（使用既有 JSON）
python src/main.py \
  --json "data/output/runs/20260503_01/112S_Math/extracted_data.json" \
  --input "data/input/會考題本/112S_Math.pdf" \
  --layout-config "layout_configs/CAP.yaml" \
  --math-fix --group

# 入庫
python src/db_importer.py \
  --json "data/output/runs/20260503_01/112S_Math/question_entities.json" \
  --db "data/database/exam_test.db" \
  --source-file "112S_Math.pdf" \
  --source-version "CAP" \
  --run-dir "20260503_01"
```

### 所有可用旗標

```
--input <pdf>           原始 PDF
--json <json>           跳過 OCR，使用既有 extracted_data.json
--run-dir <dir>         輸出根目錄
--layout-config <yaml>  版型配置（NA114.yaml / CAP.yaml）
--figures               截取 Figure 圖片
--word                  輸出 Word
--rescue-forms          修復折疊選項（HA114/M 版型）
--classify              AI 角色分類
--verify                OCR 品質稽核
--correct               Vision API 校正
--math-fix              數學公式修復
--group                 聚合成題目實體
--vision-rebuild        整頁 Vision 重建 + 交叉驗證
```

---

## 五、版型對應表

| 版型代碼 | 說明 | Layout Config | 建議旗標 |
|---------|------|---------------|---------|
| NA114 | 雙欄選擇題（一般校考）| `NA114.yaml` | `--classify --group` |
| CAP | 單欄會考題本 | `CAP.yaml` | `--classify --correct --math-fix --group` |
| HA114 | 外框選擇題（Form 結構）| 無（自動處理）| `--rescue-forms --classify --group` |
| KA114 | 單欄選擇題 | 無 | `--classify --group` |
