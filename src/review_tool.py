# src/review_tool.py
# Phase 5.5：HITL 人工審核介面
#
# 用法：
#   python src/review_tool.py
#
# 功能：
#   - 依 review_priority DESC 排序載入待審題目（review_status < 2）
#   - 顯示原始 OCR（raw_stem_text）與 AI 校正後題幹（stem_text，可編輯）
#   - 可生成題目截圖（需提供 PDF 目錄；截圖儲存至 data/output/crops/）
#   - 確認審核後寫回 review_status=2 + 最終 stem_text；跳過則不修改
#
# 依賴：
#   - src/db_exporter_gui.py（latex_to_unicode / _STEM_PREFIX_RE）
#   - Python 內建 tkinter、sqlite3、json、base64
#   - fitz（PyMuPDF，截圖用；若無則圖片功能降級）

from __future__ import annotations

import base64
import json
import os
import sqlite3
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk

# ── 路徑設定 ──────────────────────────────────────────────────────────────────

_SRC_DIR      = os.path.dirname(os.path.abspath(__file__))
_PROJECT_ROOT = os.path.dirname(_SRC_DIR)
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

# 複用 LaTeX 轉換與 regex（避免重複實作）
from db_exporter_gui import latex_to_unicode, _STEM_PREFIX_RE, _OPT_PREFIX_RE

try:
    import fitz   # PyMuPDF
    _FITZ_OK = True
except ImportError:
    _FITZ_OK = False

# ── 常數 ─────────────────────────────────────────────────────────────────────

DEFAULT_DB      = os.path.join(_PROJECT_ROOT, "data", "database", "exam_test.db")
DEFAULT_PDF_DIR = os.path.join(_PROJECT_ROOT, "data", "input")
CROP_SAVE_DIR   = os.path.join(_PROJECT_ROOT, "data", "output", "crops")
CROP_SCALE      = 2          # 截圖倍率（2x 與 form_rescuer 一致）
CROP_PADDING    = 8          # pt（與 ocr_corrector 一致）

# ── 字型 ─────────────────────────────────────────────────────────────────────

_FONT_UI   = ("Microsoft JhengHei", 10)
_FONT_BOLD = ("Microsoft JhengHei", 10, "bold")
_FONT_RAW  = ("Microsoft JhengHei", 9)

# ── DB 查詢 SQL ───────────────────────────────────────────────────────────────

_REVIEW_SQL = """
    SELECT q.id, q.question_no, q.section_id, q.section_label,
           q.question_type, q.page, q.stem_text, q.raw_stem_text,
           q.has_review, q.arbiter_confidence, q.review_status,
           q.review_priority, q.crop_path,
           s.source_file, s.source_version, s.run_dir, s.json_path
    FROM questions q
    JOIN exam_sources s ON s.id = q.source_id
    WHERE q.review_status < 2
    ORDER BY q.review_priority DESC, q.id ASC
"""

# ── 主視窗 ────────────────────────────────────────────────────────────────────

