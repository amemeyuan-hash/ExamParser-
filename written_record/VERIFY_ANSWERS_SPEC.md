# `--verify-answers` 功能實作規格書

> **用途**：將此文件交給 Claude Code 作為完整實作依據。
> **分支建議**：`feature/verify-answers`（從 `ocr-experiment` 切出）
> **影響檔案總覽**：6 個檔案修改 + 1 個新建

---

## 一、功能概述

### 背景

考卷經過 OCR → AI 修正 → 入庫後，選項文字仍可能有隱性缺漏（數字被截斷、分數 OCR 斷裂等）。現有管線只驗證「文字是否完整」，但無法從「題目邏輯」角度判斷——例如選項`(C)`只剩數字`3`，若已知正確答案是`(C)`，AI 可以反推「`3` 很可能是 `3/4` 被截斷」。

### 核心流程

```
review_tool 標記 correct_answer（答案鍵）
        ↓
python src/answer_verifier.py --db <path>
        ↓
  Layer 1：規則檢查（零 API）
    ├─ 選項標籤重複/缺失 → status=3，直接標記
    └─ 通過 → 進入 Layer 2
        ↓
  Layer 2A：前置啟發式篩選（零 API）
    ├─ 正確答案選項文字觸發嫌疑模式 → 送 AI
    └─ 全部正常 → status=1，直接通過
        ↓
  Layer 2B：AI 語意完整度驗證（批次 API，≤5 題/次）
    ├─ verdict=ok → status=1
    ├─ 有具體 suggested_corrections → 寫入 options.corrected_text，status=2
    └─ 有疑慮但無具體建議 → status=2，note 記錄描述
        ↓
review_tool 顯示 diff，人工選擇「採用建議 / 保留原文 / 手動輸入」
出庫時 db_exporter 讀選項優先讀 corrected_text（若存在）
```

---

## 二、DB Schema 擴充

### 2.1 `questions` 表新增欄位

```sql
ALTER TABLE questions ADD COLUMN correct_answer TEXT;
-- 值域：'A' / 'B' / 'C' / 'D'，NULL 表示尚未標記

ALTER TABLE questions ADD COLUMN answer_verify_status INTEGER DEFAULT 0;
-- 0=未驗證, 1=通過（含 AI 確認無誤）, 2=AI標記疑慮待人工確認, 3=規則層結構錯誤

ALTER TABLE questions ADD COLUMN answer_verify_note TEXT;
-- AI 回傳的問題描述，JSON 字串，例：
-- '{"issues": ["選項(C)文字只有數字\"3\"，疑似分數被截斷"], "suspicious_options": ["C"]}'
```

### 2.2 `options` 表新增欄位

```sql
ALTER TABLE options ADD COLUMN corrected_text TEXT;
-- NULL 表示無修正建議；有值時代表 AI 推測的完整文字
-- 設計哲學：原始 text 永遠保留，corrected_text 為建議覆蓋值
-- 出庫時優先讀 corrected_text（若非 NULL）
```

### 2.3 Migration 方式

在 `src/db_manager_gui.py` 的 `_ensure_schema(conn)` 函式中，仿照現有模式新增（冪等，可重複執行）：

```python
def _ensure_schema(conn):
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
```

同樣的 migration 也要加入 `src/db_init.py` 的初始化 schema（`CREATE TABLE` 語句直接含這些欄位）。

---

## 三、新建：`src/answer_verifier.py`

### 3.1 CLI 介面

```bash
# 標準執行（Layer 1 + Layer 2，只跑 status=0 的題目）
python src/answer_verifier.py --db data/database/exam.db

# 只跑規則層，零 API 費用（先確認結構問題）
python src/answer_verifier.py --db data/database/exam.db --dry-run

# 全量 AI 驗證（跳過前置啟發式篩選，每題都送 AI）
python src/answer_verifier.py --db data/database/exam.db --full

# 指定特定來源批次
python src/answer_verifier.py --db data/database/exam.db --source-id 3

# 強制重跑已驗證的題目（status=1 也重跑）
python src/answer_verifier.py --db data/database/exam.db --re-verify

# AI 設定檔路徑（預設 ai_config.yaml）
python src/answer_verifier.py --db data/database/exam.db --ai-config ai_config.yaml
```

