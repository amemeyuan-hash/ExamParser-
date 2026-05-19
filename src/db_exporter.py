# src/db_exporter.py
# Phase 5.2：從 SQLite 題庫依條件篩選題目，輸出純文字題目檔
#
# 用法：
#   python src/db_exporter.py \
#       --db    data/database/exam_test.db \
#       --type  choice fill_in \
#       --output data/output/export/questions.txt
#
#   完整選項：
#       --source-version HA114 NA114     # 版型篩選（可多個）
#       --run-dir 20260417_01            # 場次篩選
#       --type choice fill_in calculation
#       --section 選擇 填充              # section_label 關鍵字（模糊，可多個）
#       --question-nos 1-5,8,10          # 題號範圍（逗號分隔，支援 a-b 區間）
#       --include-test                   # 加入 is_test=1 的測試資料（預設排除）
#       --output path/to/output.txt      # 輸出路徑（預設自動命名）

from __future__ import annotations

import argparse
import os
import re
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional


# ── 篩選條件 ─────────────────────────────────────────────────────────────────

@dataclass
class ExportFilter:
    source_files:    list[str] = field(default_factory=list)   # [] = 全部（以 source_file 篩選）
    source_versions: list[str] = field(default_factory=list)   # [] = 全部（以版型代號篩選，CLI 用）
    run_dirs:        list[str] = field(default_factory=list)   # [] = 全部（以場次篩選，CLI 用）
    question_types:  list[str] = field(default_factory=list)   # choice/fill_in/calculation
    section_keywords: list[str] = field(default_factory=list)  # 模糊比對
    question_nos:    list[int] = field(default_factory=list)   # [] = 全部
    exclude_test:    bool = True                                # 預設排除測試資料


# ── 題號範圍解析（"1-5,8,10" → [1,2,3,4,5,8,10]）────────────────────────────

def parse_question_nos(spec: str) -> list[int]:
    nos = []
    for part in spec.split(','):
        part = part.strip()
        m = re.match(r'^(\d+)-(\d+)$', part)
        if m:
            nos.extend(range(int(m.group(1)), int(m.group(2)) + 1))
        elif re.match(r'^\d+$', part):
            nos.append(int(part))
    return sorted(set(nos))


# ── 主類別 ───────────────────────────────────────────────────────────────────

