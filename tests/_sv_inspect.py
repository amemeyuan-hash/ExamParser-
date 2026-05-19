"""冒煙測試結果驗收：確認 Q1 的 second_verify 欄位狀態。"""
import json, os, sys

path = os.path.join(os.path.dirname(os.path.dirname(__file__)),
                    "data", "output", "question_entities.json")
data = json.load(open(path, encoding="utf-8"))

q1 = data[0]
sv = q1.get("second_verify")

print("=" * 60)
print(f"Q{q1['question_no']}  page={q1['page']}")
print(f"  has_review   : {q1.get('has_review')}")
print(f"  stem_text    : {(q1.get('stem_text') or '')[:60]}")
print()
if sv:
    print(f"  second_verify.confidence : {sv.get('confidence')}")
    print(f"  second_verify.changes    : {sv.get('changes')}")
    print(f"  second_verify.stem       : {(sv.get('stem') or '')[:60]}")
    print(f"  second_verify.options    : {sv.get('options')}")
else:
    print("  ⚠ second_verify 欄位不存在")
print("=" * 60)

# 驗收斷言
PASS = True
if sv is None:
    print("FAIL：second_verify 欄位未寫入")
    PASS = False
conf = (sv or {}).get("confidence", 999)
if conf >= 0.88:
    print("FAIL：confidence >= 0.88 但 stem_text 預期被更新（本次低信心，不應更新）")
    PASS = False
if conf < 0.60 and not q1.get("has_review"):
    print(f"FAIL：confidence={conf} < 0.60 但 has_review 未被設為 True")
    PASS = False
orig_stem = "1. "  # 原始 stem_text 開頭
if q1.get("stem_text", "").startswith(orig_stem):
    print("OK：stem_text 未被覆蓋（低信心，正確）")
else:
    print("WARN：stem_text 開頭異常，請手動確認")

# 確認其他題目未受影響
contaminated = [e for e in data[1:] if e.get("second_verify")]
if contaminated:
    print(f"FAIL：{len(contaminated)} 道非目標題目出現了 second_verify 欄位")
    PASS = False
else:
    print(f"OK：其餘 {len(data)-1} 道題目未受影響")

print()
print("結論：", "PASS" if PASS else "FAIL")
