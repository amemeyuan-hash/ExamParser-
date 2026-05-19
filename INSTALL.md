# ExamParser — 安裝說明

> 目標平台：**Windows 10/11**（64-bit）  
> Python 版本：**3.11.x**（Marker OCR 與 surya-ocr 不相容 Python 3.12+）

---

## 1. 基礎環境

### 1-1. 安裝 Python 3.11

從 [python.org/downloads](https://www.python.org/downloads/release/python-3119/) 下載 Python 3.11.9 安裝包。

安裝時勾選：
- ☑ Add python.exe to PATH
- ☑ Install for all users（選用）

確認版本：

```powershell
C:\Python311\python.exe --version
# Python 3.11.9
```

### 1-2. GPU 驅動（Marker OCR 加速，可選）

| 需求 | 說明 |
|------|------|
| NVIDIA GPU | GTX 1060 以上 |
| CUDA 11.8+ | [下載](https://developer.nvidia.com/cuda-downloads) |
| PyTorch（GPU 版）| 見下方 Step 2 說明 |

> 若無 GPU，Marker 仍可以 CPU 模式執行，但每頁耗時約 30 秒（GPU 模式約 3-5 秒）。

---

## 2. 建立 Python 虛擬環境

```powershell
# 在專案根目錄執行
C:\Python311\python.exe -m venv venv_marker

# 啟動環境
.\venv_marker\Scripts\Activate.ps1

# 安裝依賴
pip install -r requirements_marker.txt
```

> **GPU 版 PyTorch（選做）**：如需 GPU 加速，先單獨安裝 torch before requirements：
> ```powershell
> pip install torch torchvision --index-url https://download.pytorch.org/whl/cu118
> pip install -r requirements_marker.txt
> ```

---

## 3. 設定 API Key（必要，使用 AI 功能時）

本工具使用 **Anthropic Claude API** 進行 OCR 校正（`--correct`、`--math-fix`、`--classify`、`--verify`）。

### 取得 API Key

1. 前往 [console.anthropic.com](https://console.anthropic.com)
2. 登入後至「API Keys」建立新的 Key

### 設定環境變數（Windows）

**方法 A：系統設定（永久，推薦）**

1. 開始功能表搜尋「環境變數」→「編輯系統環境變數」
2. 點選「環境變數」→「新增」（User variables）
3. 變數名稱：`ANTHROPIC_API_KEY`  
   變數值：`sk-ant-api03-...`（貼上你的 Key）
4. 確定後重新開啟 PowerShell / CMD

**方法 B：PowerShell 臨時設定（本次 session 有效）**

```powershell
$env:ANTHROPIC_API_KEY = "sk-ant-api03-..."
```

**確認設定成功：**

```powershell
echo $env:ANTHROPIC_API_KEY
# 應顯示 sk-ant-... 開頭的字串
```

---

## 4. 確認安裝完整性

```powershell
.\venv_marker\Scripts\Activate.ps1
python -c "import marker, fitz, anthropic, docx; print('OK')"
# 應印出 OK
```

---

## 5. 初始化資料庫

```powershell
.\venv_marker\Scripts\Activate.ps1
python src/db_init.py
# 建立 data/database/exam_test.db
```

---

## 6. 啟動 GUI

```powershell
.\venv_marker\Scripts\Activate.ps1

# 入庫（OCR + 分類 + 入庫）
python src/db_importer_gui.py

# 人工審核
python src/review_tool.py

# 出庫（匯出 Word）
python src/db_exporter_gui.py
```

---

## 7. 驗收安裝（煙霧測試）

```powershell
.\venv_marker\Scripts\Activate.ps1
python tests/smoke_test.py --format na114
# 應印出 [PASS] NA114（雙欄選擇）
```

---

## 常見問題

| 問題 | 解決方法 |
|------|---------|
| `ModuleNotFoundError: No module named 'fitz'` | 未啟動 venv_marker，執行 `.\venv_marker\Scripts\Activate.ps1` |
| `EnvironmentError: ANTHROPIC_API_KEY 未設定` | 見 Step 3，使用系統環境變數方法 A |
| GPU 冷啟動（首頁 Layout 辨識約 2-3 分鐘）| 正常現象，後續頁面速度正常 |
| `OperationalError: no such table` | 未初始化資料庫，執行 `python src/db_init.py` |
| PowerShell 執行原則錯誤 | 執行 `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` |
