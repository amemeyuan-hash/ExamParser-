# src/db_init.py
# Phase 5：SQLite 題庫初始化腳本
#
# 用法：
#   python src/db_init.py                        # 預設建立 data/database/exam_test.db
#   python src/db_init.py --db data/database/exam_test.db
#
# 功能：
#   - 自動建立目標目錄（若不存在）
#   - 建立所有資料表（若已存在則跳過）
#   - 以相對於專案根目錄的路徑運作

import argparse
import os
import sqlite3


# ── Schema DDL ──────────────────────────────────────────────────────────────

DDL = """

-- ============================================================
-- exam_sources：考卷來源（一份 PDF = 一筆）
-- ============================================================
CREATE TABLE IF NOT EXISTS exam_sources (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    source_file     TEXT    NOT NULL,           -- 原始 PDF 檔名，如 "sample2(HA114).pdf"
    source_version  TEXT,                       -- 版型代號，如 "HA114" / "NA114" / "KA114" / "M"
    run_dir         TEXT,                       -- 場次目錄名稱，如 "20260417_01"
    json_path       TEXT,                       -- question_entities.json 相對路徑
    is_test         INTEGER NOT NULL DEFAULT 0, -- 1 = 測試資料（待移除）
    note            TEXT,                       -- 人工備註
    imported_at     TEXT    DEFAULT (datetime('now'))
);

-- ============================================================
-- questions：每一道題目
-- ============================================================
CREATE TABLE IF NOT EXISTS questions (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id               INTEGER NOT NULL REFERENCES exam_sources(id) ON DELETE CASCADE,
    question_no             INTEGER,            -- 題號（從 stem_text 解析，可能為 null）
    section_id              INTEGER NOT NULL DEFAULT 0,  -- assign_section_ids() 的全域遞增編號
    section_label           TEXT    NOT NULL DEFAULT '', -- section 標題文字
    question_type           TEXT,               -- 'choice' | 'open' | 'open_subquestion' | 'fill_in' | 'calculation' | null
    page                    INTEGER,            -- 題幹所在頁（1-indexed）
    stem_text               TEXT,               -- 合併 continuation 後的完整題幹文字
    has_review              INTEGER NOT NULL DEFAULT 0,  -- 0/1，任一 block needs_review=True
    arbiter_chosen_source   TEXT,               -- ocr_original | ocr_corrected | vision_page | vision_question
    arbiter_confidence      REAL,               -- 0.0–1.0，null 表示未進入仲裁流程
    review_status           INTEGER NOT NULL DEFAULT 0, -- 0=未審, 1=AI已校對, 2=人工已確認
    review_priority         REAL,               -- 1 - arbiter_confidence，越低越優先審核
    raw_stem_text           TEXT,               -- Marker 原始 OCR 題幹（校正前，供對照）
    crop_path               TEXT,               -- 題目區域截圖路徑（future review_tool 用，可為 NULL）
    -- Phase 6 新增：非選擇題父子關係
    parent_id               INTEGER REFERENCES questions(id) ON DELETE CASCADE,
                                                -- NULL = 頂層題目；非 NULL = 子題，指向父題 id
    subquestion_no          INTEGER NOT NULL DEFAULT 0,
                                                -- 0 = 一般題目或父題；1/2/3 = 子題序號
    -- Phase 8 新增：答案鍵驗證
    correct_answer          TEXT,               -- 'A'/'B'/'C'/'D'，NULL 表示尚未標記
    answer_verify_status    INTEGER DEFAULT 0,  -- 0=未驗證, 1=通過, 2=AI標記疑慮, 3=規則層結構錯誤
    answer_verify_note      TEXT,               -- AI 問題描述（JSON 字串）
    UNIQUE (source_id, section_id, question_no, subquestion_no)
                                                -- composite key（允許同一 question_no 有多個子題）
);

-- ============================================================
-- options：選擇題選項（A / B / C / D）
-- ============================================================
CREATE TABLE IF NOT EXISTS options (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    question_id     INTEGER NOT NULL REFERENCES questions(id) ON DELETE CASCADE,
    label           TEXT,                       -- 'A' / 'B' / 'C' / 'D'（從 content 解析）
    option_text     TEXT,                       -- 最終文字（corrected_content 優先，否則 content）
    corrected_text  TEXT                        -- AI 推測的完整文字（NULL 表示無修正建議）
);

-- ============================================================
-- assets：圖片與公式（與題目關聯）
-- ============================================================
CREATE TABLE IF NOT EXISTS assets (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    question_id     INTEGER NOT NULL REFERENCES questions(id) ON DELETE CASCADE,
    asset_type      TEXT    NOT NULL,           -- 'figure' | 'equation'
    file_path       TEXT                        -- PNG 相對路徑；equation 則為 LaTeX 字串
);

-- ============================================================
-- Indexes（加速常用查詢）
-- ============================================================
CREATE INDEX IF NOT EXISTS idx_questions_source    ON questions (source_id);
CREATE INDEX IF NOT EXISTS idx_questions_type      ON questions (question_type);
CREATE INDEX IF NOT EXISTS idx_questions_section   ON questions (source_id, section_id);
CREATE INDEX IF NOT EXISTS idx_questions_review    ON questions (review_status, review_priority);
CREATE INDEX IF NOT EXISTS idx_questions_parent    ON questions (parent_id);
CREATE INDEX IF NOT EXISTS idx_options_question    ON options   (question_id);
CREATE INDEX IF NOT EXISTS idx_assets_question     ON assets    (question_id);
"""


# ── 初始化函式 ───────────────────────────────────────────────────────────────

def init_db(db_path: str) -> None:
    """
    建立（或連接）指定路徑的 SQLite 資料庫，執行 DDL 建立所有資料表。
    目標目錄若不存在會自動建立。

    Args:
        db_path: 資料庫檔案路徑（可為相對路徑）。
    """
    # 自動建立目錄
    db_dir = os.path.dirname(db_path)
    if db_dir:
        os.makedirs(db_dir, exist_ok=True)

    conn = sqlite3.connect(db_path)
    try:
        conn.executescript(DDL)
        conn.commit()
        print(f"[db_init] 資料庫初始化完成：{db_path}")
        _print_summary(conn)
    finally:
        conn.close()


def _print_summary(conn: sqlite3.Connection) -> None:
    """列出已建立的資料表與欄位數。"""
    cursor = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
    )
    tables = [row[0] for row in cursor.fetchall()]
    print(f"[db_init] 已建立資料表：{', '.join(tables)}")

    for table in tables:
        cursor = conn.execute(f"PRAGMA table_info({table})")
        cols = cursor.fetchall()
        print(f"  {table:<22} {len(cols)} 欄：{', '.join(c[1] for c in cols)}")


# ── CLI ─────────────────────────────────────────────────────────────────────

def _resolve_path(path: str) -> str:
    """將相對路徑解析為相對於 src/ 的上一層（專案根目錄）。"""
    # __file__ 在 src/ 下；專案根目錄為其 parent
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(project_root, path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="初始化 ExamParser SQLite 題庫")
    parser.add_argument(
        "--db",
        default="data/database/exam_test.db",
        help="資料庫路徑（相對於專案根目錄，預設：data/database/exam_test.db）",
    )
    args = parser.parse_args()

    db_path = _resolve_path(args.db)
    init_db(db_path)