### 3.2 Layer 1：規則檢查

```python
def rule_check(options: list[dict]) -> list[str]:
    """
    options: [{"label": "A", "text": "..."}, ...]
    回傳 issues 列表，空列表表示通過
    """
    labels = [o["label"] for o in options]
    issues = []

    # 標籤重複
    if len(labels) != len(set(labels)):
        from collections import Counter
        dupes = [l for l, c in Counter(labels).items() if c > 1]
        issues.append(f"選項標籤重複：{dupes}")

    # 標籤不完整（選擇題應為 A/B/C/D）
    expected = {"A", "B", "C", "D"}
    if set(labels) != expected:
        missing = expected - set(labels)
        extra = set(labels) - expected
        if missing:
            issues.append(f"缺少選項標籤：{sorted(missing)}")
        if extra:
            issues.append(f"非預期選項標籤：{sorted(extra)}")

    # 選項文字空白
    for o in options:
        if not o["text"].strip():
            issues.append(f"選項({o['label']})文字為空")

    return issues
```

### 3.3 Layer 2A：前置啟發式篩選

```python
import re

# 嫌疑模式：符合任一者表示該選項文字可能有缺漏
SUSPICIOUS_PATTERNS = [
    r'^\s*\d+\s*$',              # 只有孤立數字，如 "3"
    r'^\s*\d+\s+\d+\s*$',       # 兩數字間有空格，如 "4 3"（分數 OCR 斷裂）
    r'^\s*[+\-×÷=<>≤≥]\s*',     # 以運算符開頭
    r'^\s*.{1,3}\s*$',           # 文字過短（≤3 字元，排除單字母如 "x"）
    r'\d\s{2,}\d',               # 數字之間有多個空格
    r'^[\d\s\+\-\*\/\.\,]+$',   # 純數字/符號（無任何中文或字母）
]

def is_suspicious_text(text: str) -> bool:
    t = text.strip()
    if not t:
        return True
    # 排除正常的單一字母答案（如 "x", "n"）
    if len(t) == 1 and t.isalpha():
        return False
    return any(re.search(p, t) for p in SUSPICIOUS_PATTERNS)

def needs_ai_verify(question: dict, options: dict, correct_answer: str) -> bool:
    """
    question: DB row dict
    options: {"A": "text", "B": "text", ...}
    correct_answer: "A"/"B"/"C"/"D"
    
    回傳 True 表示需要送 AI 驗證
    """
    # 正確答案對應的選項觸發嫌疑
    if correct_answer and correct_answer in options:
        if is_suspicious_text(options[correct_answer]):
            return True

    # 任何選項觸發嫌疑（影響全題判讀）
    for label, text in options.items():
        if is_suspicious_text(text):
            return True

    return False
```

### 3.4 Layer 2B：AI 驗證

#### Prompt 設計

```python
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
      "verdict": "ok",           // "ok" / "suspicious" / "broken"
      "confidence": 0.92,        // 0.0–1.0，你對 verdict 的把握程度
      "issues": [],              // 問題描述列表，ok 時為空
      "suspicious_options": [], // 有問題的選項標籤，如 ["C"]
      "suggested_corrections": {{ // 只在有具體推測時提供，無把握則省略此欄位
        "C": "推測的完整文字"
      }}
    }}
  ]
}}"""
```

#### 批次呼叫邏輯

