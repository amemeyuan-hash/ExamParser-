# src/db_importer.py
# Phase 5：將 question_entities.json 匯入 SQLite 題庫
#
# 用法：
#   python src/db_importer.py \
#       --json  data/output/runs/20260417_01/sample2(HA114)/question_entities.json \
#       --db    data/database/exam_test.db \
#       --source-file  "sample2(HA114).pdf" \
#       --source-version HA114 \
#       --run-dir 20260417_01
#
#   加 --test 旗標 → is_test=1（測試資料，之後會移除）
#   加 --note "說明" → 寫入 exam_sources.note

import argparse
import json
import os
import re
import sqlite3
from typing import Optional

from db_init import init_db


# ── 輔助函式 ─────────────────────────────────────────────────────────────────

# 從 section_label 推斷題型
# 注意：「非選擇題-填充」包含「選擇」，必須先比對具體子類型再比對選擇題
_TYPE_MAP = [
    (re.compile(r'填充'),           'fill_in'),
    (re.compile(r'計算'),           'calculation'),
    (re.compile(r'(?<!非)選擇'),    'choice'),   # 負向後視：排除「非選擇」
    (re.compile(r'非選擇'),         'open'),     # 會考非選擇題（父題及子題）
]

def infer_question_type(section_label: str) -> Optional[str]:
    for pattern, qtype in _TYPE_MAP:
        if pattern.search(section_label):
            return qtype
    return None


# 從選項 content 解析標籤（A/B/C/D 或甲乙丙丁）
_LABEL_RE = re.compile(r'^[（(]\s*([A-Da-d甲乙丙丁])\s*[)）]')

def parse_option_label(content: str) -> Optional[str]:
    m = _LABEL_RE.match(content.strip())
    if m:
        return m.group(1).upper() if m.group(1).isascii() else m.group(1)
    return None


def final_text(block: dict) -> Optional[str]:
    """corrected_content 優先；否則 content；均無則 None。"""
    return block.get('corrected_content') or block.get('content') or None


# ── 核心匯入函式 ─────────────────────────────────────────────────────────────

