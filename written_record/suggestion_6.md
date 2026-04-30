# Phase 7 入庫 GUI — 待修正問題清單（2026-04-29）

## 問題一：缺少 API Key 輸入框

**現象：**
`--classify`、`--correct`、`--vision-rebuild` 等旗標需要 `ANTHROPIC_API_KEY` 環境變數，
但目前 GUI 沒有提供輸入介面，使用者必須預先在系統環境變數或 `.env` 設定，
否則勾選上述旗標後子行程執行會靜默失敗（API error）。

**影響範圍：** `flag_classify`、`flag_correct`、`flag_vision` 三個旗標。

**計畫解法：**
- 在「入庫設定」區下方新增「API 設定」Collapsible Frame（展開/摺疊）
- 內含 `ANTHROPIC_API_KEY` Entry（`show="*"` 遮蔽明文）
- 執行前將 key 注入子行程環境：
  ```python
  env = os.environ.copy()
  if api_key:
      env["ANTHROPIC_API_KEY"] = api_key
  subprocess.Popen(cmd, ..., env=env)
  ```
- 「複製已有環境變數」按鈕：若系統已設定則自動填入（`os.environ.get("ANTHROPIC_API_KEY", "")`）
- Key 不持久化（不寫入設定檔），僅存於 `tk.StringVar`，視窗關閉即消失

---

## 問題二：執行錯誤無持久化日誌

**現象：**
進度 Log 僅顯示於 ScrolledText widget，視窗關閉或重新執行即消失。
若 Stage 1 OCR 在中途崩潰（如 GPU OOM、模型載入失敗），只能在視窗打開期間檢查，
無法事後回溯。

**影響範圍：** 所有執行階段的 stderr / stdout。

**計畫解法：**
- 每次點「開始執行」自動建立 Log 檔案：
  ```
  data/output/logs/importer_YYYYMMDD_HHMMSS.log
  ```
- `_run_subprocess()` 同步寫入 log 檔（`open(log_path, "a", encoding="utf-8")`）
- 底部狀態列顯示「日誌已儲存至 ...」，完成後可點擊開啟資料夾
- 選用：「開啟日誌目錄」按鈕（`os.startfile(log_dir)` on Windows）

---

## 問題三：進度 Log 可讀性差（tqdm 亂碼 + ANSI 問題）

**現象：**
```
Recognizing Text:  88%|▉▉▉▉▉▉▉▉▊ | 14/16 [01:41<00:16,  8.44s/it]
```
實際顯示為：
```
Recognizing Text:  88%|▒i▒i▒i▒i▒i▒i▒i▒i▒o | 14/16 [01:41<00:16,  8.44s/it]
```

**根因分析：**
1. **tqdm 進度條使用 `\r`（carriage return）**：每次更新覆寫同一行，
   但 ScrolledText 將 `\r` 當作換行符，導致每個更新都成為新一行。
2. **tqdm 的 Unicode block 字元**（`█`、`▉`、`▊` 等）在部分 Windows 終端字型下
   以特定位元組序列輸出（CP950 或 Windows-1252），`utf-8` 解碼產生亂碼。
3. **subprocess encoding 邊界**：`Popen(text=True, encoding="utf-8", errors="replace")`
   已設定 replace 模式，但 tqdm 在 Windows 上可能強制使用系統 codepage（950）輸出。

**計畫解法（三選一或組合）：**

### A. 環境變數強制 tqdm 純 ASCII
在子行程環境中設定：
```python
env["PYTHONIOENCODING"] = "utf-8"
env["TQDM_ASCII"] = "1"          # tqdm 改用 ASCII 字元 (#) 替代 Unicode block
env["TERM"] = "dumb"             # 關閉 ANSI 顏色控制碼
```
效果：`Recognizing Text:  88%|########  | 14/16 [01:41<00:16, 8.44s/it]`

### B. Log 過濾：tqdm 行只顯示最後一次（摺疊進度條）
在 `_run_subprocess()` 的讀行迴圈中偵測 tqdm 特徵，
只在「完成」（100%）時輸出一行摘要，其餘覆寫同一 Log 行。
```python
_TQDM_RE = re.compile(r'(\w.*?):\s+(\d+)%\|.*\|\s*(\d+)/(\d+)')
# 偵測到 tqdm 行 → 更新最後一行而非 insert，100% 才換行
```
效果：Log 中只看到「Recognizing Text: 100% | 17/17 [01:52]」

### C. 將 tqdm 輸出過濾後彙整為單行狀態列（最乾淨）
tqdm 行直接導向狀態列（`_status_var`），不寫入 Log，
只保留非 tqdm 的 print 輸出進 Log。

**已採用：PYTHONIOENCODING + B 組合（2026-04-29 修正）**

> ⚠️ **`TQDM_ASCII` 陷阱**：`TQDM_ASCII="1"` 在 tqdm 部分版本中被當成 charset 字串而非布林值，
> `nsyms = len("1") - 1 = 0` 導致 `ZeroDivisionError`（`divmod(..., 0)`）。
> 已移除此環境變數；以 `PYTHONIOENCODING=utf-8` + `TERM=dumb` 取代。

- `PYTHONIOENCODING=utf-8`：根治亂碼（子行程 I/O 強制 UTF-8，Unicode block 字元正確傳輸）
- `TERM=dumb`：關閉 ANSI 顏色控制碼
- B（tqdm 行摺疊）：解決 Log 洪水問題

---

## 優先順序

| 優先 | 問題 | 理由 |
|------|------|------|
| P1 | 問題三（tqdm 亂碼） | 每次執行都有，嚴重影響 Log 可讀性 |
| P2 | 問題一（API Key 輸入） | 功能缺失，勾選 AI 旗標時必要 |
| P3 | 問題二（持久化日誌） | 增強可靠性，OCR 需 8 分鐘，崩潰後無法回溯 |