```python
import anthropic
import json

def ai_verify_batch(questions_batch: list[dict], ai_config: dict) -> list[dict]:
    """
    questions_batch: [
        {
            "question_no": 3,
            "stem": "stem_text",
            "options": {"A": "...", "B": "...", "C": "3", "D": "..."},
            "correct_answer": "C"
        }, ...
    ]
    回傳 results 列表（同順序）
    """
    client = anthropic.Anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY"))

    questions_json = json.dumps(questions_batch, ensure_ascii=False, indent=2)
    user_msg = USER_PROMPT_TEMPLATE.format(
        count=len(questions_batch),
        questions_json=questions_json
    )

    response = client.messages.create(
        model=ai_config.get("model", "claude-opus-4-5"),
        max_tokens=2000,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": user_msg}]
    )

    raw = response.content[0].text.strip()
    # 移除可能的 Markdown 標記
    raw = re.sub(r'^```json\s*', '', raw)
    raw = re.sub(r'\s*```$', '', raw)

    parsed = json.loads(raw)
    return parsed["results"]
```

### 3.5 信心度決策邏輯

```python
CONFIDENCE_THRESHOLD_AUTO_SUGGEST = 0.80
# 達到此值：review_tool UI 預設選「採用 AI 建議」
# 低於此值：review_tool UI 預設選「保留原文」（人工主動決定才採用）
# 說明：此閾值不決定是否寫入 corrected_text，只影響 UI 預設值
#       只要 AI 有 suggested_corrections，就一律寫入 corrected_text

def apply_ai_result(db_conn, question_id: int, result: dict, options_map: dict):
    """
    result: AI 回傳的單題結果 dict
    options_map: {"A": option_row_id, ...}
    """
    verdict = result.get("verdict", "ok")
    confidence = result.get("confidence", 0.0)
    issues = result.get("issues", [])
    suggested = result.get("suggested_corrections", {})

    note = json.dumps({
        "verdict": verdict,
        "confidence": confidence,
        "issues": issues,
        "suspicious_options": result.get("suspicious_options", []),
        "auto_suggest_threshold_met": confidence >= CONFIDENCE_THRESHOLD_AUTO_SUGGEST
    }, ensure_ascii=False)

    if verdict == "ok":
        status = 1
    else:
        status = 2
        # 有具體建議 → 寫入 corrected_text（無論信心度高低）
        for label, corrected in suggested.items():
            if label in options_map:
                db_conn.execute(
                    "UPDATE options SET corrected_text=? WHERE id=?",
                    (corrected, options_map[label])
                )

    db_conn.execute(
        "UPDATE questions SET answer_verify_status=?, answer_verify_note=? WHERE id=?",
        (status, note, question_id)
    )
