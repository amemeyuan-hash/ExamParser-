# src/db_exporter_gui.py
# Phase 5.3（改版）：出庫視窗介面 — 單題瀏覽 + 勾選匯出
#
# 用法：
#   python src/db_exporter_gui.py
#
# 依賴：
#   - src/db_exporter.py（DbExporter / ExportFilter / parse_question_nos）
#   - Python 內建 tkinter

from __future__ import annotations

import os
import re
import sqlite3
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext

# 確保 src/ 在 import 路徑（直接執行時需要）
_SRC_DIR      = os.path.dirname(os.path.abspath(__file__))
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
    ("open",        "非選擇題（題組）"),
]

# 題型縮寫（已選清單顯示用）
_TYPE_SHORT = {
    "choice":           "選",
    "fill_in":          "填",
    "calculation":      "計",
    "open":             "非選",
    "open_subquestion": "非選子",
    None:               "?",
}

# ── 瀏覽窗格顯示用 regex（與 DbExporter 同邏輯，無需實例）────────────────────

_STEM_PREFIX_RE = re.compile(r'^[()（）\s]*\d+[\.\．]\s*')
_OPT_PREFIX_RE  = re.compile(r'^[（(]\s*[A-Da-d甲乙丙丁]\s*[)）]\s*')

# ── LaTeX → Unicode 轉換 ─────────────────────────────────────────────────────

_LATEX_SYMBOLS: dict[str, str] = {
    # 運算
    'times': '×', 'div': '÷', 'pm': '±', 'mp': '∓',
    'cdot': '·', 'cdots': '⋯', 'ldots': '…',
    # 比較
    'leq': '≤', 'geq': '≥', 'neq': '≠', 'approx': '≈',
    'sim': '∼', 'cong': '≅', 'equiv': '≡',
    # 幾何
    'angle': '∠', 'triangle': '△', 'perp': '⊥', 'bot': '⊥', 'parallel': '∥',
    # 根號（無 radicand 展開）
    'sqrt': '√',
    # 度、無窮
    'circ': '°', 'infty': '∞',
    # 集合
    'in': '∈', 'notin': '∉', 'cup': '∪', 'cap': '∩', 'emptyset': '∅',
    'subset': '⊂', 'supset': '⊃',
    # 希臘字母
    'alpha': 'α', 'beta': 'β', 'gamma': 'γ', 'delta': 'δ', 'epsilon': 'ε',
    'theta': 'θ', 'pi': 'π', 'phi': 'φ', 'sigma': 'σ', 'lambda': 'λ',
    'mu': 'μ', 'nu': 'ν', 'xi': 'ξ', 'rho': 'ρ', 'omega': 'ω',
    # 箭頭
    'rightarrow': '→', 'leftarrow': '←', 'Rightarrow': '⇒', 'Leftarrow': '⇐',
    'leftrightarrow': '↔',
    # 邏輯 / 其他
    'because': '∵', 'therefore': '∴', 'forall': '∀', 'exists': '∃',
    'neg': '¬', 'land': '∧', 'lor': '∨',
}

_SUP_MAP = str.maketrans('0123456789+-n', '⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻ⁿ')
_SUB_MAP = str.maketrans('0123456789', '₀₁₂₃₄₅₆₇₈₉')


def _strip_align(text: str) -> str:
    """移除 LaTeX 矩陣/array 的 & 欄位對齊符號，將連續空白壓縮為單一空格。"""
    return re.sub(r'  +', ' ', re.sub(r'\s*&\s*', ' ', text)).strip()


def _expand_matrix_system(m: re.Match) -> str:
    """展開 \\left\\{...\\right[.)] 聯立方程式結構（格式 B）。"""
    content = m.group(1)
    # 移除 matrix / array 環境標記（保留行內容）
    content = re.sub(
        r'\\begin\{(?:matrix|array)[^}]*\}|\\end\{(?:matrix|array)\}',
        '', content,
    )
    # 清除 & 欄位對齊符號
    rows = [_strip_align(r) for r in re.split(r'\x00', content) if _strip_align(r)]
    return '⎨ ' + ' / '.join(rows)


