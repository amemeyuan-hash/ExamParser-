# src/db_exporter_gui.py
# Phase 5.3：出庫視窗介面（tkinter，零額外依賴）
#
# 用法：
#   python src/db_exporter_gui.py
#
# 依賴：
#   - src/db_exporter.py（DbExporter / ExportFilter / parse_question_nos）
#   - Python 內建 tkinter

from __future__ import annotations

import os
import sqlite3
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext

# 確保 src/ 在 import 路徑（直接執行時需要）
_SRC_DIR     = os.path.dirname(os.path.abspath(__file__))
_PROJECT_ROOT = os.path.dirname(_SRC_DIR)
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

from db_exporter import DbExporter, ExportFilter, parse_question_nos

# ── 預設路徑 ─────────────────────────────────────────────────────────────────

DEFAULT_DB     = os.path.join(_PROJECT_ROOT, "data", "database", "exam_test.db")
DEFAULT_OUTPUT = os.path.join(_PROJECT_ROOT, "data", "output", "export")

# ── 字型（Windows 繁中）──────────────────────────────────────────────────────

_FONT_UI   = ("Microsoft JhengHei", 10)
_FONT_MONO = ("Courier New", 10)
_FONT_BOLD = ("Microsoft JhengHei", 10, "bold")

# ── 題型對應表 ────────────────────────────────────────────────────────────────

_TYPES = [
    ("choice",      "選擇題"),
    ("fill_in",     "填充題"),
    ("calculation", "計算題"),
]


# ── 主視窗 ───────────────────────────────────────────────────────────────────

