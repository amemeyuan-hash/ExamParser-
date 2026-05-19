from __future__ import annotations

import os
import sqlite3
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

# ── 路徑設定 ──────────────────────────────────────────────────────────────────
_SRC_DIR     = os.path.dirname(os.path.abspath(__file__))
_PROJECT_ROOT = os.path.dirname(_SRC_DIR)
sys.path.insert(0, _SRC_DIR)

DEFAULT_DB = os.path.join(_PROJECT_ROOT, "data", "database", "exam_test.db")

_FONT_UI   = ("Microsoft JhengHei", 10)
_FONT_BOLD = ("Microsoft JhengHei", 10, "bold")
_FONT_SM   = ("Microsoft JhengHei", 9)

_UNGROUPED = "未分組"


# ── Schema migration ──────────────────────────────────────────────────────────

def _ensure_schema(conn: sqlite3.Connection) -> None:
    cols = [r[1] for r in conn.execute("PRAGMA table_info(exam_sources)")]
    if "group_name" not in cols:
        conn.execute("ALTER TABLE exam_sources ADD COLUMN group_name TEXT")
        conn.commit()

    cur = conn.cursor()
    migrations = [
        "ALTER TABLE questions ADD COLUMN correct_answer TEXT",
        "ALTER TABLE questions ADD COLUMN answer_verify_status INTEGER DEFAULT 0",
        "ALTER TABLE questions ADD COLUMN answer_verify_note TEXT",
        "ALTER TABLE options ADD COLUMN corrected_text TEXT",
    ]
    for sql in migrations:
        try:
            cur.execute(sql)
        except sqlite3.OperationalError:
            pass  # 欄位已存在，忽略
    conn.commit()


# ── 主視窗 ────────────────────────────────────────────────────────────────────

