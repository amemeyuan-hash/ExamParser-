# src/db_importer_gui.py
# Phase 7：入庫視窗介面 — OCR 管線 + 題庫入庫
#
# 用法：
#   python src/db_importer_gui.py
#
# 依賴：Python 內建 tkinter；執行管線時呼叫 venv_marker/Scripts/python.exe

from __future__ import annotations

import os
import re
import subprocess
import sys
import threading
import tkinter as tk
from datetime import datetime
from tkinter import filedialog, messagebox, scrolledtext

_SRC_DIR      = os.path.dirname(os.path.abspath(__file__))
_PROJECT_ROOT = os.path.dirname(_SRC_DIR)

# ── 常數 ──────────────────────────────────────────────────────────────────────

DEFAULT_DB      = os.path.join(_PROJECT_ROOT, "data", "database", "exam_test.db")
DEFAULT_RUNDIR  = os.path.join(_PROJECT_ROOT, "data", "output", "runs")
DEFAULT_INPUT   = os.path.join(_PROJECT_ROOT, "data", "input")
LAYOUT_DIR      = os.path.join(_PROJECT_ROOT, "layout_configs")
MAIN_PY         = os.path.join(_SRC_DIR, "main.py")
IMPORTER_PY     = os.path.join(_SRC_DIR, "db_importer.py")

# venv_marker Python 執行檔（Windows 優先；找不到則 fallback 至目前 Python）
_VENV_PYTHON = os.path.join(_PROJECT_ROOT, "venv_marker", "Scripts", "python.exe")
PYTHON_EXE   = _VENV_PYTHON if os.path.exists(_VENV_PYTHON) else sys.executable

# 版型代號 → YAML 對應（不在此列者留空）
_LAYOUT_MAP: dict[str, str] = {
    "CAP":   os.path.join(LAYOUT_DIR, "CAP.yaml"),
    "NA114": os.path.join(LAYOUT_DIR, "NA114.yaml"),
}

# 從 PDF 檔名推測版型代號
_VERSION_HINTS: list[tuple[re.Pattern, str]] = [
    (re.compile(r'\d{3}P',  re.I), "CAP"),
    (re.compile(r'NA114',   re.I), "NA114"),
    (re.compile(r'HA114',   re.I), "HA114"),
    (re.compile(r'\(M\)',   re.I), "M"),
    (re.compile(r'KA114',   re.I), "KA114"),
]

_FONT_UI   = ("Microsoft JhengHei", 10)
_FONT_BOLD = ("Microsoft JhengHei", 10, "bold")
_FONT_MONO = ("Courier New",         9)

# ── 輔助函式 ──────────────────────────────────────────────────────────────────

def _guess_version(pdf_path: str) -> str:
    name = os.path.basename(pdf_path)
    for pattern, ver in _VERSION_HINTS:
        if pattern.search(name):
            return ver
    return ""


def _guess_layout(version: str) -> str:
    return _LAYOUT_MAP.get(version, "")


def _next_rundir() -> str:
    """產生 data/output/runs/YYYYMMDD_NN，NN 從 01 遞增至不衝突為止。"""
    today = datetime.now().strftime("%Y%m%d")
    for n in range(1, 100):
        path = os.path.join(DEFAULT_RUNDIR, f"{today}_{n:02d}")
        if not os.path.exists(path):
            return path
    return os.path.join(DEFAULT_RUNDIR, f"{today}_99")


# ── 主視窗 ────────────────────────────────────────────────────────────────────