class ReviewApp(tk.Tk):

    def __init__(self):
        super().__init__()
        self.title("ExamParser 人工審核工具（Phase 5.5）")
        self.geometry("1020x720")
        self.minsize(780, 580)
        self.resizable(True, True)

        # ── 狀態變數 ──
        self.db_path_var  = tk.StringVar(value=DEFAULT_DB)
        self.pdf_dir_var  = tk.StringVar(value=DEFAULT_PDF_DIR)
        self.status_var   = tk.StringVar(value="就緒 — 請載入資料庫")

        # ── 資料 ──
        self._questions: list[dict] = []
        self._current_idx: int = 0
        self._conn: sqlite3.Connection | None = None
        self._photo = None                # PhotoImage 引用（防 GC）
        self._option_data: list[dict] = []    # [{'id', 'label', 'widget'}]，選擇題用
        self._subquestion_data: list[dict] = []  # [{'id', 'subq_no', 'widget'}]，非選擇題群組用
        self._lf_opts: tk.LabelFrame | None = None  # 選項 / 子題 LabelFrame 引用
        # 答案鍵驗證 UI 狀態
        self._answer_var: tk.StringVar | None = None
        self._option_choice_vars: dict[int, tk.StringVar] = {}   # opt_id → choice StringVar
        self._option_manual_entries: dict[int, tk.Entry] = {}    # opt_id → manual Entry
        self._lf_answer: tk.LabelFrame | None = None             # 答案鍵 LabelFrame 引用

        # ── 篩選狀態 ──
        self.source_var           = tk.StringVar(value="全部")
        self.include_reviewed_var = tk.BooleanVar(value=False)
        self._source_files: list[str] = []

        # ── UI 建構 ──
        self._build_top()
        self._build_nav()
        self._build_main()
        self._build_bottom()

        # 視窗關閉時確保 DB 連線關閉
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        # 啟動時嘗試自動載入
        self.after(200, self._load_db)

    # ─────────────────────────────────────────────────────────────────────────
    # UI 建構
    # ─────────────────────────────────────────────────────────────────────────

    def _build_top(self):
        """頂部：資料庫路徑 + PDF 目錄兩列。"""
        frame = tk.Frame(self, padx=8, pady=6)
        frame.pack(side=tk.TOP, fill=tk.X)

        # 第一列：資料庫
        row1 = tk.Frame(frame)
        row1.pack(fill=tk.X, pady=(0, 3))
        tk.Label(row1, text="資料庫", font=_FONT_UI, width=7, anchor=tk.E).pack(side=tk.LEFT)
        tk.Entry(row1, textvariable=self.db_path_var, font=_FONT_UI).pack(
            side=tk.LEFT, fill=tk.X, expand=True, padx=4)
        tk.Button(row1, text="瀏覽", font=_FONT_UI, width=5,
                  command=self._browse_db).pack(side=tk.LEFT, padx=(0, 4))
        tk.Button(row1, text="載入", font=_FONT_BOLD, width=5,
                  command=self._load_db).pack(side=tk.LEFT)

        # 第二列：PDF 目錄
        row2 = tk.Frame(frame)
        row2.pack(fill=tk.X, pady=(0, 3))
        tk.Label(row2, text="PDF目錄", font=_FONT_UI, width=7, anchor=tk.E).pack(side=tk.LEFT)
        tk.Entry(row2, textvariable=self.pdf_dir_var, font=_FONT_UI).pack(
            side=tk.LEFT, fill=tk.X, expand=True, padx=4)
        tk.Button(row2, text="瀏覽", font=_FONT_UI, width=5,
                  command=self._browse_pdf_dir).pack(side=tk.LEFT)

        # 第三列：篩選器
        row3 = tk.Frame(frame)
        row3.pack(fill=tk.X)
        tk.Label(row3, text="試卷篩選", font=_FONT_UI, width=7, anchor=tk.E).pack(side=tk.LEFT)
        self.source_combo = ttk.Combobox(
            row3, textvariable=self.source_var, state="readonly",
            font=_FONT_UI, width=32,
        )
        self.source_combo.pack(side=tk.LEFT, padx=4)
        self.source_combo.bind("<<ComboboxSelected>>", self._apply_filter)
        tk.Checkbutton(
            row3, text="包含已審核題目（status=2）",
            variable=self.include_reviewed_var,
            command=self._apply_filter, font=_FONT_UI,
        ).pack(side=tk.LEFT, padx=(8, 0))

        tk.Frame(self, height=1, bg="#cccccc").pack(fill=tk.X)

    def _build_nav(self):
        """導航列：上下題按鈕 + 進度 + 信心度 + 來源資訊。"""
        nav = tk.Frame(self, padx=8, pady=5)
        nav.pack(side=tk.TOP, fill=tk.X)

        # 左側導航
        left = tk.Frame(nav)
        left.pack(side=tk.LEFT)
        self.btn_prev = tk.Button(left, text="◀ 上一題", font=_FONT_UI,
                                  command=self._prev, state=tk.DISABLED)
        self.btn_prev.pack(side=tk.LEFT, padx=(0, 4))
        self.nav_label = tk.Label(left, text="— / —", font=_FONT_BOLD, width=12)
        self.nav_label.pack(side=tk.LEFT)
        self.btn_next = tk.Button(left, text="下一題 ▶", font=_FONT_UI,
                                  command=self._next, state=tk.DISABLED)
        self.btn_next.pack(side=tk.LEFT, padx=(4, 0))

        # 右側資訊
        self.info_label = tk.Label(nav, text="", font=_FONT_UI,
                                   anchor=tk.W, foreground="#555555")
        self.info_label.pack(side=tk.LEFT, padx=16, fill=tk.X, expand=True)

        tk.Frame(self, height=1, bg="#cccccc").pack(fill=tk.X)

    def _build_main(self):
        """主區域：PanedWindow — 左圖片 | 右文字。"""
        paned = tk.PanedWindow(self, orient=tk.HORIZONTAL, sashwidth=5,
                               sashrelief=tk.FLAT, bg="#dddddd")
        paned.pack(side=tk.TOP, fill=tk.BOTH, expand=True, padx=0, pady=0)

        # 左：圖片面板
        left = tk.Frame(paned, width=420)
        left.pack_propagate(False)
        paned.add(left, stretch="never", minsize=280)
        self._build_image_panel(left)

        # 右：文字面板
        right = tk.Frame(paned)
        paned.add(right, stretch="always", minsize=380)
        self._build_text_panel(right)

    def _build_image_panel(self, parent):
        """左側：截圖 Canvas（帶捲軸）+ 生成截圖按鈕。"""
        lf = tk.LabelFrame(parent, text="題目截圖", font=_FONT_UI,
                            padx=4, pady=4)
        lf.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)

        # Canvas + Scrollbars
        canvas_frame = tk.Frame(lf)
        canvas_frame.pack(fill=tk.BOTH, expand=True)

        h_scroll = tk.Scrollbar(canvas_frame, orient=tk.HORIZONTAL)
        v_scroll = tk.Scrollbar(canvas_frame, orient=tk.VERTICAL)
        self.canvas = tk.Canvas(canvas_frame, bg="#eeeeee",
                                xscrollcommand=h_scroll.set,
                                yscrollcommand=v_scroll.set,
                                cursor="crosshair")
        h_scroll.config(command=self.canvas.xview)
        v_scroll.config(command=self.canvas.yview)

        v_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        h_scroll.pack(side=tk.BOTTOM, fill=tk.X)
        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        # 圖片 placeholder
        self._canvas_img_id = self.canvas.create_text(
            200, 150, text="（尚無截圖）", fill="#aaaaaa",
            font=("Microsoft JhengHei", 11))

        # 生成截圖按鈕
        self.btn_crop = tk.Button(lf, text="生成 / 重新截圖", font=_FONT_UI,
                                  command=self._on_generate_crop,
                                  state=tk.DISABLED)
        self.btn_crop.pack(side=tk.BOTTOM, pady=(4, 0))

    def _build_text_panel(self, parent):
        """右側：原始 OCR（唯讀）+ 可編輯題幹 + 選項區（選擇題專用）。"""
        # 上：原始 OCR
        lf_raw = tk.LabelFrame(parent, text="原始 OCR（Marker 輸出，供對照）",
                                font=_FONT_UI, padx=4, pady=4)
        lf_raw.pack(fill=tk.BOTH, expand=False, padx=6, pady=(6, 3))

        self.raw_text = scrolledtext.ScrolledText(
            lf_raw, height=4, wrap=tk.WORD,
            font=_FONT_RAW, bg="#f5f5f5", fg="#444444",
            relief=tk.FLAT, state=tk.DISABLED,
        )
        self.raw_text.pack(fill=tk.BOTH, expand=True)

        # 中：可編輯題幹
        lf_edit = tk.LabelFrame(parent, text="最終題幹（可修改，確認後寫回資料庫）",
                                 font=_FONT_UI, padx=4, pady=4)
        lf_edit.pack(fill=tk.BOTH, expand=False, padx=6, pady=(3, 3))

        self.edit_text = tk.Text(
            lf_edit, height=6, wrap=tk.WORD,
            font=_FONT_UI, bg="white",
            relief=tk.SUNKEN, bd=1,
        )
        edit_scroll = tk.Scrollbar(lf_edit, command=self.edit_text.yview)
        self.edit_text.configure(yscrollcommand=edit_scroll.set)
        edit_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.edit_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.edit_text.bind("<<Modified>>", self._on_stem_modified)

        # 下：選項區（選擇題）/ 子題區（非選擇題群組）
        lf_opts = tk.LabelFrame(parent, text="選項（選擇題）",
                                 font=_FONT_UI, padx=4, pady=4)
        lf_opts.pack(fill=tk.BOTH, expand=False, padx=6, pady=(3, 3))
        self._lf_opts = lf_opts   # 保留引用供動態改標題

        self._opts_inner = tk.Frame(lf_opts)
        self._opts_inner.pack(fill=tk.BOTH, expand=True)

        # 次下：答案鍵標記（選擇題專用，動態顯示/隱藏）
        self._lf_answer = tk.LabelFrame(parent, text="答案鍵標記（選擇題）",
                                         font=_FONT_UI, padx=4, pady=4)
        # 不在此 pack，由 _show_answer_key_section 動態控制顯示
        self._answer_inner = tk.Frame(self._lf_answer)
        self._answer_inner.pack(fill=tk.X)

        # 最下：即時預覽（LaTeX 轉換後的可閱讀形式）
        self._lf_preview = tk.LabelFrame(parent, text="預覽（LaTeX 已轉換）",
                                          font=_FONT_UI, padx=4, pady=4)
        self._lf_preview.pack(fill=tk.BOTH, expand=True, padx=6, pady=(3, 6))
        lf_preview = self._lf_preview

        self.preview_text = scrolledtext.ScrolledText(
            lf_preview, height=4, wrap=tk.WORD,
            font=_FONT_UI, bg="#f0f8f0", fg="#222222",
            state=tk.DISABLED, relief=tk.FLAT,
        )
        self.preview_text.pack(fill=tk.BOTH, expand=True)

    def _build_bottom(self):
        """底部按鈕列：確認審核 + 跳過 + 進度 + 狀態列。"""
        tk.Frame(self, height=1, bg="#cccccc").pack(fill=tk.X)
        bar = tk.Frame(self, padx=8, pady=5)
        bar.pack(side=tk.BOTTOM, fill=tk.X)

        self.btn_confirm = tk.Button(
            bar, text="✓ 確認審核", font=_FONT_BOLD, width=12,
            bg="#27ae60", fg="white",
            command=self._confirm, state=tk.DISABLED,
        )
        self.btn_confirm.pack(side=tk.LEFT, padx=(0, 6))

        self.btn_skip = tk.Button(
            bar, text="→ 跳過", font=_FONT_UI, width=8,
            command=self._skip, state=tk.DISABLED,
        )
        self.btn_skip.pack(side=tk.LEFT, padx=(0, 16))

        self.progress_label = tk.Label(bar, text="待審 — / 已審 —",
                                       font=_FONT_UI, fg="#555555")
        self.progress_label.pack(side=tk.LEFT, padx=(0, 12))

        tk.Label(bar, textvariable=self.status_var,
                 font=_FONT_UI, anchor=tk.W).pack(side=tk.LEFT, fill=tk.X, expand=True)

    # ─────────────────────────────────────────────────────────────────────────
    # 資料庫操作
    # ─────────────────────────────────────────────────────────────────────────

    def _load_db(self):
        """載入資料庫，填充試卷 Combobox，套用篩選並顯示第一題。"""
        db_path = self.db_path_var.get().strip()
        if not os.path.exists(db_path):
            self._set_status("❌ 找不到資料庫檔案")
            return

        # 關閉舊連線
        if self._conn:
            try:
                self._conn.close()
            except Exception:
                pass

        try:
            self._conn = sqlite3.connect(db_path)
            self._conn.row_factory = sqlite3.Row
            self._conn.execute("PRAGMA foreign_keys = ON")

            # Phase 8 欄位 migration（冪等，對舊 DB 自動補欄位）
            for _sql in [
                "ALTER TABLE questions ADD COLUMN correct_answer TEXT",
                "ALTER TABLE questions ADD COLUMN answer_verify_status INTEGER DEFAULT 0",
                "ALTER TABLE questions ADD COLUMN answer_verify_note TEXT",
                "ALTER TABLE options ADD COLUMN corrected_text TEXT",
            ]:
                try:
                    self._conn.execute(_sql)
                except sqlite3.OperationalError:
                    pass  # 欄位已存在
            self._conn.commit()

            # 填充試卷 Combobox
            src_rows = self._conn.execute(
                "SELECT DISTINCT source_file FROM exam_sources ORDER BY source_file"
            ).fetchall()
            self._source_files = [r[0] for r in src_rows]
            self.source_combo["values"] = ["全部"] + self._source_files
            self.source_var.set("全部")

        except sqlite3.OperationalError as e:
            if self._conn:
                try:
                    self._conn.close()
                except Exception:
                    pass
            self._conn = None
            msg = "資料庫結構不符，請重新執行入庫流程" if "no such table" in str(e) else str(e)
            self._set_status(f"❌ 資料庫錯誤：{msg}")
            messagebox.showerror("資料庫錯誤", msg)
            return
        except Exception as e:
            if self._conn:
                try:
                    self._conn.close()
                except Exception:
                    pass
            self._conn = None
            self._set_status(f"❌ 無法開啟資料庫：{e}")
            messagebox.showerror("資料庫錯誤", str(e))
            return

        # 套用初始篩選（include_reviewed=False, source=全部）
        self._apply_filter()

    def _apply_filter(self, *_):
        """依目前 source_var / include_reviewed_var 重新查詢並刷新介面。"""
        if self._conn is None:
            return

        conditions: list[str] = []
        params:     list      = []

        # 子題永遠不出現在導覽列；由父題群組面板展開顯示
        conditions.append("q.parent_id IS NULL")

        src = self.source_var.get()
        if src != "全部":
            conditions.append("s.source_file = ?")
            params.append(src)

        if not self.include_reviewed_var.get():
            conditions.append("q.review_status < 2")

        where = ("WHERE " + " AND ".join(conditions)) if conditions else ""
        sql = f"""
            SELECT q.id, q.question_no, q.section_id, q.section_label,
                   q.question_type, q.page, q.stem_text, q.raw_stem_text,
                   q.has_review, q.arbiter_confidence, q.review_status,
                   q.review_priority, q.crop_path,
                   q.correct_answer, q.answer_verify_status, q.answer_verify_note,
                   s.source_file, s.source_version, s.run_dir, s.json_path
            FROM questions q
            JOIN exam_sources s ON s.id = q.source_id
            {where}
            ORDER BY
                CASE WHEN q.answer_verify_status IN (2, 3) THEN 0 ELSE 1 END ASC,
                q.review_priority DESC, q.id ASC
        """
        try:
            rows = self._conn.execute(sql, params).fetchall()
            self._questions = [dict(r) for r in rows]
        except Exception as e:
            self._set_status(f"❌ 篩選錯誤：{e}")
            return

        self._current_idx = 0
        self._update_progress()

        if self._questions:
            self._show_question(0)
            self._set_status(f"篩選完成 — 顯示 {len(self._questions)} 道題目")
        else:
            self._clear_panels("目前篩選條件下無題目")
            self._set_status("目前篩選條件下無符合的題目")

    def _load_options(self, question_id: int, question_type: str | None):
        """
        依題型載入選項／子題至 _opts_inner：
        - 選擇題（choice）：從 DB 查 options，建立可編輯 Text 列
        - 非選擇題群組（open）：從 DB 查子題，建立可編輯子題 Text 列
        - 其他題型：顯示灰色提示，不產生可編輯欄位
        """
        # 清除現有子元件與資料
        for w in self._opts_inner.winfo_children():
            w.destroy()
        self._option_data = []
        self._subquestion_data = []

        if question_type == 'choice':
            self._lf_opts.configure(text="選項（選擇題）")
            self._load_choice_options(question_id)

        elif question_type == 'open':
            # 非選擇題父題 — 載入子題（open_subquestion）
            self._lf_opts.configure(text="子題（非選擇題）")
            self._load_subquestion_widgets(question_id)

        else:
            self._lf_opts.configure(text="選項（選擇題）")
            tk.Label(
                self._opts_inner,
                text="（本題為非選擇題，無選項）",
                font=_FONT_UI, fg="#aaaaaa",
            ).pack(pady=20)

    def _load_choice_options(self, question_id: int):
        """載入選擇題選項（含 corrected_text diff 顯示）。"""
        self._option_choice_vars = {}
        self._option_manual_entries = {}
        try:
            rows = self._conn.execute(
                "SELECT id, label, option_text, corrected_text FROM options "
                "WHERE question_id = ? ORDER BY label",
                (question_id,),
            ).fetchall()
        except Exception as e:
            tk.Label(self._opts_inner, text=f"查詢選項失敗：{e}",
                     font=_FONT_UI, fg="#cc0000").pack(pady=10)
            return

        if not rows:
            tk.Label(
                self._opts_inner,
                text="（選擇題但資料庫中無選項記錄）",
                font=_FONT_UI, fg="#aaaaaa",
            ).pack(pady=20)
            return

        # 取得目前題目的 answer_verify_note（用於決定 diff UI 預設值）
        verify_note: dict = {}
        if self._questions:
            q = self._questions[self._current_idx]
            try:
                verify_note = json.loads(q.get("answer_verify_note") or "{}")
            except Exception:
                pass

        for row in rows:
            opt_id        = row[0]
            label         = row[1] or "?"
            opt_text      = row[2] or ""
            corrected_txt = row[3]  # None 或字串

            row_frame = tk.Frame(self._opts_inner)
            row_frame.pack(fill=tk.X, padx=2, pady=2)

            tk.Label(row_frame, text=f"{label}:", font=_FONT_BOLD,
                     width=3, anchor=tk.E).pack(side=tk.LEFT)

            if corrected_txt:
                # ── diff 模式：顯示原始 / AI建議 / 手動 三選一 ──
                confidence = verify_note.get("confidence", 0.0)
                auto_suggest = confidence >= 0.80
                choice_var = tk.StringVar(value="corrected" if auto_suggest else "original")
                self._option_choice_vars[opt_id] = choice_var

                diff_frame = tk.Frame(row_frame)
                diff_frame.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(4, 0))

                tk.Radiobutton(
                    diff_frame, text=f"原始：{opt_text}",
                    variable=choice_var, value="original",
                    font=_FONT_UI,
                ).pack(side=tk.LEFT, padx=(0, 6))

                conf_str = f"（{confidence:.0%}）" if confidence else ""
                tk.Radiobutton(
                    diff_frame,
                    text=f"AI建議：{corrected_txt}{conf_str}",
                    variable=choice_var, value="corrected",
                    font=_FONT_UI, foreground="#1a7abf",
                ).pack(side=tk.LEFT, padx=(0, 6))

                tk.Radiobutton(
                    diff_frame, text="手動：",
                    variable=choice_var, value="manual",
                    font=_FONT_UI,
                ).pack(side=tk.LEFT)

                manual_entry = tk.Entry(diff_frame, width=16, font=_FONT_UI)
                manual_entry.pack(side=tk.LEFT, padx=(2, 0))
                self._option_manual_entries[opt_id] = manual_entry

                self._option_data.append({
                    'id': opt_id, 'label': label, 'widget': None,
                    'has_diff': True, 'opt_text': opt_text, 'corrected_txt': corrected_txt,
                })
            else:
                # ── 一般可編輯模式 ──
                txt = tk.Text(row_frame, height=2, wrap=tk.WORD,
                              font=_FONT_UI, bg="white",
                              relief=tk.SUNKEN, bd=1)
                sc = tk.Scrollbar(row_frame, command=txt.yview)
                txt.configure(yscrollcommand=sc.set)
                sc.pack(side=tk.RIGHT, fill=tk.Y)
                txt.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(4, 0))
                txt.insert(tk.END, opt_text)
                txt.bind("<<Modified>>", self._on_opt_modified)

                self._option_data.append({'id': opt_id, 'label': label, 'widget': txt, 'has_diff': False})

    def _load_subquestion_widgets(self, parent_id: int):
        """載入非選擇題父題的所有子題，建立可編輯文字框。"""
        try:
            rows = self._conn.execute(
                "SELECT id, subquestion_no, stem_text FROM questions "
                "WHERE parent_id = ? ORDER BY subquestion_no",
                (parent_id,),
            ).fetchall()
        except Exception as e:
            tk.Label(self._opts_inner, text=f"查詢子題失敗：{e}",
                     font=_FONT_UI, fg="#cc0000").pack(pady=10)
            return

        if not rows:
            tk.Label(
                self._opts_inner,
                text="（未找到子題資料）",
                font=_FONT_UI, fg="#aaaaaa",
            ).pack(pady=20)
            return

        for row in rows:
            sq_id    = row[0]
            sq_no    = row[1]
            sq_text  = row[2] or ""

            sq_frame = tk.Frame(self._opts_inner, pady=3)
            sq_frame.pack(fill=tk.X, padx=2)

            tk.Label(sq_frame, text=f"({sq_no})", font=_FONT_BOLD,
                     width=4, anchor=tk.NE, fg="#1a5276").pack(side=tk.LEFT, anchor=tk.N, pady=2)

            txt = tk.Text(sq_frame, height=3, wrap=tk.WORD,
                          font=_FONT_UI, bg="#fff8e7",
                          relief=tk.SUNKEN, bd=1)
            sc = tk.Scrollbar(sq_frame, command=txt.yview)
            txt.configure(yscrollcommand=sc.set)
            sc.pack(side=tk.RIGHT, fill=tk.Y)
            txt.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(4, 0))
            txt.insert(tk.END, sq_text)
            txt.bind("<<Modified>>", self._on_opt_modified)

            self._subquestion_data.append({'id': sq_id, 'subq_no': sq_no, 'widget': txt})

    def _show_answer_key_section(self, q: dict):
        """顯示或隱藏答案鍵 LabelFrame（只對 choice 題顯示）。"""
        # 清除舊內容
        for w in self._answer_inner.winfo_children():
            w.destroy()
        self._answer_var = None

        if q.get("question_type") != "choice":
            self._lf_answer.pack_forget()
            return

        self._lf_answer.pack(fill="x", padx=6, pady=(3, 0), before=self._lf_preview)

        # 答案選鈕 A/B/C/D
        self._answer_var = tk.StringVar(value=q.get("correct_answer") or "")

        btn_frame = tk.Frame(self._answer_inner)
        btn_frame.pack(side=tk.LEFT)
        for lbl in ["A", "B", "C", "D"]:
            tk.Radiobutton(
                btn_frame, text=lbl, variable=self._answer_var, value=lbl,
                font=_FONT_UI,
            ).pack(side=tk.LEFT, padx=6)

        # 驗證狀態顯示
        status = q.get("answer_verify_status") or 0
        status_text  = {0: "未驗證", 1: "✓ 通過", 2: "AI標記疑慮", 3: "結構錯誤"}
        status_color = {0: "gray",  1: "#27ae60", 2: "orange",      3: "red"}
        tk.Label(
            self._answer_inner,
            text=status_text.get(status, ""),
            foreground=status_color.get(status, "gray"),
            font=_FONT_UI,
        ).pack(side=tk.LEFT, padx=12)

    # ─────────────────────────────────────────────────────────────────────────
    # 即時預覽
    # ─────────────────────────────────────────────────────────────────────────

    def _on_stem_modified(self, event=None):
        """題幹編輯框修改時觸發——重置 modified flag 並排程預覽更新。"""
        self.edit_text.edit_modified(False)   # 必須重置，否則只觸發一次
        self.after_idle(self._update_preview)

    def _on_opt_modified(self, event=None):
        """選項 Text 修改時觸發——重置 flag 並排程預覽更新。"""
        if event and event.widget.winfo_exists():
            event.widget.edit_modified(False)
        self.after_idle(self._update_preview)

    def _update_preview(self):
        """讀取 edit_text + 選項/子題，套用 latex_to_unicode，寫入 preview_text。"""
        try:
            lines: list[str] = []

            # 題幹（父題引導文或一般題幹）
            stem_raw   = self.edit_text.get("1.0", tk.END).strip()
            stem_clean = _STEM_PREFIX_RE.sub('', stem_raw)
            lines.append(latex_to_unicode(stem_clean) or "（空）")

            # 選擇題選項
            if self._option_data:
                lines.append("")
                for opt in self._option_data:
                    if opt.get('has_diff'):
                        # diff 模式：從 choice_var 判斷顯示哪個版本
                        cv = self._option_choice_vars.get(opt['id'])
                        choice = cv.get() if cv else "original"
                        if choice == "corrected":
                            text = opt.get('corrected_txt', '')
                        elif choice == "manual":
                            me = self._option_manual_entries.get(opt['id'])
                            text = me.get().strip() if me else opt.get('opt_text', '')
                        else:
                            text = opt.get('opt_text', '')
                        opt_clean = _OPT_PREFIX_RE.sub('', text)
                        lines.append(f"({opt['label']})  {latex_to_unicode(opt_clean)}")
                    elif opt.get('widget') and opt['widget'].winfo_exists():
                        opt_raw   = opt['widget'].get("1.0", tk.END).strip()
                        opt_clean = _OPT_PREFIX_RE.sub('', opt_raw)
                        lines.append(f"({opt['label']})  {latex_to_unicode(opt_clean)}")

            # 非選擇題子題（群組父題展開）
            if self._subquestion_data:
                lines.append("")
                for sq in self._subquestion_data:
                    if not sq['widget'].winfo_exists():
                        continue
                    sq_raw   = sq['widget'].get("1.0", tk.END).strip()
                    sq_clean = _STEM_PREFIX_RE.sub('', sq_raw)
                    lines.append(f"({sq['subq_no']})  {latex_to_unicode(sq_clean)}")

            result = "\n".join(lines)
            self.preview_text.configure(state=tk.NORMAL)
            self.preview_text.delete("1.0", tk.END)
            self.preview_text.insert(tk.END, result)
            self.preview_text.configure(state=tk.DISABLED)
        except tk.TclError:
            pass  # 切題時 widget 短暫不存在，靜默忽略

    def _confirm(self):
        """確認審核：寫回 stem_text + options + review_status=2，前進下一題。"""
        if not self._questions:
            return
        q    = self._questions[self._current_idx]
        text = self.edit_text.get("1.0", tk.END).strip()

        if not text:
            messagebox.showwarning("確認失敗", "題幹文字不可為空，請至少保留一個字元。")
            return

        was_reviewed = (q['review_status'] == 2)

        try:
            # 寫回 correct_answer（若有答案鍵 UI）
            if self._answer_var is not None:
                answer = self._answer_var.get().strip()
                if answer:
                    self._conn.execute(
                        "UPDATE questions SET correct_answer=? WHERE id=?",
                        (answer, q['id']),
                    )

            self._conn.execute(
                "UPDATE questions SET stem_text = ?, review_status = 2 WHERE id = ?",
                (text, q['id']),
            )
            # 選擇題選項
            for opt in self._option_data:
                if opt.get('has_diff'):
                    # diff 模式：根據 choice_var 決定 corrected_text
                    cv = self._option_choice_vars.get(opt['id'])
                    choice = cv.get() if cv else "original"
                    if choice == "original":
                        self._conn.execute(
                            "UPDATE options SET corrected_text=NULL WHERE id=?",
                            (opt['id'],),
                        )
                    elif choice == "manual":
                        me = self._option_manual_entries.get(opt['id'])
                        manual_val = me.get().strip() if me else ""
                        if manual_val:
                            self._conn.execute(
                                "UPDATE options SET corrected_text=? WHERE id=?",
                                (manual_val, opt['id']),
                            )
                    # "corrected" → 保留 corrected_text 不動
                else:
                    opt_text = opt['widget'].get("1.0", tk.END).strip()
                    self._conn.execute(
                        "UPDATE options SET option_text = ? WHERE id = ?",
                        (opt_text, opt['id']),
                    )
            # 非選擇題子題（群組父題：一併寫回各子題 stem_text + review_status=2）
            for sq in self._subquestion_data:
                sq_text = sq['widget'].get("1.0", tk.END).strip()
                self._conn.execute(
                    "UPDATE questions SET stem_text = ?, review_status = 2 WHERE id = ?",
                    (sq_text, sq['id']),
                )
            self._conn.commit()
        except Exception as e:
            messagebox.showerror("寫入失敗", str(e))
            return

        # 更新 in-memory 避免重新查詢
        self._questions[self._current_idx] = dict(q) | {'stem_text': text, 'review_status': 2}
        action = "更新" if was_reviewed else "審核"
        self._set_status(f"✓ 已{action} Q{q['question_no'] or '?'}（id={q['id']}）")
        self._update_progress()

        if self.include_reviewed_var.get():
            # 包含已審核模式：題目留在清單，移至下一題（環形）
            if len(self._questions) > 1:
                self._show_question((self._current_idx + 1) % len(self._questions))
        else:
            # 只顯示未審核模式：題目移出清單
            self._questions.pop(self._current_idx)
            if not self._questions:
                self._clear_panels("所有題目已審核完成 🎉")
                done = self._conn.execute(
                    "SELECT COUNT(*) FROM questions WHERE review_status = 2"
                ).fetchone()[0]
                self._set_status(f"全部審核完成！共 {done} 道題目已審核。")
            else:
                new_idx = min(self._current_idx, len(self._questions) - 1)
                self._show_question(new_idx)

    def _skip(self):
        """跳過：不修改 DB，移至下一題（若已是最後一題則回到第一題）。"""
        if not self._questions:
            return
        total = len(self._questions)
        next_idx = (self._current_idx + 1) % total
        self._show_question(next_idx)
        self._set_status("已跳過，前往下一題")

    # ─────────────────────────────────────────────────────────────────────────
    # 顯示邏輯
    # ─────────────────────────────────────────────────────────────────────────

    def _show_question(self, idx: int):
        """顯示指定索引的題目（導航 + 文字兩區 + 截圖）。"""
        self._current_idx = idx
        q     = self._questions[idx]
        total = len(self._questions)

        # ── 導航列 ──
        self.nav_label.configure(text=f"{idx + 1} / {total}")
        self.btn_prev.configure(state=tk.NORMAL if total > 1 else tk.DISABLED)
        self.btn_next.configure(state=tk.NORMAL if total > 1 else tk.DISABLED)
        self.btn_confirm.configure(state=tk.NORMAL)
        self.btn_skip.configure(state=tk.NORMAL)
        self.btn_crop.configure(state=tk.NORMAL if _FITZ_OK else tk.DISABLED)

        # ── 來源資訊標籤 ──
        conf = q['arbiter_confidence']
        conf_str = f"{conf:.2f}" if conf is not None else "N/A"
        source_str = q.get('arbiter_chosen_source') or "—"
        self.info_label.configure(
            text=(
                f"{q.get('source_file') or '?'}  頁{q.get('page') or '?'}"
                f"  Q{q.get('question_no') or '?'}"
                f"  【{q.get('section_label') or ''}】"
                f"    信心度: {conf_str}  |  來源: {source_str}"
            )
        )

        # ── 原始 OCR 區（唯讀灰色） ──
        raw = latex_to_unicode(
            _STEM_PREFIX_RE.sub('', (q.get('raw_stem_text') or '').strip())
        ) or "（無原始 OCR 記錄）"
        self.raw_text.configure(state=tk.NORMAL)
        self.raw_text.delete("1.0", tk.END)
        self.raw_text.insert(tk.END, raw)
        self.raw_text.configure(state=tk.DISABLED)

        # ── 可編輯題幹區 ──
        stem = (q.get('stem_text') or '').strip()
        self.edit_text.delete("1.0", tk.END)
        self.edit_text.insert(tk.END, stem)

        # ── 選項 ──
        self._load_options(q['id'], q.get('question_type'))

        # ── 答案鍵 ──
        self._show_answer_key_section(q)

        # ── 截圖 ──
        self._load_or_generate_crop(q)

        # ── 預覽（初始渲染） ──
        self._update_preview()

    def _clear_panels(self, msg: str = ""):
        """清空兩側面板（無題目時呼叫）。"""
        self.nav_label.configure(text="— / —")
        self.info_label.configure(text="")
        self.btn_prev.configure(state=tk.DISABLED)
        self.btn_next.configure(state=tk.DISABLED)
        self.btn_confirm.configure(state=tk.DISABLED)
        self.btn_skip.configure(state=tk.DISABLED)
        self.btn_crop.configure(state=tk.DISABLED)

        self.raw_text.configure(state=tk.NORMAL)
        self.raw_text.delete("1.0", tk.END)
        self.raw_text.configure(state=tk.DISABLED)
        self.edit_text.delete("1.0", tk.END)

        # 清空選項／子題區
        for w in self._opts_inner.winfo_children():
            w.destroy()
        self._option_data = []
        self._subquestion_data = []
        self._option_choice_vars = {}
        self._option_manual_entries = {}
        self._answer_var = None
        if self._lf_opts:
            self._lf_opts.configure(text="選項（選擇題）")
        if self._lf_answer:
            self._lf_answer.pack_forget()
            for w in self._answer_inner.winfo_children():
                w.destroy()
        if msg:
            tk.Label(self._opts_inner, text="（無題目）",
                     font=_FONT_UI, fg="#aaaaaa").pack(pady=20)

        # 清空預覽區
        self.preview_text.configure(state=tk.NORMAL)
        self.preview_text.delete("1.0", tk.END)
        self.preview_text.configure(state=tk.DISABLED)

        self._set_canvas_text(msg)

    def _prev(self):
        if self._questions:
            self._show_question((self._current_idx - 1) % len(self._questions))

    def _next(self):
        if self._questions:
            self._show_question((self._current_idx + 1) % len(self._questions))

    # ─────────────────────────────────────────────────────────────────────────
    # 截圖邏輯
    # ─────────────────────────────────────────────────────────────────────────

    def _load_or_generate_crop(self, q: dict):
        """若 crop_path 已存在就直接顯示；否則嘗試自動生成（靜默失敗）。"""
        crop_path = q.get('crop_path')
        if crop_path and os.path.exists(crop_path):
            self._display_image(crop_path)
            return

        # 嘗試自動生成
        if not _FITZ_OK:
            self._set_canvas_text("（需安裝 PyMuPDF 才能生成截圖）")
            return

        generated = self._generate_crop(q)
        if generated:
            self._display_image(generated)
        else:
            self._set_canvas_text("（截圖不可用 — 可按「生成截圖」手動觸發）")

    def _on_generate_crop(self):
        """「生成/重新截圖」按鈕：強制重新生成當前題目截圖。"""
        if not self._questions:
            return
        q = self._questions[self._current_idx]
        self._set_status("正在生成截圖...")
        self.update_idletasks()
        path = self._generate_crop(q, force=True)
        if path:
            self._display_image(path)
            self._set_status("截圖已生成")
        else:
            self._set_status("❌ 截圖失敗，請確認 PDF 目錄與 JSON 路徑")

    def _generate_crop(self, q: dict, force: bool = False) -> str | None:
        """
        從 question_entities.json + PDF 生成題目截圖，儲存並寫回 DB。

        Returns:
            成功時回傳 PNG 路徑字串；失敗時回傳 None。
        """
        if not _FITZ_OK:
            return None

        # ── 解析 json_path ──
        json_path = q.get('json_path') or ''
        # json_path 可能是絕對路徑或相對路徑
        if not os.path.isabs(json_path):
            json_path = os.path.join(_PROJECT_ROOT, json_path)
        if not os.path.exists(json_path):
            return None

        try:
            with open(json_path, encoding='utf-8') as f:
                entities = json.load(f)
        except Exception:
            return None

        # ── 找到對應的 entity ──
        target_qno = q.get('question_no')
        target_sid = q.get('section_id')
        is_group   = (q.get('question_type') == 'open')  # 非選擇題群組父題

        # 父題實體匹配：subquestion_no is None 且 question_no / section_id 吻合
        entity = None
        for e in entities:
            if (e.get('question_no') == target_qno and
                    e.get('section_id') == target_sid and
                    e.get('subquestion_no') is None):
                entity = e
                break
        if entity is None:
            return None

        # ── 收集所有相關 bbox ──
        bboxes: list[list[float]] = []

        def _add_entity_bboxes(ent: dict):
            for b in [ent.get('stem') or {}] + ent.get('continuations', []) + ent.get('options', []):
                if b and b.get('bbox'):
                    bboxes.append(b['bbox'])

        _add_entity_bboxes(entity)

        # 群組父題：額外收集所有子題 entity 的 bbox（以呈現完整題組）
        if is_group:
            for e in entities:
                if (e.get('parent_question_no') == target_qno and
                        e.get('section_id') == target_sid):
                    _add_entity_bboxes(e)

        if not bboxes:
            return None

        # bbox 聯集
        x0 = min(b[0] for b in bboxes)
        y0 = min(b[1] for b in bboxes)
        x1 = max(b[2] for b in bboxes)
        y1 = max(b[3] for b in bboxes)

        # ── 找 PDF ──
        pdf_dir = self.pdf_dir_var.get().strip()
        source_file = q.get('source_file') or ''
        pdf_path = os.path.join(pdf_dir, source_file)

        if not os.path.exists(pdf_path):
            # 備援：往一級子目錄搜尋（例如 data/input/會考題本/113P_Math.pdf）
            try:
                for entry in os.scandir(pdf_dir):
                    if entry.is_dir():
                        candidate = os.path.join(entry.path, source_file)
                        if os.path.exists(candidate):
                            pdf_path = candidate
                            break
            except OSError:
                pass

        if not os.path.exists(pdf_path):
            return None

        # ── 截圖 ──
        try:
            doc  = fitz.open(pdf_path)
            page_no = (q.get('page') or 1) - 1
            if page_no < 0 or page_no >= len(doc):
                doc.close()
                return None

            page = doc[page_no]
            pw, ph = page.rect.width, page.rect.height
            pad = CROP_PADDING
            clip = fitz.Rect(
                max(x0 - pad, 0), max(y0 - pad, 0),
                min(x1 + pad, pw), min(y1 + pad, ph),
            )
            pix = page.get_pixmap(matrix=fitz.Matrix(CROP_SCALE, CROP_SCALE), clip=clip)
            doc.close()
        except Exception:
            return None

        # ── 儲存 PNG ──
        os.makedirs(CROP_SAVE_DIR, exist_ok=True)
        save_path = os.path.join(CROP_SAVE_DIR, f"crop_{q['id']}.png")
        try:
            pix.save(save_path)
        except Exception:
            return None

        # ── 回寫 DB ──
        try:
            self._conn.execute(
                "UPDATE questions SET crop_path = ? WHERE id = ?",
                (save_path, q['id']),
            )
            self._conn.commit()
            self._questions[self._current_idx]['crop_path'] = save_path
        except Exception:
            pass  # 截圖已儲存，DB 回寫失敗不致命

        return save_path

    def _display_image(self, png_path: str):
        """將 PNG 讀入 PhotoImage 並顯示於 Canvas。"""
        try:
            with open(png_path, 'rb') as f:
                png_bytes = f.read()
            b64 = base64.b64encode(png_bytes).decode()
            photo = tk.PhotoImage(data=b64)
        except Exception:
            self._set_canvas_text("（截圖讀取失敗）")
            return

        self._photo = photo  # 保留引用
        self.canvas.delete("all")
        img_id = self.canvas.create_image(0, 0, anchor=tk.NW, image=photo)
        self.canvas.configure(scrollregion=self.canvas.bbox(tk.ALL))
        self._canvas_img_id = img_id

    def _set_canvas_text(self, msg: str):
        """在 Canvas 中央顯示文字佔位（無截圖時）。"""
        self._photo = None
        self.canvas.delete("all")
        self._canvas_img_id = self.canvas.create_text(
            200, 150, text=msg, fill="#888888",
            font=("Microsoft JhengHei", 11), width=350,
        )
        self.canvas.configure(scrollregion=(0, 0, 400, 300))

    # ─────────────────────────────────────────────────────────────────────────
    # 輔助
    # ─────────────────────────────────────────────────────────────────────────

    def _update_progress(self):
        showing = len(self._questions)
        if self._conn:
            done = self._conn.execute(
                "SELECT COUNT(*) FROM questions WHERE review_status = 2"
            ).fetchone()[0]
        else:
            done = 0
        self.progress_label.configure(
            text=f"顯示 {showing} 題 / 已審（DB）{done} 題"
        )

    def _set_status(self, msg: str):
        self.status_var.set(msg)

    def _browse_db(self):
        path = filedialog.askopenfilename(
            title="選擇 SQLite 資料庫",
            filetypes=[("SQLite", "*.db"), ("所有檔案", "*.*")],
            initialdir=os.path.dirname(self.db_path_var.get()),
        )
        if path:
            self.db_path_var.set(path)

    def _browse_pdf_dir(self):
        path = filedialog.askdirectory(
            title="選擇 PDF 所在目錄",
            initialdir=self.pdf_dir_var.get(),
        )
        if path:
            self.pdf_dir_var.set(path)

    def _on_close(self):
        if self._conn:
            try:
                self._conn.close()
            except Exception:
                pass
        self.destroy()


# ── 入口 ──────────────────────────────────────────────────────────────────────

if __name__ == '__main__':
    ReviewApp().mainloop()
