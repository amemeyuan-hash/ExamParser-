"""預檢：找出 question_entities.json 中自然觸發 --second-verify 的題目。"""
import json, sys, os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(__file__)), "src"))
from second_verifier import SecondVerifier

data = json.load(open(
    os.path.join(os.path.dirname(os.path.dirname(__file__)),
                 "data", "output", "question_entities.json"),
    encoding="utf-8"
))

v = object.__new__(SecondVerifier)
v.conf_update = 0.88
v.conf_flag   = 0.60

targets = v._select_targets(data)
print(f"自然觸發題數：{len(targets)}")
for i in targets:
    e = data[i]
    stem = (e.get("stem_text") or "")[:50]
    opts = len(e.get("options", []))
    arb  = (e.get("arbiter") or {}).get("confidence", "N/A")
    print(f"  idx={i}  Q{e['question_no']}  has_review={e.get('has_review')}  options={opts}  arb_conf={arb}")
    print(f"    stem: {stem}")