class ImporterApp(tk.Tk):

    def __init__(self):
        super().__init__()
        self.title("ExamParser 入庫工具（Phase 7）")
        self.resizable(True, True)
        self.minsize(700, 620)

        # ── 狀態 ──
        self._proc: subprocess.Popen | None = None
        self._thread: threading.Thread | None = None
        self._running = False

        # ── StringVar ──
        self.pdf_var     = tk.StringVar()
        self.layout_var  = tk.StringVar()
        self.rundir_var  = tk.StringVar(value=_next_rundir())
        self.db_var      = tk.StringVar(value=DEFAULT_DB)
        self.version_var = tk.StringVar()
        self.note_var    = tk.StringVar()

        # ── BooleanVar（管線旗標）──
        self.flag_rescue    = tk.BooleanVar(value=False)
        self.flag_classify  = tk.BooleanVar(value=False)
        self.flag_verify    = tk.BooleanVar(value=False)
        self.flag_correct   = tk.BooleanVar(value=False)
        self.flag_group     = tk.BooleanVar(value=True)
        self.flag_vision    = tk.BooleanVar(value=False)
        self.flag_skip_ocr  = tk.BooleanVar(value=False)
        self.flag_test      = tk.BooleanVar(value=False)

        self._build_ui()

        # PDF 路徑變動時自動填版型 / 版本
        self.pdf_var.trace_add("write", self._on_pdf_changed)

    # ── UI 建構 ───────────────────────────────────────────────────────────────

    def _build_ui(self):
        pad = {"padx": 8, "pady": 4}

        # 輸入設定區
        frm_top = tk.LabelFrame(self, text=" 輸入設定 ", font=_FONT_BOLD, **pad)
        frm_top.pack(fill="x", padx=8, pady=(8, 0))
        self._build_paths(frm_top)

        # 管線旗標區
        frm_flags = tk.LabelFrame(self, text=" Phase 4 管線旗標 ", font=_FONT_BOLD, **pad)
        frm_flags.pack(fill="x", padx=8, pady=(6, 0))
        self._build_flags(frm_flags)

        # 入庫設定區
        frm_import = tk.LabelFrame(self, text=" 入庫設定 ", font=_FONT_BOLD, **pad)
        frm_import.pack(fill="x", padx=8, pady=(6, 0))
        self._build_import_settings(frm_import)

        # 進度 Log
        frm_log = tk.LabelFrame(self, text=" 進度 Log ", font=_FONT_BOLD, **pad)
        frm_log.pack(fill="both", expand=True, padx=8, pady=(6, 0))
        self._build_log(frm_log)

        # 底部按鈕列
        self._build_bottom()

    def _build_paths(self, parent):
        rows = [
            ("PDF 路徑",  self.pdf_var,    self._browse_pdf,    None),
            ("版型配置",  self.layout_var, self._browse_layout, self._auto_layout),
            ("場次目錄",  self.rundir_var, self._browse_rundir, self._auto_rundir),
            ("資料庫",    self.db_var,     self._browse_db,     None),
        ]
        for r, (label, var, browse_cmd, auto_cmd) in enumerate(rows):
            tk.Label(parent, text=label, font=_FONT_UI, width=8, anchor="e").grid(
                row=r, column=0, padx=(6, 2), pady=3, sticky="e")
            tk.Entry(parent, textvariable=var, font=_FONT_UI).grid(
                row=r, column=1, padx=2, pady=3, sticky="ew")
            tk.Button(parent, text="瀏覽", font=_FONT_UI, width=5,
                      command=browse_cmd).grid(row=r, column=2, padx=2, pady=3)
            if auto_cmd:
                tk.Button(parent, text="自動", font=_FONT_UI, width=5,
                          command=auto_cmd).grid(row=r, column=3, padx=(0, 6), pady=3)
            else:
                tk.Label(parent, width=5).grid(row=r, column=3, padx=(0, 6))
        parent.columnconfigure(1, weight=1)

    def _build_flags(self, parent):
        flags = [
            ("--rescue-forms",   self.flag_rescue,   "HA114/M 外框選擇題補救"),
            ("--classify",       self.flag_classify,  "AI role 分類（需 API key）"),
            ("--verify",         self.flag_verify,    "AI OCR 品質審查"),
            ("--correct",        self.flag_correct,   "Claude Vision 自動修正"),
            ("--group",          self.flag_group,     "規則聚合（必選，入庫前提）"),
            ("--vision-rebuild", self.flag_vision,    "多源交叉驗證（慢，需 API key）"),
        ]
        for i, (name, var, tip) in enumerate(flags):
            col = (i % 3) * 2
            row = i // 3
            cb = tk.Checkbutton(parent, text=name, variable=var, font=_FONT_UI)
            cb.grid(row=row, column=col, sticky="w", padx=(8, 0), pady=2)
            tk.Label(parent, text=f"─ {tip}", font=("Microsoft JhengHei", 9),
                     fg="#555555").grid(row=row, column=col + 1, sticky="w", padx=(0, 12))

        sep = tk.Frame(parent, height=1, bg="#cccccc")
        sep.grid(row=2, column=0, columnspan=6, sticky="ew", padx=8, pady=(4, 0))

        tk.Checkbutton(
            parent, text="跳過 OCR（沿用現有 extracted_data.json）",
            variable=self.flag_skip_ocr, font=_FONT_UI,
        ).grid(row=3, column=0, columnspan=6, sticky="w", padx=8, pady=(2, 4))

    def _build_import_settings(self, parent):
        tk.Label(parent, text="版型代號", font=_FONT_UI).grid(
            row=0, column=0, padx=(8, 2), pady=4, sticky="e")
        tk.Entry(parent, textvariable=self.version_var, font=_FONT_UI, width=10).grid(
            row=0, column=1, padx=2, pady=4, sticky="w")

        tk.Label(parent, text="備註", font=_FONT_UI).grid(
            row=0, column=2, padx=(16, 2), pady=4, sticky="e")
        tk.Entry(parent, textvariable=self.note_var, font=_FONT_UI, width=30).grid(
            row=0, column=3, padx=2, pady=4, sticky="ew")

        tk.Checkbutton(
            parent, text="標記為測試資料 (is_test=1)",
            variable=self.flag_test, font=_FONT_UI,
        ).grid(row=0, column=4, padx=(12, 8), pady=4, sticky="w")

        parent.columnconfigure(3, weight=1)

    def _build_log(self, parent):
        self._log_text = scrolledtext.ScrolledText(
            parent, font=_FONT_MONO, height=14,
            state="disabled", wrap="word",
            bg="#1e1e1e", fg="#d4d4d4",
            insertbackground="white",
        )
        self._log_text.pack(fill="both", expand=True, padx=4, pady=4)

        # 色彩標籤
        self._log_text.tag_config("ok",    foreground="#6db33f")
        self._log_text.tag_config("warn",  foreground="#f0c040")
        self._log_text.tag_config("error", foreground="#f44747")
        self._log_text.tag_config("info",  foreground="#9cdcfe")
        self._log_text.tag_config("stage", foreground="#c586c0", font=(_FONT_MONO[0], _FONT_MONO[1], "bold"))

    def _build_bottom(self):
        frm = tk.Frame(self)
        frm.pack(fill="x", padx=8, pady=6)

        self._btn_start = tk.Button(
            frm, text="▶  開始執行", font=_FONT_BOLD,
            bg="#0e639c", fg="white", activebackground="#1177bb",
            width=14, command=self._start,
        )
        self._btn_start.pack(side="left", padx=(0, 6))

        self._btn_stop = tk.Button(
            frm, text="■  中止", font=_FONT_UI,
            bg="#5a1d1d", fg="white", activebackground="#7a2d2d",
            width=10, command=self._stop, state="disabled",
        )
        self._btn_stop.pack(side="left", padx=(0, 12))

        self._status_var = tk.StringVar(value="就緒")
        tk.Label(frm, textvariable=self._status_var, font=_FONT_UI,
                 fg="#888888").pack(side="left")

    # ── 瀏覽按鈕 ─────────────────────────────────────────────────────────────

    def _browse_pdf(self):
        path = filedialog.askopenfilename(
            title="選擇 PDF",
            initialdir=DEFAULT_INPUT,
            filetypes=[("PDF 檔案", "*.pdf"), ("所有檔案", "*.*")],
        )
        if path:
            self.pdf_var.set(path)

    def _browse_layout(self):
        path = filedialog.askopenfilename(
            title="選擇版型 YAML",
            initialdir=LAYOUT_DIR,
            filetypes=[("YAML 檔案", "*.yaml *.yml"), ("所有檔案", "*.*")],
        )
        if path:
            self.layout_var.set(path)

    def _browse_rundir(self):
        path = filedialog.askdirectory(
            title="選擇或建立場次目錄",
            initialdir=DEFAULT_RUNDIR,
        )
        if path:
            self.rundir_var.set(path)

    def _browse_db(self):
        path = filedialog.asksaveasfilename(
            title="選擇資料庫路徑",
            initialdir=os.path.dirname(DEFAULT_DB),
            defaultextension=".db",
            filetypes=[("SQLite 資料庫", "*.db"), ("所有檔案", "*.*")],
        )
        if path:
            self.db_var.set(path)

    # ── 自動填值 ─────────────────────────────────────────────────────────────

    def _on_pdf_changed(self, *_):
        pdf = self.pdf_var.get()
        if not pdf:
            return
        ver = _guess_version(pdf)
        if ver:
            self.version_var.set(ver)
        layout = _guess_layout(ver)
        if layout and os.path.exists(layout):
            self.layout_var.set(layout)

    def _auto_layout(self):
        ver = self.version_var.get().strip()
        layout = _guess_layout(ver)
        if layout and os.path.exists(layout):
            self.layout_var.set(layout)
        else:
            self._status("找不到對應 YAML，請手動選擇")

    def _auto_rundir(self):
        self.rundir_var.set(_next_rundir())

    # ── 執行控制 ─────────────────────────────────────────────────────────────

    def _start(self):
        pdf    = self.pdf_var.get().strip()
        rundir = self.rundir_var.get().strip()
        db     = self.db_var.get().strip()

        # 基本驗證
        if not pdf or not os.path.exists(pdf):
            messagebox.showerror("錯誤", f"PDF 不存在：\n{pdf}")
            return
        if not rundir:
            messagebox.showerror("錯誤", "請指定場次目錄")
            return
        if not db:
            messagebox.showerror("錯誤", "請指定資料庫路徑")
            return
        if not self.flag_group.get():
            if not messagebox.askyesno(
                "確認", "未勾選 --group，入庫時將沒有 question_entities.json。\n確定繼續嗎？"
            ):
                return

        self._clear_log()
        self._set_running(True)
        self._thread = threading.Thread(target=self._pipeline, daemon=True)
        self._thread.start()

    def _stop(self):
        if self._proc and self._proc.poll() is None:
            self._proc.terminate()
            self._log("⚠ 使用者中止執行\n", "warn")
        self._set_running(False)

    def _set_running(self, running: bool):
        self._running = running
        state_start = "disabled" if running else "normal"
        state_stop  = "normal"   if running else "disabled"
        self._btn_start.config(state=state_start)
        self._btn_stop.config(state=state_stop)

    # ── 管線執行（背景執行緒）────────────────────────────────────────────────

    def _pipeline(self):
        pdf      = self.pdf_var.get().strip()
        layout   = self.layout_var.get().strip()
        rundir   = self.rundir_var.get().strip()
        db       = self.db_var.get().strip()
        version  = self.version_var.get().strip()
        note     = self.note_var.get().strip()
        skip_ocr = self.flag_skip_ocr.get()

        pdf_stem = os.path.splitext(os.path.basename(pdf))[0]

        # ── Stage 1：main.py OCR + Phase 4 ───────────────────────────────────
        self._log(f"{'='*60}\n", "stage")
        self._log("▶ Stage 1：OCR + Phase 4 管線\n", "stage")
        self._log(f"  PDF      : {pdf}\n", "info")
        self._log(f"  場次目錄 : {rundir}\n", "info")
        if layout:
            self._log(f"  版型配置 : {layout}\n", "info")
        self._log(f"{'='*60}\n", "stage")

        cmd = [PYTHON_EXE, MAIN_PY]

        if skip_ocr:
            # 沿用現有 JSON
            json_path = os.path.join(rundir, pdf_stem, "extracted_data.json")
            if not os.path.exists(json_path):
                self._log(f"✗ 找不到現有 JSON：{json_path}\n", "error")
                self._log("  請取消勾選「跳過 OCR」或指定正確場次目錄\n", "error")
                self._done(success=False)
                return
            cmd += ["--json", json_path]
            if layout:
                cmd += ["--layout-config", layout]
        else:
            cmd += ["--input", pdf, "--run-dir", rundir]
            if layout:
                cmd += ["--layout-config", layout]

        # 附加旗標
        for flag, name in [
            (self.flag_rescue,   "--rescue-forms"),
            (self.flag_classify, "--classify"),
            (self.flag_verify,   "--verify"),
            (self.flag_correct,  "--correct"),
            (self.flag_group,    "--group"),
            (self.flag_vision,   "--vision-rebuild"),
        ]:
            if flag.get():
                cmd.append(name)

        self._log(f"$ {' '.join(cmd)}\n\n", "info")
        self._status("Stage 1：OCR 執行中…")

        exit_code = self._run_subprocess(cmd)

        if exit_code != 0:
            self._log(f"\n✗ Stage 1 失敗（exit={exit_code}），中止入庫\n", "error")
            self._done(success=False)
            return

        self._log("\n✓ Stage 1 完成\n", "ok")

        # 若未勾選 --group，不需要入庫（或 entities 不存在）
        entity_path = os.path.join(rundir, pdf_stem, "question_entities.json")
        if not self.flag_group.get() or not os.path.exists(entity_path):
            self._log("  (未執行 --group，跳過入庫步驟)\n", "warn")
            self._done(success=True)
            return

        # ── Stage 2：db_importer.py 入庫 ─────────────────────────────────────
        self._log(f"\n{'='*60}\n", "stage")
        self._log("▶ Stage 2：題庫入庫\n", "stage")
        self._log(f"  entities : {entity_path}\n", "info")
        self._log(f"  資料庫   : {db}\n", "info")
        self._log(f"{'='*60}\n", "stage")

        rundir_stem = os.path.basename(rundir)
        cmd2 = [
            PYTHON_EXE, IMPORTER_PY,
            "--json",           entity_path,
            "--db",             db,
            "--source-file",    os.path.basename(pdf),
            "--source-version", version or "Unknown",
            "--run-dir",        rundir_stem,
        ]
        if self.flag_test.get():
            cmd2.append("--test")
        if note:
            cmd2 += ["--note", note]

        self._log(f"$ {' '.join(cmd2)}\n\n", "info")
        self._status("Stage 2：入庫中…")

        exit_code2 = self._run_subprocess(cmd2)

        if exit_code2 != 0:
            self._log(f"\n✗ Stage 2 失敗（exit={exit_code2}）\n", "error")
            self._done(success=False)
        else:
            self._log("\n✓ 入庫完成\n", "ok")
            self._done(success=True)

    # tqdm 行特徵：「名稱:  NN%|」
    _TQDM_RE = re.compile(r':\s+\d+%\|')
    # 從 tqdm 行擷取「名稱 NN% (done/total)」供狀態列顯示
    _TQDM_SUMMARY_RE = re.compile(r'([\w][\w\s]*):\s+(\d+)%\|.*\|\s*(\d+)/(\d+)')

    def _run_subprocess(self, cmd: list[str]) -> int:
        """執行子行程，將 stdout+stderr 即時串流至 Log，回傳 exit code。

        tqdm 進度行處理策略：
          - 環境變數 TQDM_ASCII=1 + PYTHONIOENCODING=utf-8：根治亂碼與 Unicode block 字元
          - 讀行迴圈中偵測 tqdm 特徵行，緩衝後只在「批次結束（遇非 tqdm 行）」
            或「100% 完成」時向 Log 輸出最後一行摘要；中間更新只更新狀態列
        """
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"   # 子行程 Python I/O 強制 UTF-8，修正 Unicode block 亂碼
        env["TERM"]             = "dumb"    # 關閉 ANSI 顏色控制碼
        # 注意：不設 TQDM_ASCII — tqdm 將字串 "1" 視為 charset（nsyms=0），導致 ZeroDivisionError

        try:
            self._proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=env,
                cwd=_PROJECT_ROOT,
            )
        except FileNotFoundError as e:
            self._log(f"✗ 無法啟動程序：{e}\n", "error")
            return -1

        tqdm_buf: list[str] = []   # 目前批次的 tqdm 行緩衝

        for raw_line in self._proc.stdout:
            if not self._running:
                break

            # universal newlines 已將 \r 轉為 \n；去尾空白後還原為乾淨字串
            line = raw_line.rstrip("\n")

            if self._TQDM_RE.search(line):
                tqdm_buf.append(line)
                # 狀態列顯示即時進度
                m = self._TQDM_SUMMARY_RE.search(line)
                if m:
                    self._status(
                        f"{m.group(1).strip()}: {m.group(2)}%"
                        f" ({m.group(3)}/{m.group(4)})"
                    )
                # 100% 完成 → 輸出到 Log 並清空緩衝
                if line.lstrip().startswith("100%") or ": 100%|" in line:
                    self._log(line + "\n", "")
                    tqdm_buf.clear()
            else:
                # 非 tqdm 行：先把緩衝中最後一筆 tqdm 輸出到 Log
                if tqdm_buf:
                    self._log(tqdm_buf[-1] + "\n", "")
                    tqdm_buf.clear()
                if line:  # 過濾純空行（\r 轉換後的空行）
                    tag = self._line_tag(line)
                    self._log(line + "\n", tag)

        # 迴圈結束後若緩衝仍有 tqdm 行（行程已終止），輸出最後一筆
        if tqdm_buf:
            self._log(tqdm_buf[-1] + "\n", "")

        self._proc.wait()
        return self._proc.returncode

    @staticmethod
    def _line_tag(line: str) -> str:
        low = line.lower()
        if any(k in low for k in ("error", "traceback", "✗", "❌", "找不到", "失敗")):
            return "error"
        if any(k in low for k in ("warning", "warn", "⚠", "警告", "跳過")):
            return "warn"
        if any(k in low for k in ("✓", "完成", "done", "success", "已匯入", "已存入")):
            return "ok"
        if line.startswith("  ") or line.startswith("Phase"):
            return "info"
        return ""

    def _done(self, success: bool):
        self._set_running(False)
        if success:
            self._status("✓ 完成")
            self.after(0, lambda: messagebox.showinfo(
                "完成", "管線執行成功！\n可開啟 review_tool 進行人工審核。"))
        else:
            self._status("✗ 發生錯誤，請查閱 Log")

    # ── Log 工具（執行緒安全）────────────────────────────────────────────────

    def _log(self, text: str, tag: str = ""):
        def _append():
            self._log_text.config(state="normal")
            if tag:
                self._log_text.insert("end", text, tag)
            else:
                self._log_text.insert("end", text)
            self._log_text.see("end")
            self._log_text.config(state="disabled")
        self.after(0, _append)

    def _clear_log(self):
        self._log_text.config(state="normal")
        self._log_text.delete("1.0", "end")
        self._log_text.config(state="disabled")

    def _status(self, text: str):
        self.after(0, lambda: self._status_var.set(text))


# ── 程式進入點 ────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    app = ImporterApp()
    app.mainloop()