```

### 3.6 主執行流程

```python
def run(db_path: str, args):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    ai_config = load_ai_config(args.ai_config)

    # 查詢待驗證的選擇題
    where_clause = "q.question_type='choice' AND q.correct_answer IS NOT NULL"
    if not args.re_verify:
        where_clause += " AND q.answer_verify_status=0"
    if args.source_id:
        where_clause += f" AND q.source_id={args.source_id}"

    questions = conn.execute(f"""
        SELECT q.id, q.question_no, q.stem_text, q.correct_answer,
               q.answer_verify_status
        FROM questions q
        WHERE {where_clause}
        ORDER BY q.id
    """).fetchall()

    print(f"待驗證題目：{len(questions)} 道")

    ai_batch = []      # 需要送 AI 的題目
    skip_count = 0     # 前置篩選通過（直接 status=1）

    for q in questions:
        options_rows = conn.execute(
            "SELECT id, label, text FROM options WHERE question_id=? ORDER BY label",
            (q["id"],)
        ).fetchall()
        options_map = {o["label"]: o["id"] for o in options_rows}
        options_text = {o["label"]: o["text"] for o in options_rows}

        # Layer 1：規則檢查
        issues = rule_check([{"label": k, "text": v} for k, v in options_text.items()])
        if issues:
            note = json.dumps({"verdict": "broken", "issues": issues}, ensure_ascii=False)
            conn.execute(
                "UPDATE questions SET answer_verify_status=3, answer_verify_note=? WHERE id=?",
                (note, q["id"])
            )
            print(f"  Q{q['question_no']} → 規則錯誤：{issues}")
            continue

        # --dry-run 模式：只跑 Layer 1
        if args.dry_run:
            skip_count += 1
            continue

        # Layer 2A：前置啟發式篩選
        if not args.full and not needs_ai_verify(dict(q), options_text, q["correct_answer"]):
            conn.execute(
                "UPDATE questions SET answer_verify_status=1 WHERE id=?",
                (q["id"],)
            )
            skip_count += 1
            continue

        # 加入 AI 批次
        ai_batch.append({
            "db_id": q["id"],
            "options_map": options_map,
            "payload": {
                "question_no": q["question_no"],
                "stem": q["stem_text"] or "",
                "options": options_text,
                "correct_answer": q["correct_answer"]
            }
        })

    conn.commit()
    print(f"前置篩選通過（無需 AI）：{skip_count} 道")
    print(f"送 AI 驗證：{len(ai_batch)} 道")

    # Layer 2B：批次 AI 驗證
    BATCH_SIZE = ai_config.get("answer_verify", {}).get("batch_size", 5)
    for i in range(0, len(ai_batch), BATCH_SIZE):
        batch = ai_batch[i:i + BATCH_SIZE]
        payloads = [b["payload"] for b in batch]

        try:
            results = ai_verify_batch(payloads, ai_config)
            for item, result in zip(batch, results):
                apply_ai_result(conn, item["db_id"], result, item["options_map"])
                verdict = result.get("verdict", "?")
                conf = result.get("confidence", 0)
                print(f"  Q{item['payload']['question_no']} → {verdict} (信心度 {conf:.2f})")
        except Exception as e:
            print(f"  ⚠ 批次 AI 驗證失敗：{e}，標記為待人工確認")
            for item in batch:
                conn.execute(
                    "UPDATE questions SET answer_verify_status=2, "
                    "answer_verify_note=? WHERE id=?",
                    (json.dumps({"error": str(e)}), item["db_id"])
                )

        conn.commit()

    # 輸出報告
    export_report(conn, db_path)
    conn.close()
```

---

## 四、修改：`src/review_tool.py`

### 4.1 答案鍵標記 UI

在 `_build_question_panel()` 或對應的選擇題顯示區塊中，於選項文字下方新增：

```python
def _build_answer_key_section(self, parent, question_row):
    """
    只對 question_type='choice' 顯示
    question_row: DB Row dict，含 correct_answer, answer_verify_status
    """
    if question_row["question_type"] != "choice":
        return

    frame = ttk.LabelFrame(parent, text="答案鍵標記", padding=6)
    frame.pack(fill="x", pady=(8, 0))

    self._answer_var = tk.StringVar(
        value=question_row["correct_answer"] or ""
    )

    btn_frame = ttk.Frame(frame)
    btn_frame.pack(side="left")
    for label in ["A", "B", "C", "D"]:
        ttk.Radiobutton(
            btn_frame, text=label, variable=self._answer_var, value=label
        ).pack(side="left", padx=8)

    # 驗證狀態顯示
    status = question_row.get("answer_verify_status", 0)
    status_text = {0: "未驗證", 1: "✓ 通過", 2: "⚠ AI標記疑慮", 3: "✗ 結構錯誤"}
    status_color = {0: "gray", 1: "green", 2: "orange", 3: "red"}
    ttk.Label(
        frame,
        text=status_text.get(status, ""),
        foreground=status_color.get(status, "gray")
    ).pack(side="left", padx=12)
