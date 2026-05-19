"""檢查 question_entities.json 的 question_no 分布，找出重複。"""
import json, os
from collections import Counter

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
data = json.load(open(os.path.join(BASE, "data", "output", "question_entities.json"), encoding="utf-8"))

print(f"共 {len(data)} 道題")
print(f"{'idx':>4}  {'Q':>4}  {'section':>3}  has_review  options  stem[:40]")
print("-" * 72)
for i, e in enumerate(data):
    q   = e.get("question_no")
    sec = e.get("section_id", "?")
    hr  = e.get("has_review")
    opt = len(e.get("options", []))
    stem = (e.get("stem_text") or "")[:40]
    print(f"{i:>4}  {str(q):>4}  {str(sec):>3}  {str(hr):<11} {opt:<8} {stem}")

qno_counts = Counter(e.get("question_no") for e in data)
dups = {q: c for q, c in qno_counts.items() if c > 1}
print()
if dups:
    print(f"重複 question_no：{dups}")
else:
    print("無重複 question_no")