def _convert_expr(s: str) -> str:
    """轉換單一 LaTeX 運算式（不含 $ 分隔符）為 Unicode 可讀文字。"""
    # 0. 標記 LaTeX 換行 \\ → 臨時佔位，避免後續反斜線解析混淆
    s = re.sub(r'\\\\', '\x00', s)

    # 0.5. \left\{...\right[.)] 聯立方程式（格式 B，含 matrix / array 環境）
    s = re.sub(r'\\left\\?\{(.*?)\\right[.\)\]]', _expand_matrix_system, s, flags=re.DOTALL)

    # 1. \begin{cases}...\end{cases} → ⎨ row1 / row2（格式 A，同時清除 & 對齊符號）
    def _expand_cases(m: re.Match) -> str:
        rows = [_strip_align(r) for r in re.split(r'\x00', m.group(1)) if _strip_align(r)]
        return '⎨ ' + ' / '.join(rows)
    s = re.sub(r'\\begin\{cases\}(.*?)\\end\{cases\}', _expand_cases, s, flags=re.DOTALL)

    # 2. ^\circ → °（在符號表之前處理，確保後續不誤解析）
    s = re.sub(r'\^\{?\\circ\}?', '°', s)

    # 3. 符號替換（長命令優先，防止 \le 干擾 \leq）
    #    必須在展開 \overline / \frac 之前執行：
    #    \overline{AC}\bot\overline{BC} 中的 \bot 後接反斜線（非字母），可正確匹配；
    #    若先展開 \overline，結果為 AC\botBC，\bot 後接字母 B，lookahead 阻擋替換。
    for cmd, uni in sorted(_LATEX_SYMBOLS.items(), key=lambda x: -len(x[0])):
        s = re.sub(r'\\' + re.escape(cmd) + r'(?![a-zA-Z])', uni, s)

    # 4. 處理 ^° 殘留（\circ 在 {} 內被替換後留下的 ^{°} 形式）
    s = re.sub(r'\^\{?°\}?', '°', s)

    # 5. \frac{a}{b} / \dfrac{a}{b} → a/b（僅展開一層）
    s = re.sub(r'\\d?frac\{([^{}]*)\}\{([^{}]*)\}', r'\1/\2', s)

    # 6. \overline{...} → 保留內容（去掉命令）
    s = re.sub(r'\\overline\{([^{}]*)\}', r'\1', s)

    # 7. \sqrt{...} → √(...)；\sqrt x → √x
    s = re.sub(r'\\sqrt\{([^{}]+)\}', r'√(\1)', s)
    s = re.sub(r'\\sqrt\s+(\S)',       r'√\1',    s)

    # 8. ^{...} / ^x → Unicode 上標
    s = re.sub(r'\^\{([^{}]+)\}', lambda m: m.group(1).translate(_SUP_MAP), s)
    s = re.sub(r'\^([0-9+\-n])',   lambda m: m.group(1).translate(_SUP_MAP), s)

    # 9. _{...} / _x → Unicode 下標
    s = re.sub(r'_\{([^{}]+)\}', lambda m: m.group(1).translate(_SUB_MAP), s)
    s = re.sub(r'_([0-9])',       lambda m: m.group(1).translate(_SUB_MAP), s)

    # 10. 剩餘帶 {} 的未知命令 → 保留括號內容；不帶 {} → 刪除
    s = re.sub(r'\\[a-zA-Z]+\{([^{}]*)\}', r'\1', s)
    s = re.sub(r'\\[a-zA-Z]+', '', s)

    # 11. 清理殘留括號、換行佔位、多餘空白
    s = s.replace('{', '').replace('}', '')
    s = s.replace('\x00', ' ')
    s = re.sub(r'  +', ' ', s).strip()
    return s


