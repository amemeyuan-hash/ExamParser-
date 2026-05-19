# ExamParser — 台灣數學考卷 PDF 解析工具

![Python](https://img.shields.io/badge/Python-3.11-blue)
![License](https://img.shields.io/badge/License-GPL--3.0-green)
![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11-lightgrey)

將台灣掃描版數學考卷（PDF）自動化解析，提取繁體中文、LaTeX 數學公式及幾何圖形，建立結構化 SQLite 題庫，並提供完整的圖形化審核與出庫流程。

---

## 專案簡介

台灣考卷普遍採用掃描版 PDF，傳統工具無法正確處理雙欄排版、數學公式與幾何圖形。本工具以 **Marker OCR** 為骨幹，整合 **Claude Vision API** 進行 AI 自動修正，最終輸出可供人工審閱的結構化題庫。

**核心技術：**
- **Marker 1.10.2** — 唯一同時輸出繁體中文 + LaTeX + bbox 的 OCR 引擎
- **Claude Vision API** — 自動修正 OCR 缺字、補全數學公式、多源交叉驗證
- **SQLite + tkinter** — 單機零依賴的題庫管理與圖形介面

---

## 功能特色

### 三套圖形化工具

| 工具 | 檔案 | 功能 |
|------|------|------|
| 入庫 GUI | `src/db_importer_gui.py` | PDF 選擇、版型自動偵測、8 個管線旗標、背景執行、彩色 Log |
| 人工審核 | `src/review_tool.py` | 題目截圖、LaTeX 即時預覽、答案鍵標記、AI 修正建議 diff |
| 出庫 GUI | `src/db_exporter_gui.py` | 篩選題目、LaTeX→Unicode 預覽、匯出 Word |

另有 `src/db_manager_gui.py`（資料庫批次管理：分組、刪除、統計）。

### 管線旗標（`src/main.py`）

| 旗標 | 說明 | 需要 API |
|------|------|---------|
| `--rescue-forms` | 外框選擇題塌縮補救（HA114/M 版型） | Vision |
| `--classify` | AI role 分類（題幹/選項/標題/裝飾） | ✓ |
| `--verify` | OCR 品質審查，偵測缺字/截斷/LaTeX 殘缺 | ✓ |
| `--correct` | Claude Vision 自動修正 OCR 問題 block | ✓ |
| `--math-fix` | 數學公式精準修復（補全分數/指數等） | ✓ |
| `--group` | 規則引擎聚合題目實體（**入庫前提**） | — |
| `--vision-rebuild` | 整頁 Vision 重建 + 多源交叉仲裁 | ✓ |
| `--second-verify` | 整題截圖二次驗證（低信心度題目補強） | ✓ |

### 答案鍵語意驗證（`src/answer_verifier.py`）

對已標記正確答案的選擇題，執行三層驗證：
1. 規則層（零 API）：標籤完整性、選項空白檢查
2. 啟發式篩選（零 API）：嫌疑文字 pattern（孤立數字、斷裂分數等）
3. AI 批次驗證：從題目邏輯反推選項完整性，輸出修正建議

---

## 系統截圖

> 截圖即將補充至 `docs/screenshots/`

---

## 安裝與環境

**系統需求：**

| 項目 | 需求 |
|------|------|
| 作業系統 | Windows 10 / 11（64 位元） |
| Python | 3.11.x（Marker 需求） |
| GPU | 選用（NVIDIA，無 GPU 可用 CPU 模式，速度約 8 分鐘/份） |
| API Key | Anthropic API Key（僅 AI 旗標需要） |

**快速安裝（5 步）：**

```powershell
# 1. 建立虛擬環境
python -m venv venv_marker

# 2. 安裝套件
.\venv_marker\Scripts\Activate.ps1
pip install -r requirements_marker.txt

# 3. 設定 API Key（使用 AI 旗標時需要）
$env:ANTHROPIC_API_KEY = "sk-ant-..."

# 4. 初始化資料庫
python src/db_init.py

# 5. 執行煙霧測試驗收
python tests/smoke_test.py --all
```

詳細步驟與常見問題請見 [INSTALL.md](INSTALL.md)。

---

## 快速上手

### 步驟一：入庫（OCR → 解析 → 存入 SQLite）

```powershell
# 啟動入庫 GUI
python src/db_importer_gui.py
```

選擇 PDF → 勾選版型 → 勾選管線旗標（建議至少勾選 `--classify --group`）→ 開始執行。

或使用 CLI：

```powershell
python src/main.py \
  --input data/input/sample.pdf \
  --layout-config layout_configs/NA114.yaml \
  --classify --verify --correct --math-fix --group
```

### 步驟二：人工審核

```powershell
python src/review_tool.py
```

依 AI 信心度排序顯示待審題目，比對截圖與 OCR 文字，確認或修正後寫回資料庫。

### 步驟三：出庫（匯出 Word）

```powershell
python src/db_exporter_gui.py
```

篩選題目 → 預覽 → 匯出為 `.docx`，數學公式以 Unicode 顯示，幾何圖片自動嵌入。

---

## 支援的考卷版型

| 版型代號 | 對應 YAML | 特徵 |
|---------|----------|------|
| NA114 | `layout_configs/NA114.yaml` | 雙欄、無外框選擇題，適用於北部多校試卷 |
| HA114 | 無需 YAML | 雙欄、**有外框**選擇題，需 `--rescue-forms` |
| CAP | `layout_configs/CAP.yaml` | 單欄、題組式（引導文 + 子題），台灣國中會考格式 |
| M | 無需 YAML | 雙欄、有外框，需 `--rescue-forms` |

---

## 技術架構

```
掃描版 PDF
    │
    ▼
Marker OCR（繁中 + LaTeX + bbox）
    │
    ▼
Phase 4 管線（role 分類 → OCR 驗證 → Vision 修正 → 題目聚合 → 交叉仲裁）
    │
    ▼
SQLite 題庫（questions / options / assets / exam_sources）
    │
    ├── review_tool.py     人工審核 + 答案鍵標記
    ├── answer_verifier.py 答案鍵語意完整度驗證
    └── db_exporter_gui.py 出庫 Word
```

---

## 開發文件

| 文件 | 說明 |
|------|------|
| [written_record/PROJECT_PROGRESS.md](written_record/PROJECT_PROGRESS.md) | 完整開發歷程（Phase 1–9） |
| [written_record/CODEBASE_GUIDE.md](written_record/CODEBASE_GUIDE.md) | 程式碼架構與技術參考 |
| [written_record/TEST_REPORT.md](written_record/TEST_REPORT.md) | 多樣本測試結果（場次 #1–#10） |
| [INSTALL.md](INSTALL.md) | 完整安裝指南與常見問題 |
| [docs/user_guide.md](docs/user_guide.md) | GUI 操作手冊 |

---

## 授權

本專案採用 **GNU General Public License v3.0**（GPL-3.0）授權。

核心 OCR 套件 [Marker](https://github.com/VikParuchuri/marker) 採用 GPL-3.0 授權，本專案作為衍生作品依規定以相同授權發布。詳見 [LICENSE](LICENSE)。

---
---

# ExamParser — Taiwan Math Exam PDF Parser

![Python](https://img.shields.io/badge/Python-3.11-blue)
![License](https://img.shields.io/badge/License-GPL--3.0-green)
![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11-lightgrey)

Automatically parse scanned Taiwanese math exam PDFs, extract Traditional Chinese text, LaTeX formulas, and geometric figures into a structured SQLite database with full GUI tooling for review and export.

---

## Overview

Taiwanese exam papers are typically scanned PDFs with dual-column layouts, math formulas, and embedded figures that standard tools cannot handle. ExamParser uses **Marker OCR** as its backbone and integrates the **Claude Vision API** for AI-assisted correction, producing a structured question database ready for human review.

**Key capabilities:**
- Dual-column layout parsing with correct reading order
- LaTeX formula extraction and auto-correction
- Geometric figure detection and association
- AI-powered OCR quality verification and repair
- Multi-source cross-validation for low-confidence questions
- Three full-featured GUI tools (import / review / export)
- Answer key semantic verification (`answer_verifier.py`)

---

## Requirements

| Item | Requirement |
|------|-------------|
| OS | Windows 10 / 11 (64-bit) |
| Python | 3.11.x (required by Marker) |
| GPU | Optional (NVIDIA); CPU mode works but slower (~8 min/paper) |
| API Key | Anthropic API Key (only needed for AI pipeline flags) |

---

## Quick Start

```powershell
# Setup
python -m venv venv_marker
.\venv_marker\Scripts\Activate.ps1
pip install -r requirements_marker.txt
python src/db_init.py

# Import (OCR → parse → store)
python src/db_importer_gui.py

# Review (human verification with screenshots)
python src/review_tool.py

# Export (filter → preview → Word docx)
python src/db_exporter_gui.py
```

See [INSTALL.md](INSTALL.md) for detailed setup instructions.

---

## Supported Exam Layouts

| Layout | YAML Config | Description |
|--------|-------------|-------------|
| NA114 | `layout_configs/NA114.yaml` | Dual-column, no-border MCQ |
| HA114 | *(none needed)* | Dual-column, **bordered** MCQ — requires `--rescue-forms` |
| CAP | `layout_configs/CAP.yaml` | Single-column, grouped questions (Taiwan BCSE format) |
| M | *(none needed)* | Dual-column, bordered — requires `--rescue-forms` |

---

## License

This project is licensed under the **GNU General Public License v3.0** (GPL-3.0).

The core OCR dependency [Marker](https://github.com/VikParuchuri/marker) is GPL-3.0 licensed; as a derivative work, this project is distributed under the same license. See [LICENSE](LICENSE) for details.