class DbExporter:
    """
    從 SQLite 題庫依篩選條件查詢題目，並格式化為純文字輸出。
    """

    # 題型顯示名稱
    _TYPE_LABEL = {
        'choice':      '選擇題',
        'fill_in':     '填充題',
        'calculation': '計算題',
        None:          '其他',
    }

    def __init__(self, db_path: str):
        self.db_path = db_path

    # ── 查詢 ────────────────────────────────────────────────────────────────

    def query(self, f: ExportFilter) -> list[dict]:
        """
        依 ExportFilter 查詢 questions，並附帶 options / assets。

        Returns:
            list of dict，每個 dict 代表一道題，含 options / assets 子列表。
        """
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row

        # ── 動態 WHERE 子句 ──
        where, params = [], []

        if f.exclude_test:
            where.append("s.is_test = 0")

        if f.source_files:
            placeholders = ','.join('?' * len(f.source_files))
            where.append(f"s.source_file IN ({placeholders})")
            params.extend(f.source_files)

        if f.source_versions:
            placeholders = ','.join('?' * len(f.source_versions))
            where.append(f"s.source_version IN ({placeholders})")
            params.extend(f.source_versions)

        if f.run_dirs:
            placeholders = ','.join('?' * len(f.run_dirs))
            where.append(f"s.run_dir IN ({placeholders})")
            params.extend(f.run_dirs)

        if f.question_types:
            placeholders = ','.join('?' * len(f.question_types))
            where.append(f"q.question_type IN ({placeholders})")
            params.extend(f.question_types)

        if f.section_keywords:
            kw_clauses = ' OR '.join(['q.section_label LIKE ?' for _ in f.section_keywords])
            where.append(f"({kw_clauses})")
            params.extend(f'%{kw}%' for kw in f.section_keywords)

        if f.question_nos:
            placeholders = ','.join('?' * len(f.question_nos))
            where.append(f"q.question_no IN ({placeholders})")
            params.extend(f.question_nos)

        # 子題（open_subquestion）不以獨立列顯示；由父題攜帶 subquestions 清單渲染
        where.append("q.parent_id IS NULL")

        where_sql = ('WHERE ' + ' AND '.join(where)) if where else ''

        sql = f"""
            SELECT
                q.id,
                q.question_no,
                q.section_id,
                q.section_label,
                q.question_type,
                q.page,
                q.stem_text,
                q.has_review,
                q.arbiter_chosen_source,
                q.arbiter_confidence,
                s.source_file,
                s.source_version,
                s.run_dir
            FROM questions q
            JOIN exam_sources s ON s.id = q.source_id
            {where_sql}
            ORDER BY s.id, q.section_id, q.question_no NULLS LAST
        """

        rows = conn.execute(sql, params).fetchall()
        questions = [dict(r) for r in rows]

        # 附掛 options / assets / subquestions
        for q in questions:
            qid = q['id']
            q['options'] = [
                dict(r) for r in conn.execute(
                    "SELECT label, option_text, corrected_text FROM options WHERE question_id = ? ORDER BY id",
                    (qid,)
                )
            ]
            q['assets'] = [
                dict(r) for r in conn.execute(
                    "SELECT asset_type, file_path FROM assets WHERE question_id = ? ORDER BY id",
                    (qid,)
                )
            ]
            # 非選擇題父題：附掛子題列表
            if q.get('question_type') == 'open':
                q['subquestions'] = [
                    dict(r) for r in conn.execute(
                        "SELECT subquestion_no, stem_text FROM questions "
                        "WHERE parent_id = ? ORDER BY subquestion_no",
                        (qid,)
                    )
                ]
            else:
                q['subquestions'] = []

        conn.close()
        return questions

    # ── 格式化 ──────────────────────────────────────────────────────────────

    # 清理 stem_text 前置 OCR 殘留（如 ") 1." "( )1." 等選擇題格式框）
    _STEM_PREFIX_RE = re.compile(r'^[()（）\s]*\d+[\.\．]\s*')
    # 清理選項 content 前置標籤（如 "(A)" "（A）"）避免與 label 欄重複
    _OPT_PREFIX_RE  = re.compile(r'^[（(]\s*[A-Da-d甲乙丙丁]\s*[)）]\s*')
    # 清理子題 stem_text 前置子題號（如 "(1)" "（2）"）避免與格式化時重複輸出
    _SUBQ_PREFIX_RE = re.compile(r'^[（(]\s*\d+\s*[）)]\s*')

    def format_question(self, q: dict) -> str:
        """將單道題目格式化為純文字（含非選擇題子題展開）。"""
        lines = []

        no = q['question_no'] if q['question_no'] is not None else '?'
        stem = self._STEM_PREFIX_RE.sub('', (q['stem_text'] or '').strip())
        lines.append(f"{no}. {stem}")

        # 選項：優先讀 corrected_text（AI 驗證建議），去除前綴
        for opt in q['options']:
            label = opt['label'] or '?'
            raw   = opt.get('corrected_text') or opt.get('option_text') or ''
            text  = self._OPT_PREFIX_RE.sub('', raw.strip())
            lines.append(f"   ({label}) {text}")

        # 非選擇題子題（open 父題攜帶的 subquestions 列表）
        for sq in q.get('subquestions', []):
            sq_no   = sq['subquestion_no']
            # 去除 stem_text 中已含的子題號前綴（如「(1)」），再加格式化前綴
            sq_stem = self._SUBQ_PREFIX_RE.sub('', (sq['stem_text'] or '').strip())
            lines.append(f"   ({sq_no}) {sq_stem}")

        # 圖片與公式
        for asset in q['assets']:
            if asset['asset_type'] == 'figure':
                lines.append(f"   [圖：{asset['file_path']}]")
            elif asset['asset_type'] == 'equation':
                lines.append(f"   [式：{asset['file_path']}]")

        # 需審閱標記
        if q['has_review']:
            lines.append("   ⚠ 本題含 OCR 疑問，建議人工核對")

        return '\n'.join(lines)

    def format_all(self, questions: list[dict]) -> str:
        """
        將題目清單格式化為完整文字檔內容。
        依 (source_file, section_label) 分組，各組前加標題。
        """
        if not questions:
            return "（無符合條件的題目）\n"

        lines = []

        # 標頭
        lines.append(f"# ExamParser 出庫 — {datetime.now().strftime('%Y-%m-%d %H:%M')}")

        # 來源摘要（去重）
        sources_seen = {}
        for q in questions:
            key = (q['source_file'], q['source_version'], q['run_dir'])
            sources_seen[key] = True
        for (sf, sv, rd) in sources_seen:
            lines.append(f"# 來源：{sf}  版型：{sv or '-'}  場次：{rd or '-'}")

        lines.append("")

        # 依 section 分組輸出
        prev_section = object()
        for q in questions:
            # Section 標題
            section_key = (q.get('source_file'), q.get('section_label'))
            if section_key != prev_section:
                prev_section = section_key
                type_label = self._TYPE_LABEL.get(q['question_type'], '其他')
                sec_label  = (q['section_label'] or '').strip()
                display    = sec_label if sec_label else type_label
                lines.append(f"【{display}】")
                lines.append("")

            lines.append(self.format_question(q))
            lines.append("")

        return '\n'.join(lines)

    # ── 出庫入口 ────────────────────────────────────────────────────────────

    def export(
        self,
        f: ExportFilter,
        output_path: str,
    ) -> dict:
        """
        查詢 + 格式化 + 寫入檔案。

        Returns:
            {'questions': int, 'output': str}
        """
        questions = self.query(f)
        text = self.format_all(questions)

        os.makedirs(os.path.dirname(output_path) or '.', exist_ok=True)
        with open(output_path, 'w', encoding='utf-8') as fh:
            fh.write(text)

        return {'questions': len(questions), 'output': output_path}

    def export_questions(
        self,
        questions: list[dict],
        output_path: str,
    ) -> dict:
        """
        將已選題目清單格式化並寫入檔案（不重新查詢 DB）。
        供 GUI 在使用者勾選後直接匯出使用。

        Returns:
            {'questions': int, 'output': str}
        """
        text = self.format_all(questions)

        os.makedirs(os.path.dirname(output_path) or '.', exist_ok=True)
        with open(output_path, 'w', encoding='utf-8') as fh:
            fh.write(text)

        return {'questions': len(questions), 'output': output_path}


