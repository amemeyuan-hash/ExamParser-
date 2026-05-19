import json, os
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
data = json.load(open(os.path.join(BASE, "data", "output", "question_entities.json"), encoding="utf-8"))
print(f"total: {len(data)}")
# question_no list
qnos = [(i, e.get("question_no"), e.get("section_id"), e.get("has_review"), len(e.get("options",[]))) for i, e in enumerate(data)]
print("idx  Q   sec  hr   opts")
for idx, q, sec, hr, opts in qnos:
    print(f"{idx:>3}  {str(q):>3}  {str(sec):>3}  {str(hr):<5}  {opts}")
