# src/answer_verifier.py
# Phase 8：選擇題答案鍵語意完整度驗證
#
# 用法：
#   python src/answer_verifier.py --db data/database/exam.db
#   python src/answer_verifier.py --db data/database/exam.db --dry-run   # 只跑 Layer 1
#   python src/answer_verifier.py --db data/database/exam.db --full       # 跳過啟發式篩選
#   python src/answer_verifier.py --db data/database/exam.db --source-id 3
#   python src/answer_verifier.py --db data/database/exam.db --re-verify
#
# 流程：
#   Layer 1：規則檢查（零 API）— 標籤重複/缺失/空白
#   Layer 2A：啟發式篩選（零 API）— 嫌疑文字 pattern
#   Layer 2B：AI 批次驗證（≤5 題/批）

from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
from datetime import datetime

# ── 路徑設定 ──────────────────────────────────────────────────────────────────
_SRC_DIR      = os.path.dirname(os.path.abspath(__file__))
_PROJECT_ROOT = os.path.dirname(_SRC_DIR)

DEFAULT_DB     = os.path.join(_PROJECT_ROOT, "data", "database", "exam_test.db")
DEFAULT_CONFIG = os.path.join(_PROJECT_ROOT, "ai_config.yaml")

# ── 常數 ──────────────────────────────────────────────────────────────────────

CONFIDENCE_THRESHOLD_AUTO_SUGGEST = 0.80

SYSTEM_PROMPT = """你是台灣國中考卷品質審查員。
你的工作不是解題，而是偵測選擇題的文字完整性問題（OCR 缺漏或 AI 誤修）。
只回傳 JSON，不要其他說明或 Markdown 標記。"""

USER_PROMPT_TEMPLATE = """以下是 {count} 道選擇題，已知各題正確答案。
請針對每道題，從文字完整性角度評估：

1. 正確答案對應的選項文字是否完整、語意成立？
2. 其他選項是否有明顯截斷或缺失？
3. 若有缺漏，根據題幹與其他選項的數學規律推測完整文字。

---
{questions_json}
---

回傳格式：
{{
  "results": [
    {{
      "question_no": 3,
      "verdict": "ok",
      "confidence": 0.92,
      "issues": [],
      "suspicious_options": [],
      "suggested_corrections": {{
        "C": "推測的完整文字"
      }}
    }}
  ]
}}
verdict 值域：ok / suspicious / broken
suggested_corrections 只在有具體推測時提供，無把握則省略此欄位"""

# 嫌疑文字 pattern
SUSPICIOUS_PATTERNS = [
    r'^\s*\d+\s*$',               # 孤立數字，如 "3"
    r'^\s*\d+\s+\d+\s*$',        # 兩數字間空格，如 "4 3"（分數 OCR 斷裂）
    r'^\s*[+\-×÷=<>≤≥]\s*',      # 以運算符開頭
    r'^\s*.{1,3}\s*$',            # 文字過短（≤3 字元）
    r'\d\s{2,}\d',                # 數字之間多個空格
    r'^[\d\s\+\-\*\/\.\,]+$',    # 純數字/符號（無任何中文或字母）
]


# ── Layer 1：規則檢查 ─────────────────────────────────────────────────────────

def rule_check(options: list[dict]) -> list[str]:
    """options: [{"label": "A", "text": "..."}, ...]  回傳 issues 列表，空列表表示通過。"""
    from collections import Counter
    labels = [o["label"] for o in options]
    issues = []

    if len(labels) != len(set(labels)):
        dupes = [l for l, c in Counter(labels).items() if c > 1]
        issues.append(f"選項標籤重複：{dupes}")

    expected = {"A", "B", "C", "D"}
    if set(labels) != expected:
        missing = expected - set(labels)
        extra   = set(labels) - expected
        if missing:
            issues.append(f"缺少選項標籤：{sorted(missing)}")
        if extra:
            issues.append(f"非預期選項標籤：{sorted(extra)}")

    for o in options:
        if not (o["text"] or "").strip():
            issues.append(f"選項({o['label']})文字為空")

    return issues


# ── Layer 2A：啟發式篩選 ──────────────────────────────────────────────────────

def is_suspicious_text(text: str) -> bool:
    t = (text or "").strip()
    if not t:
        return True
    if len(t) == 1 and t.isalpha():
        return False
    return any(re.search(p, t) for p in SUSPICIOUS_PATTERNS)


def needs_ai_verify(options: dict[str, str], correct_answer: str) -> bool:
    """options: {"A": "text", ...}  回傳 True 表示需要送 AI。"""
    if correct_answer and correct_answer in options:
        if is_suspicious_text(options[correct_answer]):
            return True
    for text in options.values():
        if is_suspicious_text(text):
            return True
    return False


# ── Layer 2B：AI 批次驗證 ─────────────────────────────────────────────────────