# ── CLI ─────────────────────────────────────────────────────────────────────

def _resolve(path: str) -> str:
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(project_root, path)


def _auto_output_name() -> str:
    ts = datetime.now().strftime('%Y%m%d_%H%M%S')
    return f"data/output/export/questions_{ts}.txt"


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='從 SQLite 題庫出庫題目文字檔')
    parser.add_argument('--db',              default='data/database/exam_test.db')
    parser.add_argument('--source-version',  nargs='*', default=[])
    parser.add_argument('--run-dir',         nargs='*', default=[])
    parser.add_argument('--type',            nargs='*', default=[],
                        choices=['choice', 'fill_in', 'calculation'])
    parser.add_argument('--section',         nargs='*', default=[],
                        metavar='KEYWORD', help='section_label 模糊關鍵字')
    parser.add_argument('--question-nos',    default='', metavar='SPEC',
                        help='題號範圍，如 1-5,8,10')
    parser.add_argument('--include-test',    action='store_true',
                        help='包含測試資料（預設排除）')
    parser.add_argument('--output',          default='')
    args = parser.parse_args()

    f = ExportFilter(
        source_versions  = args.source_version,
        run_dirs         = args.run_dir,
        question_types   = args.type,
        section_keywords = args.section,
        question_nos     = parse_question_nos(args.question_nos) if args.question_nos else [],
        exclude_test     = not args.include_test,
    )

    output_path = _resolve(args.output or _auto_output_name())
    exporter = DbExporter(_resolve(args.db))
    result = exporter.export(f, output_path)

    print(f"[export] 出庫題目：{result['questions']} 道")
    print(f"[export] 輸出檔案：{result['output']}")