```

### 4.2 選項 corrected_text diff 顯示

當某選項有 `corrected_text` 時，在選項文字旁顯示對照與選擇 UI：

```python
def _build_option_with_diff(self, parent, option_row, verify_note: dict):
    """
    option_row: {"id": ..., "label": "C", "text": "3", "corrected_text": "3/4"}
    verify_note: 從 answer_verify_note 解析的 dict
    """
    label = option_row["label"]
    original = option_row["text"] or ""
    corrected = option_row["corrected_text"]  # 可能為 None

    row_frame = ttk.Frame(parent)
    row_frame.pack(fill="x", pady=2)

    ttk.Label(row_frame, text=f"({label})", width=4).pack(side="left")

    if corrected:
        # 取得 AI 信心度，決定預設選哪個
        confidence = 0.0
        if verify_note and "confidence" in verify_note:
            confidence = verify_note["confidence"]
        auto_suggest = confidence >= 0.80

        choice_var = tk.StringVar(
            value="corrected" if auto_suggest else "original"
        )
        self._option_choice_vars[option_row["id"]] = choice_var

        ttk.Radiobutton(
            row_frame, text=f"原始：{original}",
            variable=choice_var, value="original"
        ).pack(side="left", padx=4)

        conf_str = f"（信心度 {confidence:.0%}）" if confidence else ""
        ttk.Radiobutton(
            row_frame, text=f"AI建議：{corrected}{conf_str}",
            variable=choice_var, value="corrected"
        ).pack(side="left", padx=4)

        ttk.Radiobutton(
            row_frame, text="手動輸入：",
            variable=choice_var, value="manual"
        ).pack(side="left", padx=4)

        manual_entry = ttk.Entry(row_frame, width=20)
        manual_entry.pack(side="left")
        self._option_manual_entries[option_row["id"]] = manual_entry

    else:
        # 無 AI 建議，正常顯示
        ttk.Label(row_frame, text=original).pack(side="left")
```

### 4.3 確認時寫回邏輯

在現有的「確認審核」按鈕 handler 中，加入 answer key 與選項選擇的寫回：

```python
def _on_confirm(self):
    q_id = self._current_question_id

    # 寫回 correct_answer
    if hasattr(self, "_answer_var"):
        answer = self._answer_var.get()
        if answer:
            self._conn.execute(
                "UPDATE questions SET correct_answer=? WHERE id=?",
                (answer, q_id)
            )

    # 寫回選項 corrected_text 決定
    # choice_var 值：
    #   "original"  → corrected_text 設為 NULL（不採用 AI 建議）
    #   "corrected" → 保留 corrected_text（維持 AI 建議）
    #   "manual"    → 將手動輸入值存入 corrected_text
    for opt_id, choice_var in getattr(self, "_option_choice_vars", {}).items():
        choice = choice_var.get()
        if choice == "original":
            self._conn.execute(
                "UPDATE options SET corrected_text=NULL WHERE id=?", (opt_id,)
            )
        elif choice == "manual":
            manual_val = self._option_manual_entries.get(opt_id, None)
            if manual_val:
                text = manual_val.get().strip()
                if text:
                    self._conn.execute(
                        "UPDATE options SET corrected_text=? WHERE id=?",
                        (text, opt_id)
                    )

    # 原有的 review_status 更新
    self._conn.execute(
        "UPDATE questions SET review_status=2 WHERE id=?", (q_id,)
    )
    self._conn.commit()
    self._load_next()
```

### 4.4 review_priority 排序調整

查詢題目列表時，`answer_verify_status IN (2, 3)` 的題目優先浮上：

```sql
-- 修改 review_tool 的 ORDER BY 子句
ORDER BY
    CASE WHEN q.answer_verify_status IN (2, 3) THEN 0 ELSE 1 END ASC,
    q.review_priority ASC,
    q.id ASC
```

---

## 五、修改：`src/db_exporter.py` 和 `src/db_exporter_gui.py`

出庫時，選項文字優先讀 `corrected_text`：

```python
def get_option_text(option_row) -> str:
    """
    優先讀 corrected_text，與 stem 的 corrected_content 設計對稱
    """
    return option_row["corrected_text"] or option_row["text"] or ""
```

在現有的選項讀取邏輯（`_load_options()` 或類似函式）中，將直接讀 `text` 的地方改為呼叫此 helper。

---

## 六、修改：`ai_config.yaml`

新增 `answer_verify` 區塊：

```yaml
answer_verify:
  batch_size: 5                    # 每批 AI 呼叫的題目數
  confidence_threshold_suggest: 0.80  # 達此值：UI 預設選「採用 AI 建議」
  # 低於此值：UI 預設選「保留原文」，人工主動決定才採用
  # 注意：此閾值不影響是否寫入 corrected_text
  # 只要 AI 有 suggested_corrections，一律寫入