class DbManagerApp(tk.Tk):

    def __init__(self) -> None:
        super().__init__()
        self.title("ExamParser — 資料庫管理員")
        self.geometry("820x520")
        self.minsize(640, 400)
        self._conn: sqlite3.Connection | None = None

        self._db_var = tk.StringVar(value=DEFAULT_DB)
        self._status_var = tk.StringVar(value="就緒")

        self._build_top()
        self._build_main()
        self._build_bottom()

        # 若預設 DB 存在，自動載入
        if os.path.exists(DEFAULT_DB):
            self._load_db()

    # ── 建構 UI ───────────────────────────────────────────────────────────────

    def _build_top(self) -> None:
        top = tk.Frame(self, pady=6, padx=8)
        top.pack(fill="x")

        tk.Label(top, text="資料庫路徑：", font=_FONT_UI).pack(side="left")
        tk.Entry(top, textvariable=self._db_var, font=_FONT_UI, width=52)\
            .pack(side="left", padx=(2, 4))
        tk.Button(top, text="瀏覽", font=_FONT_UI, command=self._browse)\
            .pack(side="left", padx=(0, 4))
        tk.Button(top, text="載入", font=_FONT_BOLD, command=self._load_db,
                  bg="#2e6fd9", fg="white")\
            .pack(side="left")

    def _build_main(self) -> None:
        frame = tk.Frame(self)
        frame.pack(fill="both", expand=True, padx=8, pady=(0, 4))

        columns = ("version", "run_dir", "q_count", "reviewed", "imported_at")
        self._tree = ttk.Treeview(
            frame,
            columns=columns,
            show="tree headings",
            selectmode="extended",
        )

        # 欄位標題與寬度
        self._tree.heading("#0",          text="檔案名稱")
        self._tree.heading("version",     text="版本")
        self._tree.heading("run_dir",     text="場次")
        self._tree.heading("q_count",     text="題數")
        self._tree.heading("reviewed",    text="已審核")
        self._tree.heading("imported_at", text="匯入時間")

        self._tree.column("#0",          width=230, stretch=True)
        self._tree.column("version",     width=70,  stretch=False, anchor="center")
        self._tree.column("run_dir",     width=115, stretch=False)
        self._tree.column("q_count",     width=55,  stretch=False, anchor="center")
        self._tree.column("reviewed",    width=65,  stretch=False, anchor="center")
        self._tree.column("imported_at", width=145, stretch=False)

        # 群組行用粗體區分
        self._tree.tag_configure("group",  font=_FONT_BOLD)
        self._tree.tag_configure("source", font=_FONT_UI)

        vsb = ttk.Scrollbar(frame, orient="vertical", command=self._tree.yview)
        self._tree.configure(yscrollcommand=vsb.set)

        self._tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")

    def _build_bottom(self) -> None:
        bottom = tk.Frame(self, pady=6, padx=8, bd=1, relief="sunken")
        bottom.pack(fill="x", side="bottom")

        tk.Button(
            bottom, text="整批刪除", font=_FONT_BOLD,
            bg="#c0392b", fg="white", command=self._on_delete,
        ).pack(side="left", padx=(0, 6))

        tk.Button(
            bottom, text="設定群組", font=_FONT_UI,
            bg="#2e6fd9", fg="white", command=self._on_set_group,
        ).pack(side="left", padx=(0, 4))

        tk.Button(
            bottom, text="清除群組", font=_FONT_UI,
            command=self._on_clear_group,
        ).pack(side="left", padx=(0, 12))

        tk.Label(bottom, textvariable=self._status_var,
                 font=_FONT_SM, fg="#555555")\
            .pack(side="left")

    # ── 資料庫操作 ────────────────────────────────────────────────────────────

    def _browse(self) -> None:
        path = filedialog.askopenfilename(
            title="選擇資料庫",
            filetypes=[("SQLite DB", "*.db"), ("所有檔案", "*.*")],
        )
        if path:
            self._db_var.set(path)

    def _load_db(self) -> None:
        path = self._db_var.get().strip()
        if not os.path.exists(path):
            messagebox.showerror("錯誤", f"找不到資料庫：{path}")
            return
        try:
            if self._conn:
                self._conn.close()
            self._conn = sqlite3.connect(path)
            self._conn.execute("PRAGMA foreign_keys = ON")
            _ensure_schema(self._conn)
            self._load_data()
        except sqlite3.OperationalError as e:
            msg = "資料庫結構不符，請確認是否為正確的題庫 DB" \
                  if "no such table" in str(e) else str(e)
            messagebox.showerror("資料庫錯誤", msg)
        except Exception as e:
            messagebox.showerror("載入失敗", str(e))

    def _load_data(self) -> None:
        if self._conn is None:
            return

        rows = self._conn.execute("""
            SELECT s.id, s.source_file, s.source_version, s.run_dir,
                   s.group_name, s.imported_at,
                   COUNT(q.id) AS q_count,
                   SUM(CASE WHEN q.review_status = 2 THEN 1 ELSE 0 END) AS reviewed_count
            FROM exam_sources s
            LEFT JOIN questions q ON q.source_id = s.id AND q.parent_id IS NULL
            GROUP BY s.id
            ORDER BY s.group_name NULLS LAST, s.imported_at
        """).fetchall()

        # 清除並重建 Treeview
        for item in self._tree.get_children():
            self._tree.delete(item)

        groups_seen: set[str] = set()
        total_batches = 0
        total_questions = 0

        for src_id, source_file, version, run_dir, group_name, imported_at, \
                q_count, reviewed_count in rows:
            group = group_name or _UNGROUPED
            g_iid = f"group::{group}"

            if g_iid not in groups_seen:
                self._tree.insert(
                    "", "end",
                    iid=g_iid,
                    text=f"📁  {group}",
                    tags=("group",),
                    open=True,
                )
                groups_seen.add(g_iid)

            fname = os.path.basename(source_file) if source_file else "（未知）"
            ts    = (imported_at or "")[:16].replace("T", " ")
            self._tree.insert(
                g_iid, "end",
                iid=f"src::{src_id}",
                text=f"  {fname}",
                values=(
                    version or "",
                    run_dir or "",
                    q_count or 0,
                    reviewed_count or 0,
                    ts,
                ),
                tags=("source",),
            )
            total_batches  += 1
            total_questions += (q_count or 0)

        self._set_status(
            f"共 {total_batches} 個批次，{total_questions} 道頂層題目"
        )

    # ── 取得選中的 source id 清單（排除群組節點）────────────────────────────

    def _get_selected_source_ids(self) -> list[int]:
        ids = []
        for iid in self._tree.selection():
            if iid.startswith("src::"):
                try:
                    ids.append(int(iid[5:]))
                except ValueError:
                    pass
        return ids

    # ── 按鈕動作 ──────────────────────────────────────────────────────────────

    def _on_delete(self) -> None:
        ids = self._get_selected_source_ids()
        if not ids:
            messagebox.showwarning("未選擇", "請先在清單中選取要刪除的批次（可多選）。")
            return

        # 統計將被刪除的題目數
        placeholders = ",".join("?" * len(ids))
        row = self._conn.execute(
            f"SELECT COUNT(*) FROM questions WHERE source_id IN ({placeholders})",
            ids,
        ).fetchone()
        q_total = row[0] if row else 0

        confirmed = messagebox.askyesno(
            "確認刪除",
            f"即將刪除 {len(ids)} 個批次（含 {q_total} 道題目）。\n\n此操作無法復原，確定繼續？",
        )
        if not confirmed:
            return

        self._conn.execute(
            f"DELETE FROM exam_sources WHERE id IN ({placeholders})", ids
        )
        self._conn.commit()
        self._load_data()
        self._set_status(f"已刪除 {len(ids)} 個批次（{q_total} 道題目）")

    def _on_set_group(self) -> None:
        ids = self._get_selected_source_ids()
        if not ids:
            messagebox.showwarning("未選擇", "請先在清單中選取要設定群組的批次。")
            return

        name = simpledialog.askstring(
            "設定群組",
            "請輸入群組名稱（留空以清除群組）：",
            parent=self,
        )
        if name is None:   # 使用者按「取消」
            return

        group_name = name.strip() or None
        placeholders = ",".join("?" * len(ids))
        self._conn.execute(
            f"UPDATE exam_sources SET group_name = ? WHERE id IN ({placeholders})",
            [group_name, *ids],
        )
        self._conn.commit()
        self._load_data()
        label = f"「{group_name}」" if group_name else "（已清除）"
        self._set_status(f"{len(ids)} 個批次的群組已更新為 {label}")

    def _on_clear_group(self) -> None:
        ids = self._get_selected_source_ids()
        if not ids:
            messagebox.showwarning("未選擇", "請先在清單中選取要清除群組的批次。")
            return

        placeholders = ",".join("?" * len(ids))
        self._conn.execute(
            f"UPDATE exam_sources SET group_name = NULL WHERE id IN ({placeholders})",
            ids,
        )
        self._conn.commit()
        self._load_data()
        self._set_status(f"{len(ids)} 個批次已移至「{_UNGROUPED}」")

    # ── 狀態列 ────────────────────────────────────────────────────────────────

    def _set_status(self, msg: str) -> None:
        self._status_var.set(msg)


# ── 入口 ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    app = DbManagerApp()
    app.mainloop()
