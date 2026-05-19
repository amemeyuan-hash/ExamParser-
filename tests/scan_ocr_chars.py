#!/usr/bin/env python
# tests/scan_ocr_chars.py
# 掃描 extracted_data.json 中已知 OCR 孤立字元替換問題
#
# 使用方式：
#   .\venv_marker\Scripts\python.exe tests\scan_ocr_chars.py                  # 掃描所有 runs
#   .\venv_marker\Scripts\python.exe tests\scan_ocr_chars.py data/output/runs/<run>  # 指定 run
#   .\venv_marker\Scripts\python.exe tests\scan_ocr_chars.py path/to/extracted_data.json

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

# ── 已知替換模式 ───────────────────────────────────────────────────────────────
#
# 格式：(pattern, wrong_char, correct_char, description)
# pattern 只在數學語境下才構成誤讀，純中文語境中的「乙」不在此列。
#
SUBSTITUTION_RULES: list[tuple[re.Pattern, str, str, str]] = [
    (
        re.compile(r'乙[A-Z]{2,4}'),
        "乙", "∠",
        "∠→乙（角名語境，如 乙ABC = ∠ABC）",
    ),
    (
        re.compile(r'乙\s*\d+\s*[°度]'),
        "乙", "∠",
        "∠→乙（度數語境，如 乙30° = ∠30°）",
    ),
]


def scan_file(json_path: str) -> list[dict]:
    """掃描單一 extracted_data.json，回傳疑似替換清單。"""
    try:
        with open(json_path, encoding="utf-8") as f:
            pages = json.load(f)
    except Exception as e:
        print(f"  [ERROR] 無法讀取 {json_path}：{e}")
        return []

    findings = []
    for page_obj in pages:
        page_no = page_obj.get("page")
        for i, block in enumerate(page_obj.get("blocks", [])):
            for field in ("content", "corrected_content"):
                text = block.get(field) or ""
                if not text:
                    continue
                for pat, wrong, correct, desc in SUBSTITUTION_RULES:
                    m = pat.search(text)
                    if m:
                        findings.append({
                            "page":        page_no,
                            "block_index": i,
                            "field":       field,
                            "role":        block.get("role", ""),
                            "match":       m.group(),
                            "wrong":       wrong,
                            "correct":     correct,
                            "desc":        desc,
                            "snippet":     text[:200].replace("\n", " "),
                        })
    return findings


def collect_json_files(target: str) -> list[Path]:
    p = Path(target)
    if p.is_file() and p.name == "extracted_data.json":
        return [p]
    if p.is_dir():
        return sorted(p.rglob("extracted_data.json"))
    return []


def main() -> None:
    target = sys.argv[1] if len(sys.argv) > 1 else "data/output"
    json_files = collect_json_files(target)

    if not json_files:
        print(f"找不到 extracted_data.json：{target}")
        sys.exit(1)

    total_findings = 0
    scanned_files  = 0

    for jf in json_files:
        findings = scan_file(str(jf))
        scanned_files += 1
        if findings:
            total_findings += len(findings)
            print(f"\n[{jf}]")
            for f in findings:
                print(f"  p{f['page']} block[{f['block_index']}] {f['field']} ({f['role']})")
                print(f"    匹配：{f['match']!r}  ->  應為「{f['correct']}」")
                print(f"    原因：{f['desc']}")
                print(f"    {f['snippet']}")

    print(f"\n{'─'*60}")
    print(f"掃描 {scanned_files} 個檔案｜發現 {total_findings} 筆疑似 OCR 字元替換")
    print(f"{'─'*60}")

    if total_findings > 0:
        print("\n建議處置：")
        print("  1. 手動確認上述 block 是否為真實誤讀")
        print("  2. 若確認，可重跑 --correct 讓 OcrCorrector 對照圖片修正")
        print("  3. 或直接在 question_entities.json 中手動替換 stem_text")
        sys.exit(1)


if __name__ == "__main__":
    main()
