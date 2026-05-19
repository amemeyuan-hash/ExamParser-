"""3.2 批次測試準備：從備份還原，對 Q1/Q5/Q10 加 has_review=True。"""
import json, os, shutil

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BAK  = os.path.join(BASE, "data", "output", "question_entities.bak.json")
DST  = os.path.join(BASE, "data", "output", "question_entities.json")

shutil.copy2(BAK, DST)
print(f"已還原備份 → {DST}")

data = json.load(open(DST, encoding="utf-8"))

# section_id=1 限定，避免不同 section 的同號題重複觸發
TARGET = {(1, 1), (1, 5), (1, 10)}   # (section_id, question_no)
modified = []
for e in data:
    key = (e.get("section_id", 1), e.get("question_no"))
    if key in TARGET:
        e["has_review"] = True
        modified.append(e["question_no"])

with open(DST, "w", encoding="utf-8") as f:
    json.dump(data, f, ensure_ascii=False, indent=4)

print(f"已設定 has_review=True：Q{modified}")
print(f"共 {len(data)} 道題，預期觸發 {len(modified)} 道")