def latex_to_unicode(text: str) -> str:
    """
    將文字中的 $...$ 與 $$...$$ 轉換為 Unicode 可讀形式。
    $$...$$ 整塊以 〔式：...〕 包裝；$...$ 行內直接替換。
    無法轉換的殘餘仍原樣顯示（基本符號已替換）。
    """
    if not text:
        return text

    # 先處理 $$...$$（多行顯示型公式）
    text = re.sub(
        r'\$\$(.*?)\$\$',
        lambda m: f'〔式：{_convert_expr(m.group(1))}〕',
        text, flags=re.DOTALL,
    )
    # 再處理 $...$ 行內公式
    text = re.sub(
        r'\$([^$\n]+?)\$',
        lambda m: _convert_expr(m.group(1)),
        text,
    )
    return text


# ── 主視窗 ───────────────────────────────────────────────────────────────────

class ExporterApp(tk.Tk):

    def __init__(self):
        super().__init__()
        self.title("ExamParser 出庫工具")
        self.minsize(860, 580)
        self.resizable(True, True)

        # ── 狀態變數 ──
        self.db_path_var      = tk.StringVar(value=DEFAULT_DB)
        self.output_path_var  = tk.StringVar()
        self.nos_var          = tk.StringVar()
        self.include_test_var = tk.BooleanVar(value=False)
        self.status_var       = tk.StringVar(value="就緒")
        self.select_var       = tk.BooleanVar(value=False)
        self.type_vars: dict[str, tk.BooleanVar] = {
            k: tk.BooleanVar(value=True) for k, _ in _TYPES
        }

        # ── 題目資料 ──
        self._questions: list[dict] = []
        self._current_idx: int = 0
        self._selected: set[int] = set()  # 已選題目的 index（對應 _questions）

        # ── UI 建構 ──
        self._build_top()
        self._build_main()
        self._build_bottom()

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

    # ── 主體：左篩選 + 右瀏覽（PanedWindow）─────────────────────────────────

    def _build_main(self):
        pane = tk.PanedWindow(self, orient=tk.HORIZONTAL, sashwidth=5, sashrelief=tk.FLAT)
        pane.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)

        left  = tk.Frame(pane, width=270)
        right = tk.Frame(pane)
        pane.add(left,  minsize=220, stretch="never")
        pane.add(right, minsize=380, stretch="always")

        self._build_filters(left)
        self._build_browser(right)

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

        # ── 樣本（多選；空白=全部）──
        sf = tk.LabelFrame(
            parent, text=" 樣本（多選；空白=全部）", font=_FONT_BOLD, padx=6, pady=4
        )
        sf.pack(fill=tk.X, padx=6, pady=2)
        self.source_listbox = tk.Listbox(
            sf, selectmode=tk.MULTIPLE, font=_FONT_UI, height=4, exportselection=False
        )
        self.source_listbox.pack(fill=tk.X)

        # ── 題號範圍 ──
        nf = tk.LabelFrame(
            parent, text=" 題號範圍（如 1-5,8,10；留空=全部）", font=_FONT_BOLD, padx=6, pady=4
        )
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

    # ── 右側：單題瀏覽區 + 已選清單 ─────────────────────────────────────────

    def _build_browser(self, parent: tk.Frame):
        # ── 題目瀏覽框架 ──
        bf = tk.LabelFrame(parent, text=" 題目瀏覽 ", font=_FONT_BOLD, padx=4, pady=4)
        bf.pack(fill=tk.BOTH, expand=True, padx=4, pady=(4, 2))

        # 導航列
        nav = tk.Frame(bf)
        nav.pack(fill=tk.X, pady=(0, 4))

        tk.Button(
            nav, text="◀ 上一題", font=_FONT_UI, width=8,
            command=self._prev_question,
        ).pack(side=tk.LEFT)

        self.nav_label = tk.Label(
            nav, text="— / —", font=_FONT_BOLD, width=12, anchor=tk.CENTER
        )
        self.nav_label.pack(side=tk.LEFT, padx=6)

        tk.Button(
            nav, text="下一題 ▶", font=_FONT_UI, width=8,
            command=self._next_question,
        ).pack(side=tk.LEFT)

        tk.Checkbutton(
            nav,
            text="  加入匯出清單",
            variable=self.select_var,
            font=_FONT_BOLD,
            fg="#1a6bbf",
            command=self._on_select_toggle,
        ).pack(side=tk.LEFT, padx=(16, 0))

        # 題目顯示區
        self.question_text = scrolledtext.ScrolledText(
            bf,
            font=_FONT_UI,
            state=tk.DISABLED,
            wrap=tk.WORD,
            bg="#fafafa",
            height=12,
        )
        self.question_text.pack(fill=tk.BOTH, expand=True)

        # 結構化排版 Tag 設定
        self.question_text.tag_configure(
            "source",  font=("Microsoft JhengHei", 9),              foreground="#888888")
        self.question_text.tag_configure(
            "qno",     font=("Microsoft JhengHei", 13, "bold"))
        self.question_text.tag_configure(
            "stem",    font=("Microsoft JhengHei", 10),              spacing1=2)
        self.question_text.tag_configure(
            "option",  font=("Microsoft JhengHei", 10),
                       lmargin1=24, lmargin2=40)
        self.question_text.tag_configure(
            "asset",   font=("Microsoft JhengHei", 9, "italic"),     foreground="#555555")
        self.question_text.tag_configure(
            "warning", font=("Microsoft JhengHei", 10, "bold"),      foreground="#c0392b")
        self.question_text.tag_configure(
            "math",    font=("Courier New", 10),                     foreground="#1a5276")

        # ── 已選清單 ──
        sel_frame = tk.LabelFrame(
            parent, text=" 已選清單 ", font=_FONT_BOLD, padx=6, pady=4
        )
        sel_frame.pack(fill=tk.X, padx=4, pady=(2, 4))
        self.selected_label = tk.Label(
            sel_frame,
            text="尚未選取任何題目",
            font=_FONT_UI,
            anchor=tk.W,
            wraplength=540,
            justify=tk.LEFT,
        )
        self.selected_label.pack(fill=tk.X)

    # ── 底列：按鈕 + 狀態列 ──────────────────────────────────────────────────

    def _build_bottom(self):
        bar = tk.Frame(self, bd=1, relief=tk.GROOVE, padx=6, pady=5)
        bar.pack(side=tk.BOTTOM, fill=tk.X)

        tk.Button(
            bar, text="載入題目", font=_FONT_BOLD, width=10,
            command=self._load_questions,
        ).pack(side=tk.LEFT, padx=(0, 4))

        tk.Button(
            bar, text="全選", font=_FONT_UI, width=6,
            command=self._select_all,
        ).pack(side=tk.LEFT, padx=(0, 2))

        tk.Button(
            bar, text="清除選取", font=_FONT_UI, width=8,
            command=self._clear_selection,
        ).pack(side=tk.LEFT, padx=(0, 10))

        self.export_btn = tk.Button(
            bar,
            text="匯出已選（0 題）",
            font=_FONT_BOLD,
            width=16,
            bg="#4a90d9",
            fg="white",
            command=self._on_export,
        )
        self.export_btn.pack(side=tk.LEFT, padx=(0, 12))

        tk.Label(
            bar, textvariable=self.status_var, font=_FONT_UI, anchor=tk.W
        ).pack(side=tk.LEFT, fill=tk.X, expand=True)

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
            sources = [
                r[0] for r in conn.execute(
                    "SELECT DISTINCT source_file FROM exam_sources "
                    "WHERE source_file IS NOT NULL ORDER BY 1"
                )
            ]
            total_q = conn.execute("SELECT COUNT(*) FROM questions").fetchone()[0]
            conn.close()
        except sqlite3.OperationalError as e:
            msg = "資料庫結構不符，請重新執行入庫流程" if "no such table" in str(e) else str(e)
            self._set_status(f"❌ 資料庫錯誤：{msg}")
            messagebox.showerror("資料庫錯誤", msg)
            return
        except Exception as e:
            self._set_status(f"❌ 無法開啟資料庫：{e}")
            messagebox.showerror("資料庫錯誤", str(e))
            return

        self.source_listbox.delete(0, tk.END)
        for s in sources:
            self.source_listbox.insert(tk.END, s)

        self._set_status(f"就緒 — 共 {total_q} 道題目")

    # ── 事件：載入題目 ───────────────────────────────────────────────────────

    def _load_questions(self):
        db_path = self.db_path_var.get().strip()
        if not os.path.exists(db_path):
            self._set_status("❌ 找不到資料庫，請先載入")
            return
        try:
            f = self._build_filter()
            exporter = DbExporter(db_path)
            self._questions = exporter.query(f)
            self._current_idx = 0
            self._selected.clear()
            self._update_selection_ui()
            if self._questions:
                self._show_question(0)
                self._set_status(f"載入完成 — 共 {len(self._questions)} 道題目，請逐題瀏覽勾選")
            else:
                self._set_question_text("（無符合條件的題目）")
                self.nav_label.configure(text="0 / 0")
                self._set_status("無符合條件的題目")
        except Exception as e:
            self._set_status(f"❌ 載入失敗：{e}")
            messagebox.showerror("載入失敗", str(e))

    # ── 事件：上一題 / 下一題 ────────────────────────────────────────────────

    def _prev_question(self):
        if self._questions and self._current_idx > 0:
            self._current_idx -= 1
            self._show_question(self._current_idx)

    def _next_question(self):
        if self._questions and self._current_idx < len(self._questions) - 1:
            self._current_idx += 1
            self._show_question(self._current_idx)

    # ── 事件：勾選 ──────────────────────────────────────────────────────────

    def _on_select_toggle(self):
        if not self._questions:
            self.select_var.set(False)
            return
        idx = self._current_idx
        if self.select_var.get():
            self._selected.add(idx)
        else:
            self._selected.discard(idx)
        self._update_selection_ui()

    # ── 事件：全選 / 清除 ────────────────────────────────────────────────────

    def _select_all(self):
        if not self._questions:
            return
        self._selected = set(range(len(self._questions)))
        self._update_selection_ui()
        self.select_var.set(True)

    def _clear_selection(self):
        self._selected.clear()
        self._update_selection_ui()
        self.select_var.set(False)

    # ── 事件：匯出已選題目 ───────────────────────────────────────────────────

    def _on_export(self):
        if not self._selected:
            messagebox.showwarning("尚未選取題目", "請先勾選要匯出的題目")
            return
        output = self.output_path_var.get().strip()
        if not output:
            messagebox.showwarning("請設定輸出路徑", "請先選擇輸出檔案路徑")
            return
        db_path = self.db_path_var.get().strip()
        try:
            selected_qs = [self._questions[i] for i in sorted(self._selected)]
            exporter = DbExporter(db_path)
            result = exporter.export_questions(selected_qs, output)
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
        try:
            os.makedirs(DEFAULT_OUTPUT, exist_ok=True)
        except OSError:
            pass
        path = filedialog.asksaveasfilename(
            title="選擇輸出路徑",
            defaultextension=".txt",
            filetypes=[("純文字", "*.txt"), ("所有檔案", "*.*")],
            initialdir=DEFAULT_OUTPUT,
            initialfile=init_file,
        )
        if path:
            self.output_path_var.set(path)

    # ── 輔助：顯示指定題目（結構化排版 + LaTeX 轉換）───────────────────────────

    def _show_question(self, idx: int):
        self._render_question(idx)

    def _render_question(self, idx: int):
        """將題目以結構化 tag 排版寫入瀏覽窗格，LaTeX 轉換為 Unicode。"""
        q     = self._questions[idx]
        total = len(self._questions)
        w     = self.question_text

        w.configure(state=tk.NORMAL)
        w.delete("1.0", tk.END)

        # 來源資訊（灰色小字）
        src = (
            f"[{q.get('source_file', '?')}"
            f"  版型:{q.get('source_version') or '-'}"
            f"  場次:{q.get('run_dir') or '-'}"
            f"  頁:{q.get('page') or '-'}]\n\n"
        )
        w.insert(tk.END, src, "source")

        # 題號（大粗體）+ 題幹（正常字型，LaTeX 轉換）
        no   = q['question_no'] if q['question_no'] is not None else '?'
        stem = _STEM_PREFIX_RE.sub('', (q['stem_text'] or '').strip())
        stem = latex_to_unicode(stem)
        w.insert(tk.END, f"{no}.", "qno")
        w.insert(tk.END, f"  {stem}\n", "stem")

        # 選擇題選項（優先讀 corrected_text，LaTeX 轉換）
        for opt in q['options']:
            label = opt['label'] or '?'
            raw   = opt.get('corrected_text') or opt.get('option_text') or ''
            text  = _OPT_PREFIX_RE.sub('', raw.strip())
            text  = latex_to_unicode(text)
            w.insert(tk.END, f"({label}) {text}\n", "option")

        # 非選擇題子題展開（open 父題附帶 subquestions 列表）
        _SUBQ_PREFIX_RE = re.compile(r'^[（(]\s*\d+\s*[）)]\s*')
        for sq in q.get('subquestions', []):
            sq_no   = sq['subquestion_no']
            # 去除 stem_text 中已含的子題號前綴
            sq_stem = _SUBQ_PREFIX_RE.sub('', (sq['stem_text'] or '').strip())
            sq_stem = latex_to_unicode(sq_stem)
            w.insert(tk.END, f"  ({sq_no})  ", "option")
            w.insert(tk.END, f"{sq_stem}\n", "stem")

        # 圖片 / 公式資產（斜體灰色）
        for asset in q['assets']:
            if asset['asset_type'] == 'figure':
                w.insert(tk.END, f"[圖：{asset['file_path']}]\n", "asset")
            elif asset['asset_type'] == 'equation':
                eq = latex_to_unicode(asset['file_path'] or '')
                w.insert(tk.END, f"[式：{eq}]\n", "asset")

        # 審閱警告（紅色粗體）
        if q['has_review']:
            w.insert(tk.END, "\n⚠ 本題含 OCR 疑問，建議人工核對\n", "warning")

        w.configure(state=tk.DISABLED)
        w.yview_moveto(0)   # 捲回頂部

        self.nav_label.configure(text=f"{idx + 1} / {total}")
        self.select_var.set(idx in self._selected)

    # ── 輔助：組建 ExportFilter ───────────────────────────────────────────────

    def _build_filter(self) -> ExportFilter:
        types   = [k for k, _ in _TYPES if self.type_vars[k].get()]
        sources = [self.source_listbox.get(i) for i in self.source_listbox.curselection()]
        nos_spec = self.nos_var.get().strip()
        return ExportFilter(
            source_files   = sources,
            question_types = types,
            question_nos   = parse_question_nos(nos_spec) if nos_spec else [],
            exclude_test   = not self.include_test_var.get(),
        )

    # ── 輔助：更新已選清單 UI ─────────────────────────────────────────────────

    def _update_selection_ui(self):
        n = len(self._selected)
        self.export_btn.configure(text=f"匯出已選（{n} 題）")
        if n == 0:
            self.selected_label.configure(text="尚未選取任何題目")
            return
        parts = []
        for i in sorted(self._selected):
            q = self._questions[i]
            short = _TYPE_SHORT.get(q.get("question_type"), "?")
            no    = q.get("question_no") or "?"
            parts.append(f"{short}{no}")
        summary = "、".join(parts)
        if len(summary) > 80:
            summary = summary[:77] + "…"
        self.selected_label.configure(text=f"已選 {n} 題：{summary}")

    # ── 輔助：更新狀態列 / 題目顯示 ──────────────────────────────────────────

    def _set_status(self, msg: str):
        self.status_var.set(msg)

    def _set_question_text(self, text: str):
        self.question_text.configure(state=tk.NORMAL)
        self.question_text.delete("1.0", tk.END)
        self.question_text.insert(tk.END, text)
        self.question_text.configure(state=tk.DISABLED)


# ── 啟動 ─────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    app = ExporterApp()
    app.mainloop()