def ai_verify_batch(questions_batch: list[dict], ai_config: dict) -> list[dict]:
    """
    questions_batch: [{"question_no", "stem", "options", "correct_answer"}, ...]
    回傳 results 列表（同順序）。
    """
    import anthropic

    api_key = os.environ.get(ai_config.get("api_key_env", "ANTHROPIC_API_KEY"))
    if not api_key:
        raise EnvironmentError("ANTHROPIC_API_KEY 環境變數未設定")

    client = anthropic.Anthropic(api_key=api_key)

    questions_json = json.dumps(questions_batch, ensure_ascii=False, indent=2)
    user_msg = USER_PROMPT_TEMPLATE.format(
        count=len(questions_batch),
        questions_json=questions_json,
    )

    response = client.messages.create(
        model=ai_config.get("model", "claude-sonnet-4-6"),
        max_tokens=ai_config.get("answer_verify", {}).get("max_tokens", 2000),
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": user_msg}],
    )

    raw = response.content[0].text.strip()
    raw = re.sub(r'^```json\s*', '', raw)
    raw = re.sub(r'\s*```$', '', raw)

    parsed = json.loads(raw)
    return parsed["results"]


# ── 套用 AI 結果 ──────────────────────────────────────────────────────────────

def apply_ai_result(
    conn: sqlite3.Connection,
    question_id: int,
    result: dict,
    options_map: dict[str, int],
) -> None:
    """result: 單題 AI 結果 dict；options_map: {"A": option_row_id, ...}"""
    verdict    = result.get("verdict", "ok")
    confidence = result.get("confidence", 0.0)
    issues     = result.get("issues", [])
    suggested  = result.get("suggested_corrections", {})

    note = json.dumps({
        "verdict":                     verdict,
        "confidence":                  confidence,
        "issues":                      issues,
        "suspicious_options":          result.get("suspicious_options", []),
        "auto_suggest_threshold_met":  confidence >= CONFIDENCE_THRESHOLD_AUTO_SUGGEST,
    }, ensure_ascii=False)

    if verdict == "ok":
        status = 1
    else:
        status = 2
        for label, corrected in suggested.items():
            if label in options_map:
                conn.execute(
                    "UPDATE options SET corrected_text=? WHERE id=?",
                    (corrected, options_map[label]),
                )

    conn.execute(
        "UPDATE questions SET answer_verify_status=?, answer_verify_note=? WHERE id=?",
        (status, note, question_id),
    )


# ── 輸出報告 ──────────────────────────────────────────────────────────────────

def export_report(conn: sqlite3.Connection, db_path: str, api_calls: int, skipped: int) -> None:
    rows = conn.execute(
        """SELECT q.id, q.question_no, q.correct_answer,
                  q.answer_verify_status, q.answer_verify_note
           FROM questions q
           WHERE q.question_type='choice' AND q.correct_answer IS NOT NULL
           ORDER BY q.id"""
    ).fetchall()

    total   = len(rows)
    pass_1  = sum(1 for r in rows if r[3] == 1)
    flag_2  = sum(1 for r in rows if r[3] == 2)
    err_3   = sum(1 for r in rows if r[3] == 3)

    flagged = []
    for r in rows:
        if r[3] in (2, 3):
            note = {}
            try:
                note = json.loads(r[4] or "{}")
            except Exception:
                pass
            flagged.append({
                "question_id":           r[0],
                "question_no":           r[1],
                "correct_answer":        r[2],
                "answer_verify_status":  r[3],
                "verdict":               note.get("verdict"),
                "confidence":            note.get("confidence"),
                "issues":                note.get("issues", []),
                "suggested_corrections": note.get("suggested_corrections"),
                "auto_suggest":          note.get("auto_suggest_threshold_met", False),
            })

    report = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "db_path": db_path,
        "summary": {
            "total_verified":              total,
            "status_1_pass":               pass_1,
            "status_2_ai_flagged":         flag_2,
            "status_3_structural":         err_3,
            "api_calls_made":              api_calls,
            "questions_skipped_by_heuristic": skipped,
        },
        "flagged_questions": flagged,
    }

    report_path = os.path.join(
        _PROJECT_ROOT, "data", "output", "answer_verify_report.json"
    )
    os.makedirs(os.path.dirname(report_path), exist_ok=True)
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    print(f"\n驗證報告 → {report_path}")
    print(f"  總計：{total}  通過：{pass_1}  AI疑慮：{flag_2}  結構錯誤：{err_3}")


# ── 載入 AI 設定 ──────────────────────────────────────────────────────────────

def load_ai_config(config_path: str) -> dict:
    try:
        import yaml
        with open(config_path, encoding="utf-8") as f:
            return yaml.safe_load(f) or {}
    except Exception as e:
        print(f"  ⚠ 無法載入 ai_config（{e}），使用預設值")
        return {}


# ── 主執行流程 ────────────────────────────────────────────────────────────────