class ExporterApp(tk.Tk):

    def __init__(self):
        super().__init__()
        self.title("ExamParser 出庫工具")
        self.minsize(820, 560)
        self.resizable(True, True)

        # ── 狀態變數 ──
        self.db_path_var      = tk.StringVar(value=DEFAULT_DB)
        self.output_path_var  = tk.StringVar()
        self.nos_var          = tk.StringVar()
        self.include_test_var = tk.BooleanVar(value=False)
        self.status_var       = tk.StringVar(value="就緒")
        self.type_vars: dict[str, tk.BooleanVar] = {
            k: tk.BooleanVar(value=True) for k, _ in _TYPES
        }

        # ── UI 建構 ──
        self._build_top()
        self._build_main()
        self._build_bottom()

        # 初始載入 DB
        self._load_db()

    # ── 頂列：資料庫路徑 ─────────────────────────────────────────────────────

    def _build_top(self):
        bar = tk.Frame(self, bd=1, relief=tk.GROOVE, padx=6, pady=4)
        bar.pack(side=tk.TOP, fill=tk.X)

        tk.Label(bar, text="資料庫", font=_FONT_BOLD).pack(side=tk.LEFT)
        tk.Entry(bar, textvariable=self.db_path_var, font=_FONT_UI, width=52).pack(
            side=tk.LEFT, padx=(4, 2)
        )
        tk.Button(bar, text="瀏覽", font=_FONT_UI, command=self._browse_db).pack(
            side=tk.LEFT, padx=2
        )
        tk.Button(bar, text="載入", font=_FONT_BOLD, command=self._load_db).pack(
            side=tk.LEFT, padx=(2, 0)
        )

    # ── 主體：左篩選 + 右預覽（PanedWindow）──────────────────────────────────

    def _build_main(self):
        pane = tk.PanedWindow(self, orient=tk.HORIZONTAL, sashwidth=5, sashrelief=tk.FLAT)
        pane.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)

        left  = tk.Frame(pane, width=270)
        right = tk.Frame(pane)
        pane.add(left,  minsize=220, stretch="never")
        pane.add(right, minsize=320, stretch="always")

        self._build_filters(left)
        self._build_preview(right)

    # ── 左側：篩選條件 ───────────────────────────────────────────────────────

    def _build_filters(self, parent: tk.Frame):
        parent.pack_propagate(False)

        # ── 題型 ──
        tf = tk.LabelFrame(parent, text=" 題型 ", font=_FONT_BOLD, padx=6, pady=4)
        tf.pack(fill=tk.X, padx=6, pady=(6, 2))
        for key, label in _TYPES:
            tk.Checkbutton(
                tf, text=label, variable=self.type_vars[key], font=_FONT_UI
            ).pack(anchor=tk.W)

        # ── 版型 ──
        vf = tk.LabelFrame(parent, text=" 版型（多選；空白=全部）", font=_FONT_BOLD, padx=6, pady=4)
        vf.pack(fill=tk.X, padx=6, pady=2)
        self.version_listbox = tk.Listbox(
            vf, selectmode=tk.MULTIPLE, font=_FONT_UI, height=3, exportselection=False
        )
        self.version_listbox.pack(fill=tk.X)

        # ── 場次 ──
        rf = tk.LabelFrame(parent, text=" 場次（多選；空白=全部）", font=_FONT_BOLD, padx=6, pady=4)
        rf.pack(fill=tk.X, padx=6, pady=2)
        self.rundir_listbox = tk.Listbox(
            rf, selectmode=tk.MULTIPLE, font=_FONT_UI, height=3, exportselection=False
        )
        self.rundir_listbox.pack(fill=tk.X)

        # ── 題號範圍 ──
        nf = tk.LabelFrame(parent, text=" 題號範圍（如 1-5,8,10；留空=全部）", font=_FONT_BOLD, padx=6, pady=4)
        nf.pack(fill=tk.X, padx=6, pady=2)
        tk.Entry(nf, textvariable=self.nos_var, font=_FONT_UI).pack(fill=tk.X)

        # ── 包含測試資料 ──
        tk.Checkbutton(
            parent,
            text=" 包含測試資料（is_test=1）",
            variable=self.include_test_var,
            font=_FONT_UI,
        ).pack(anchor=tk.W, padx=10, pady=(4, 2))

        # ── 輸出路徑 ──
        of = tk.LabelFrame(parent, text=" 輸出路徑 ", font=_FONT_BOLD, padx=6, pady=4)
        of.pack(fill=tk.X, padx=6, pady=(2, 6))
        row = tk.Frame(of)
        row.pack(fill=tk.X)
        tk.Entry(row, textvariable=self.output_path_var, font=_FONT_UI).pack(
            side=tk.LEFT, fill=tk.X, expand=True
        )
        tk.Button(row, text="瀏覽", font=_FONT_UI, command=self._browse_output).pack(
            side=tk.LEFT, padx=(4, 0)
        )

    # ── 右側：預覽區 ─────────────────────────────────────────────────────────

    def _build_preview(self, parent: tk.Frame):
        pf = tk.LabelFrame(parent, text=" 預覽 ", font=_FONT_BOLD, padx=4, pady=4)
        pf.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)
        self.preview_text = scrolledtext.ScrolledText(
            pf,
            font=_FONT_MONO,
            state=tk.DISABLED,
            wrap=tk.WORD,
            bg="#fafafa",
        )
        self.preview_text.pack(fill=tk.BOTH, expand=True)

    # ── 底列：按鈕 + 狀態列 ──────────────────────────────────────────────────

    def _build_bottom(self):
        bar = tk.Frame(self, bd=1, relief=tk.GROOVE, padx=6, pady=5)
        bar.pack(side=tk.BOTTOM, fill=tk.X)

        tk.Button(
            bar, text="預覽（前 10 題）", font=_FONT_BOLD,
            width=14, command=self._on_preview,
        ).pack(side=tk.LEFT, padx=(0, 6))

        tk.Button(
            bar, text="匯出", font=_FONT_BOLD,
            width=8, bg="#4a90d9", fg="white", command=self._on_export,
        ).pack(side=tk.LEFT, padx=(0, 12))

        tk.Label(bar, textvariable=self.status_var, font=_FONT_UI, anchor=tk.W).pack(
            side=tk.LEFT, fill=tk.X, expand=True
        )

    # ── 事件：瀏覽 DB ────────────────────────────────────────────────────────

    def _browse_db(self):
        path = filedialog.askopenfilename(
            title="選擇資料庫",
            filetypes=[("SQLite 資料庫", "*.db"), ("所有檔案", "*.*")],
            initialdir=_PROJECT_ROOT,
        )
        if path:
            self.db_path_var.set(path)
            self._load_db()

    # ── 事件：載入 DB（填入 Listbox）────────────────────────────────────────

    def _load_db(self):
        db_path = self.db_path_var.get().strip()
        if not os.path.exists(db_path):
            self._set_status("❌ 找不到資料庫檔案")
            return
        try:
            conn = sqlite3.connect(db_path)
            versions = [
                r[0] for r in conn.execute(
                    "SELECT DISTINCT source_version FROM exam_sources "
                    "WHERE source_version IS NOT NULL ORDER BY 1"
                )
            ]
            rundirs = [
                r[0] for r in conn.execute(
                    "SELECT DISTINCT run_dir FROM exam_sources "
                    "WHERE run_dir IS NOT NULL ORDER BY 1 DESC"
                )
            ]
            total_q = conn.execute("SELECT COUNT(*) FROM questions").fetchone()[0]
            conn.close()
        except Exception as e:
            self._set_status(f"❌ 資料庫錯誤：{e}")
            return

        self.version_listbox.delete(0, tk.END)
        for v in versions:
            self.version_listbox.insert(tk.END, v)

        self.rundir_listbox.delete(0, tk.END)
        for r in rundirs:
            self.rundir_listbox.insert(tk.END, r)

        self._set_status(f"就緒 — 共 {total_q} 道題目")

    # ── 事件：預覽 ───────────────────────────────────────────────────────────

    def _on_preview(self):
        db_path = self.db_path_var.get().strip()
        if not os.path.exists(db_path):
            self._set_status("❌ 找不到資料庫，請先載入")
            return
        try:
            f = self._build_filter()
            exporter = DbExporter(db_path)
            questions = exporter.query(f)
            preview_qs = questions[:10]
            text = exporter.format_all(preview_qs)
            if len(questions) > 10:
                text += f"\n\n…（僅顯示前 10 題，共 {len(questions)} 道）"
            self._set_preview(text)
            self._set_status(f"預覽完成 — 符合 {len(questions)} 道題目")
        except Exception as e:
            self._set_status(f"❌ 預覽失敗：{e}")
            messagebox.showerror("預覽失敗", str(e))

    # ── 事件：匯出 ───────────────────────────────────────────────────────────

    def _on_export(self):
        db_path = self.db_path_var.get().strip()
        if not os.path.exists(db_path):
            messagebox.showwarning("資料庫不存在", "請先選擇有效的資料庫檔案")
            return

        output = self.output_path_var.get().strip()
        if not output:
            messagebox.showwarning("請設定輸出路徑", "請先選擇輸出檔案路徑")
            return

        try:
            f = self._build_filter()
            exporter = DbExporter(db_path)
            result = exporter.export(f, output)
            messagebox.showinfo(
                "匯出完成",
                f"共匯出 {result['questions']} 道題目\n\n{result['output']}",
            )
            self._set_status(
                f"✅ 匯出完成 — {result['questions']} 道 → {os.path.basename(output)}"
            )
        except Exception as e:
            messagebox.showerror("匯出失敗", str(e))
            self._set_status(f"❌ 匯出失敗：{e}")

    # ── 事件：瀏覽輸出路徑 ───────────────────────────────────────────────────

    def _browse_output(self):
        from datetime import datetime
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        init_file = f"questions_{ts}.txt"
        os.makedirs(DEFAULT_OUTPUT, exist_ok=True)
        path = filedialog.asksaveasfilename(
            title="選擇輸出路徑",
            defaultextension=".txt",
            filetypes=[("純文字", "*.txt"), ("所有檔案", "*.*")],
            initialdir=DEFAULT_OUTPUT,
            initialfile=init_file,
        )
        if path:
            self.output_path_var.set(path)

    # ── 輔助：組建 ExportFilter ───────────────────────────────────────────────

    def _build_filter(self) -> ExportFilter:
        types    = [k for k, _ in _TYPES if self.type_vars[k].get()]
        versions = [self.version_listbox.get(i) for i in self.version_listbox.curselection()]
        rundirs  = [self.rundir_listbox.get(i)  for i in self.rundir_listbox.curselection()]
        nos_spec = self.nos_var.get().strip()
        return ExportFilter(
            source_versions  = versions,
            run_dirs         = rundirs,
            question_types   = types,
            question_nos     = parse_question_nos(nos_spec) if nos_spec else [],
            exclude_test     = not self.include_test_var.get(),
        )

    # ── 輔助：更新狀態列 / 預覽區 ────────────────────────────────────────────

    def _set_status(self, msg: str):
        self.status_var.set(msg)

    def _set_preview(self, text: str):
        self.preview_text.configure(state=tk.NORMAL)
        self.preview_text.delete("1.0", tk.END)
        self.preview_text.insert(tk.END, text)
        self.preview_text.configure(state=tk.DISABLED)


# ── 啟動 ─────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    app = ExporterApp()
    app.mainloop()