```

---

## 七、修改：`src/db_init.py`

在 `CREATE TABLE questions` 語句中直接加入三個新欄位（供全新建立的 DB 使用）：

```sql
CREATE TABLE IF NOT EXISTS questions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    -- ... 現有欄位 ...
    correct_answer TEXT,
    answer_verify_status INTEGER DEFAULT 0,
    answer_verify_note TEXT
);

CREATE TABLE IF NOT EXISTS options (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    -- ... 現有欄位 ...
    corrected_text TEXT
);
```

---

## 八、輸出報告格式：`answer_verify_report.json`

```json
{
  "generated_at": "2026-05-05T14:32:00",
  "db_path": "data/database/exam.db",
  "summary": {
    "total_verified": 25,
    "status_1_pass": 18,
    "status_2_ai_flagged": 5,
    "status_3_structural": 2,
    "api_calls_made": 3,
    "questions_skipped_by_heuristic": 15
  },
  "flagged_questions": [
    {
      "question_id": 42,
      "question_no": 7,
      "correct_answer": "C",
      "answer_verify_status": 2,
      "verdict": "suspicious",
      "confidence": 0.87,
      "issues": ["選項(C)文字只有數字'3'，疑似分數被截斷"],
      "suggested_corrections": {"C": "3/4"},
      "auto_suggest": true
    }
  ]
}
```

---

## 九、完整檔案修改清單

| 檔案 | 動作 | 重點 |
|------|------|------|
| `src/answer_verifier.py` | **新建** | 完整主模組，含 CLI |
| `src/db_init.py` | 修改 | `CREATE TABLE` 加入新欄位 |
| `src/db_manager_gui.py` | 修改 | `_ensure_schema` 加 migration |
| `src/review_tool.py` | 修改 | 答案鍵 UI + diff 顯示 + 確認寫回 |
| `src/db_exporter.py` | 修改 | 選項讀取優先讀 `corrected_text` |
| `src/db_exporter_gui.py` | 修改 | 同上（GUI 路徑） |
| `ai_config.yaml` | 修改 | 新增 `answer_verify` 區塊 |
| `CODEBASE_GUIDE.md` | 修改 | 補充 `answer_verifier.py` 說明段落 |

---

## 十、實作順序建議

1. **Schema 先行**：`db_init.py` + `db_manager_gui.py` migration → 確認 DB 結構正確
2. **answer_verifier.py Layer 1**：只實作規則檢查 + `--dry-run`，不需要 API Key 即可測試
3. **answer_verifier.py Layer 2**：加入啟發式篩選 + AI 批次驗證
4. **review_tool 答案鍵標記**：先實作 `correct_answer` 標記與儲存（UI 最簡版）
5. **review_tool diff 顯示**：加入 `corrected_text` 對照 UI
6. **db_exporter 出庫整合**：優先讀 `corrected_text`
7. **端到端測試**：用既有測試資料庫跑完整流程

---

## 十一、設計決策備忘

| 決策點 | 選擇 | 原因 |
|--------|------|------|
| corrected_text 寫入門檻 | 有具體建議就寫，無閾值限制 | corrected_text 只是建議欄位，人工最終確認，寫了不等於採用 |
| UI 預設選項門檻 | confidence ≥ 0.80 預設採用 | 低於 0.88（second-verify 自動更新門檻）因為有人工兜底 |
| 前置啟發式篩選 | 預設開啟，`--full` 可關閉 | 平衡 API 成本與覆蓋率 |
| 原始 text 保留 | 永遠保留，出庫優先讀 corrected_text | 與 questions.corrected_content 設計哲學一致 |
| 獨立腳本 vs main.py 旗標 | 獨立腳本 `answer_verifier.py` | 不需要 PDF，與入庫管線完全解耦 |