def run(db_path: str, args) -> None:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    ai_config = load_ai_config(args.ai_config)

    # 遷移：確保新欄位存在（對舊 DB 冪等）
    for sql in [
        "ALTER TABLE questions ADD COLUMN correct_answer TEXT",
        "ALTER TABLE questions ADD COLUMN answer_verify_status INTEGER DEFAULT 0",
        "ALTER TABLE questions ADD COLUMN answer_verify_note TEXT",
        "ALTER TABLE options ADD COLUMN corrected_text TEXT",
    ]:
        try:
            conn.execute(sql)
        except sqlite3.OperationalError:
            pass
    conn.commit()

    # 查詢條件
    conditions = ["q.question_type='choice'", "q.correct_answer IS NOT NULL"]
    params: list = []
    if not args.re_verify:
        conditions.append("q.answer_verify_status=0")
    if args.source_id:
        conditions.append("q.source_id=?")
        params.append(args.source_id)

    where = " AND ".join(conditions)
    questions = conn.execute(
        f"""SELECT q.id, q.question_no, q.stem_text, q.correct_answer,
                   q.answer_verify_status
            FROM questions q
            WHERE {where}
            ORDER BY q.id""",
        params,
    ).fetchall()

    print(f"待驗證題目：{len(questions)} 道")

    ai_batch:    list[dict] = []
    skip_count:  int = 0
    api_calls:   int = 0

    for q in questions:
        opts_rows = conn.execute(
            "SELECT id, label, option_text FROM options WHERE question_id=? ORDER BY label",
            (q["id"],),
        ).fetchall()
        options_map  = {r["label"]: r["id"]          for r in opts_rows}
        options_text = {r["label"]: r["option_text"] or "" for r in opts_rows}

        # Layer 1：規則檢查
        issues = rule_check([{"label": k, "text": v} for k, v in options_text.items()])
        if issues:
            note = json.dumps({"verdict": "broken", "issues": issues}, ensure_ascii=False)
            conn.execute(
                "UPDATE questions SET answer_verify_status=3, answer_verify_note=? WHERE id=?",
                (note, q["id"]),
            )
            conn.commit()
            print(f"  Q{q['question_no']} → 規則錯誤：{issues}")
            continue

        if args.dry_run:
            skip_count += 1
            continue

        # Layer 2A：啟發式篩選
        if not args.full and not needs_ai_verify(options_text, q["correct_answer"]):
            conn.execute(
                "UPDATE questions SET answer_verify_status=1 WHERE id=?",
                (q["id"],),
            )
            conn.commit()
            skip_count += 1
            continue

        # 加入 AI 批次
        ai_batch.append({
            "db_id":      q["id"],
            "options_map": options_map,
            "payload": {
                "question_no":    q["question_no"],
                "stem":           q["stem_text"] or "",
                "options":        options_text,
                "correct_answer": q["correct_answer"],
            },
        })

    print(f"前置篩選通過（無需 AI）：{skip_count} 道")
    print(f"送 AI 驗證：{len(ai_batch)} 道")

    if args.dry_run and ai_batch:
        print("（--dry-run 模式：跳過 AI 呼叫）")
        conn.close()
        return

    # Layer 2B：批次 AI 驗證
    batch_size = ai_config.get("answer_verify", {}).get("batch_size", 5)
    for i in range(0, len(ai_batch), batch_size):
        batch    = ai_batch[i:i + batch_size]
        payloads = [b["payload"] for b in batch]

        try:
            results = ai_verify_batch(payloads, ai_config)
            api_calls += 1
            for item, result in zip(batch, results):
                apply_ai_result(conn, item["db_id"], result, item["options_map"])
                verdict = result.get("verdict", "?")
                conf    = result.get("confidence", 0)
                print(f"  Q{item['payload']['question_no']} → {verdict} (信心度 {conf:.2f})")
            conn.commit()
        except Exception as e:
            print(f"  ⚠ 批次 AI 驗證失敗：{e}，標記為待人工確認")
            for item in batch:
                conn.execute(
                    "UPDATE questions SET answer_verify_status=2, answer_verify_note=? WHERE id=?",
                    (json.dumps({"error": str(e)}, ensure_ascii=False), item["db_id"]),
                )
            conn.commit()

    export_report(conn, db_path, api_calls, skip_count)
    conn.close()


# ── CLI ───────────────────────────────────────────────────────────────────────

def _resolve(path: str) -> str:
    return os.path.join(_PROJECT_ROOT, path) if not os.path.isabs(path) else path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="選擇題答案鍵語意完整度驗證（Phase 8）"
    )
    parser.add_argument("--db",        default=DEFAULT_DB,     help="SQLite 資料庫路徑")
    parser.add_argument("--ai-config", default=DEFAULT_CONFIG, help="AI 設定檔路徑")
    parser.add_argument("--dry-run",   action="store_true",    help="只跑 Layer 1 規則檢查，零 API")
    parser.add_argument("--full",      action="store_true",    help="跳過啟發式篩選，每題都送 AI")
    parser.add_argument("--source-id", type=int, default=None, help="只驗證指定 source_id")
    parser.add_argument("--re-verify", action="store_true",    help="重跑已驗證的題目（status=1 也重跑）")

    args = parser.parse_args()
    db_path = _resolve(args.db)
    args.ai_config = _resolve(args.ai_config)

    if not os.path.exists(db_path):
        print(f"找不到資料庫：{db_path}")
        sys.exit(1)

    run(db_path, args)