def _insert_one(
    conn: sqlite3.Connection,
    entity: dict,
    source_id: int,
    parent_db_id: Optional[int],
    stats: dict,
) -> Optional[int]:
    """
    插入單一題目至 questions / options / assets。
    回傳 inserted question id；UNIQUE 衝突時回傳 None。
    """
    question_no   = entity.get('question_no')
    subquestion_no = entity.get('subquestion_no')  # None → 轉為 0（一般題目 / 父題）
    subq_int      = subquestion_no if subquestion_no is not None else 0
    section_id    = entity.get('section_id', 0)
    section_label = entity.get('section_label', '')
    page          = entity.get('page')
    stem_text     = entity.get('stem_text') or ''
    has_review    = 1 if entity.get('has_review') else 0

    # 推斷題型
    if subquestion_no is not None:
        question_type = 'open_subquestion'
    else:
        question_type = infer_question_type(section_label)

    arbiter            = entity.get('arbiter') or {}
    arbiter_source     = arbiter.get('chosen_source')
    arbiter_confidence = arbiter.get('confidence')

    if arbiter_confidence is not None and arbiter_confidence >= 0.95:
        review_status = 1
    else:
        review_status = 0
    review_priority = round(1.0 - (arbiter_confidence or 0.0), 4)

    stem_block = entity.get('stem') or {}
    raw_stem = stem_block.get('content')
    if not raw_stem:
        continuations = entity.get('continuations') or []
        if continuations:
            raw_stem = continuations[0].get('content')
    raw_stem_text = raw_stem or None

    try:
        cursor = conn.execute(
            """
            INSERT INTO questions
                (source_id, question_no, section_id, section_label,
                 question_type, page, stem_text,
                 has_review, arbiter_chosen_source, arbiter_confidence,
                 review_status, review_priority, raw_stem_text, crop_path,
                 parent_id, subquestion_no)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (source_id, question_no, section_id, section_label,
             question_type, page, stem_text,
             has_review, arbiter_source, arbiter_confidence,
             review_status, review_priority, raw_stem_text, None,
             parent_db_id, subq_int),
        )
        question_id = cursor.lastrowid
        stats['inserted'] += 1
    except sqlite3.IntegrityError:
        stats['skipped'] += 1
        return None

    for opt in entity.get('options', []):
        text  = final_text(opt)
        label = parse_option_label(opt.get('content', '') or '')
        conn.execute(
            "INSERT INTO options (question_id, label, option_text) VALUES (?, ?, ?)",
            (question_id, label, text),
        )
        stats['options'] += 1

    for fig in entity.get('figures', []):
        conn.execute(
            "INSERT INTO assets (question_id, asset_type, file_path) VALUES (?, 'figure', ?)",
            (question_id, fig.get('image_path')),
        )
        stats['assets'] += 1

    for eq in entity.get('equations', []):
        conn.execute(
            "INSERT INTO assets (question_id, asset_type, file_path) VALUES (?, 'equation', ?)",
            (question_id, final_text(eq)),
        )
        stats['assets'] += 1

    return question_id


def import_entities(
    conn: sqlite3.Connection,
    entities: list,
    source_id: int,
) -> dict:
    """
    將 question_entities list 匯入 questions / options / assets 三張表。
    支援非選擇題父子關係（兩階段匯入）：
      Phase A：插入頂層題目（選擇題 + 非選擇題父題），建立 question_no → db_id 映射
      Phase B：插入子題，回填 parent_id

    Returns:
        {'inserted': int, 'skipped': int, 'options': int, 'assets': int}
    """
    stats = {'inserted': 0, 'skipped': 0, 'options': 0, 'assets': 0}

    # Phase A：插入所有頂層題目（parent_question_no is None）
    parent_id_map: dict[int, int] = {}   # question_no → questions.id
    pending_subqs: list[dict] = []       # 子題暫存，等 Phase B 回填 parent_id

    for entity in entities:
        if entity.get('parent_question_no') is not None:
            pending_subqs.append(entity)
            continue
        question_id = _insert_one(conn, entity, source_id, parent_db_id=None, stats=stats)
        if question_id and entity.get('is_group_header'):
            parent_id_map[entity['question_no']] = question_id

    # Phase B：插入子題，設定 parent_id
    for entity in pending_subqs:
        parent_q_no  = entity['parent_question_no']
        parent_db_id = parent_id_map.get(parent_q_no)
        if parent_db_id is None:
            print(f"  [WARNING] 子題 question_no={entity.get('question_no')} subq={entity.get('subquestion_no')} 找不到父題 parent_question_no={parent_q_no}，跳過")
            stats['skipped'] += 1
            continue
        _insert_one(conn, entity, source_id, parent_db_id=parent_db_id, stats=stats)

    conn.commit()
    return stats


# ── 主函式 ───────────────────────────────────────────────────────────────────

def run_import(
    json_path: str,
    db_path: str,
    source_file: str,
    source_version: Optional[str] = None,
    run_dir: Optional[str] = None,
    is_test: bool = False,
    note: Optional[str] = None,
) -> None:
    # 確保資料庫存在（若不存在則初始化）
    init_db(db_path)

    # 讀取 JSON
    with open(json_path, encoding='utf-8') as f:
        entities = json.load(f)
    print(f"[import] 讀取 {len(entities)} 個 entity：{json_path}")

    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON")

    try:
        # 插入 exam_sources
        cursor = conn.execute(
            """
            INSERT INTO exam_sources
                (source_file, source_version, run_dir, json_path, is_test, note)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (source_file, source_version, run_dir, json_path,
             1 if is_test else 0, note),
        )
        source_id = cursor.lastrowid
        conn.commit()
        print(f"[import] exam_sources 新增 id={source_id}  is_test={'是' if is_test else '否'}")
        if note:
            print(f"[import] 備註：{note}")

        # 匯入題目
        stats = import_entities(conn, entities, source_id)

        print(f"\n[import] 匯入完成：")
        print(f"  題目插入：{stats['inserted']} 筆")
        print(f"  題目略過：{stats['skipped']} 筆（UNIQUE 衝突）")
        print(f"  選項插入：{stats['options']} 筆")
        print(f"  圖片/公式：{stats['assets']} 筆")

    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ── CLI ─────────────────────────────────────────────────────────────────────

def _resolve(path: str) -> str:
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(project_root, path)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='匯入 question_entities.json 至 SQLite 題庫')
    parser.add_argument('--json',           required=True,  help='question_entities.json 路徑')
    parser.add_argument('--db',             default='data/database/exam_test.db', help='資料庫路徑')
    parser.add_argument('--source-file',    required=True,  help='原始 PDF 檔名')
    parser.add_argument('--source-version', default=None,   help='版型代號（HA114 / NA114 / ...）')
    parser.add_argument('--run-dir',        default=None,   help='場次目錄名稱')
    parser.add_argument('--test',           action='store_true', help='標記為測試資料（is_test=1）')
    parser.add_argument('--note',           default=None,   help='人工備註文字')
    args = parser.parse_args()

    run_import(
        json_path      = _resolve(args.json),
        db_path        = _resolve(args.db),
        source_file    = args.source_file,
        source_version = args.source_version,
        run_dir        = args.run_dir,
        is_test        = args.test,
        note           = args.note,
    )
