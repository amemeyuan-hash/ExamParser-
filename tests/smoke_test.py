#!/usr/bin/env python
# tests/smoke_test.py
# Phase 8：E2E 煙霧測試 — 驗收三種版型的 Phase 4 管線輸出品質
#
# 使用方式（需在 venv_marker 環境下執行）：
#   .\venv_marker\Scripts\Activate.ps1
#   python tests/smoke_test.py --format na114
#   python tests/smoke_test.py --format ha114
#   python tests/smoke_test.py --format cap
#   python tests/smoke_test.py --all
#
# 設計原則：
#   - --skip-ocr（預設）：使用既有 extracted_data.json，只跑 Phase 4 分類/聚合
#   - 不使用 --correct / --math-fix，避免 API 呼叫開銷
#   - 輸出至 data/output/smoke_tests/<timestamp>/<format>/
#   - 最後印出 PASS / FAIL 摘要

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from datetime import datetime

# ── OCR 孤立字元替換偵測 ──────────────────────────────────────────────────────

# 已知 Marker OCR 對台灣數學考卷的字元替換模式：(pattern, description)
_OCR_SUBST_PATTERNS: list[tuple[re.Pattern, str]] = [
    (re.compile(r'乙[A-Z]{2,4}'),          "∠→乙（角名：乙ABC）"),
    (re.compile(r'乙\s*\d+\s*[°度]'),      "∠→乙（度數：乙30°）"),
]


def scan_ocr_substitutions(pages: list) -> list[dict]:
    """
    掃描 extracted_data.json pages，回傳疑似 OCR 字元替換的錯誤清單。
    每筆含 page / block_index / field / match / desc。
    """
    findings = []
    for page_obj in pages:
        p = page_obj.get("page")
        for i, block in enumerate(page_obj.get("blocks", [])):
            for field in ("content", "corrected_content"):
                text = block.get(field) or ""
                if not text:
                    continue
                for pat, desc in _OCR_SUBST_PATTERNS:
                    m = pat.search(text)
                    if m:
                        findings.append({
                            "page": p, "block_index": i,
                            "field": field, "match": m.group(), "desc": desc,
                        })
    return findings

# ── 路徑常數 ─────────────────────────────────────────────────────────────────
_TESTS_DIR   = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(_TESTS_DIR)
SRC_DIR      = os.path.join(PROJECT_ROOT, "src")
MAIN_PY      = os.path.join(SRC_DIR, "main.py")
SMOKE_OUT    = os.path.join(PROJECT_ROOT, "data", "output", "smoke_tests")

# venv_marker Python 執行檔（Windows）
PYTHON_EXE = os.path.join(PROJECT_ROOT, "venv_marker", "Scripts", "python.exe")
if not os.path.exists(PYTHON_EXE):
    PYTHON_EXE = sys.executable   # fallback：直接用目前環境

# ── 測試場景定義 ──────────────────────────────────────────────────────────────
#
# json       : 既有 extracted_data.json（--skip-ocr 模式使用）
# pdf        : 原始 PDF（--input 模式使用）
# layout     : layout_configs/ 下的 YAML 檔名（無則為 None）
# flags      : 額外管線旗標（list）
# min_q      : question_entities.json 最少題數
# need_latex : 是否要求至少一題含 $ LaTeX 標記
#
SCENARIOS: dict[str, dict] = {
    "na114": {
        "label": "NA114（雙欄選擇）",
        "pdf":   "data/input/sample1(NA114).pdf",
        "json":  "data/output/runs/20260330_01/sample1(NA114)/extracted_data.json",
        "layout": "layout_configs/NA114.yaml",
        "flags": ["--classify", "--group"],
        "min_q": 15,
        "need_latex": False,
    },
    "ha114": {
        "label": "HA114（外框選擇，含 rescue-forms）",
        "pdf":   "data/input/sample2(HA114).pdf",
        "json":  "data/output/runs/20260330_01/sample2(HA114)/extracted_data.json",
        "layout": None,
        "flags": ["--rescue-forms", "--classify", "--group"],
        "min_q": 5,
        "need_latex": False,
    },
    "cap": {
        "label": "CAP（單欄會考，112S_Math）",
        "pdf":   "data/input/會考題本/112S_Math.pdf",
        "json":  "data/output/runs/20260501_01/112S_Math/extracted_data.json",
        "layout": "layout_configs/CAP.yaml",
        "flags": ["--classify", "--group"],
        "min_q": 20,
        "need_latex": False,
    },
}


# ── 主要執行邏輯 ──────────────────────────────────────────────────────────────

def run_scenario(name: str, skip_ocr: bool, out_root: str) -> bool:
    sc     = SCENARIOS[name]
    out_dir = os.path.join(out_root, name)
    os.makedirs(out_dir, exist_ok=True)

    print(f"\n{'='*60}")
    print(f"  場景：{sc['label']}")
    print(f"  輸出：{os.path.relpath(out_dir, PROJECT_ROOT)}")
    print(f"{'='*60}")

    # ── 組裝 CLI ──
    cmd = [PYTHON_EXE, MAIN_PY]

    if skip_ocr:
        json_src = os.path.join(PROJECT_ROOT, sc["json"])
        if not os.path.exists(json_src):
            _fail(f"找不到既有 JSON：{json_src}  → 請先執行一次完整管線或取消 --skip-ocr")
            return False
        cmd += ["--json", json_src, "--input", os.path.join(PROJECT_ROOT, sc["pdf"])]
    else:
        pdf_src = os.path.join(PROJECT_ROOT, sc["pdf"])
        if not os.path.exists(pdf_src):
            _fail(f"找不到 PDF：{pdf_src}")
            return False
        cmd += ["--input", pdf_src]

    cmd += ["--run-dir", out_dir]

    if sc["layout"]:
        cmd += ["--layout-config", os.path.join(PROJECT_ROOT, sc["layout"])]

    cmd += sc["flags"]

    print(f"  CMD: {' '.join(os.path.basename(p) if os.sep in p else p for p in cmd)}")

    # ── 執行管線 ──
    result = subprocess.run(
        cmd,
        cwd=PROJECT_ROOT,
        env={**os.environ, "PYTHONIOENCODING": "utf-8", "TERM": "dumb"},
        capture_output=False,
        text=True,
    )

    if result.returncode != 0:
        _fail(f"main.py 退出碼 {result.returncode}")
        return False

    # ── 驗收輸出 ──
    pdf_stem  = os.path.splitext(os.path.basename(sc["pdf"]))[0]
    # --run-dir 模式下輸出在 <run-dir>/<pdf-stem>/
    out_sub = os.path.join(out_dir, pdf_stem)

    checks: list[tuple[bool, str]] = []
    pages: list[dict] = []

    # 1. extracted_data.json 存在且可解析
    ext_path = os.path.join(out_sub, "extracted_data.json")
    if skip_ocr:
        ext_path = os.path.join(PROJECT_ROOT, sc["json"])   # 使用已有的
    try:
        with open(ext_path, encoding="utf-8") as f:
            pages = json.load(f)
        blocks_total = sum(len(p.get("blocks", [])) for p in pages)
        checks.append((blocks_total > 0, f"extracted_data blocks > 0（實際 {blocks_total}）"))
    except Exception as e:
        checks.append((False, f"extracted_data.json 無法解析：{e}"))

    # 2. question_entities.json 存在且可解析
    ent_path = os.path.join(out_sub, "question_entities.json")
    entities: list[dict] = []
    try:
        with open(ent_path, encoding="utf-8") as f:
            entities = json.load(f)
        checks.append((len(entities) > 0, f"question_entities 不為空（{len(entities)} 題）"))
    except Exception as e:
        checks.append((False, f"question_entities.json 無法解析：{e}"))

    # 3. 題數達到最低要求
    checks.append((
        len(entities) >= sc["min_q"],
        f"題數 ≥ {sc['min_q']}（實際 {len(entities)}）",
    ))

    # 4. (section_id, question_no) 組合不重複（支援多大題重號的題本格式）
    q_keys = [
        (e.get("section_id", 0), e.get("question_no"))
        for e in entities
        if e.get("question_no") is not None
    ]
    dup_free = len(q_keys) == len(set(q_keys))
    checks.append((dup_free, f"(section_id, question_no) 無重複（共 {len(q_keys)} 個）"))

    # 5. 80% 以上有 stem_text
    with_stem = sum(1 for e in entities if e.get("stem_text", "").strip())
    ratio = with_stem / len(entities) if entities else 0
    checks.append((ratio >= 0.8, f"stem_text 覆蓋率 ≥ 80%（{with_stem}/{len(entities)} = {ratio:.0%}）"))

    # 6. OCR 孤立字元替換掃描（∠→乙 等已知模式）
    if pages:
        ocr_issues = scan_ocr_substitutions(pages)
        block_count = sum(len(p.get("blocks", [])) for p in pages)
        checks.append((
            len(ocr_issues) == 0,
            f"無 OCR 字元替換錯誤（掃描 {block_count} 個 block，發現 {len(ocr_issues)} 筆）",
        ))
        for iss in ocr_issues:
            print(f"    ⚠ p{iss['page']} block[{iss['block_index']}] {iss['field']}: "
                  f"{iss['match']!r} — {iss['desc']}")

    # 7. （選用）至少 1 題含 LaTeX
    if sc["need_latex"]:
        has_latex = any(
            "$" in (e.get("stem_text") or "")
            or any("$" in (o.get("option_text") or "") for o in e.get("options", []))
            for e in entities
        )
        checks.append((has_latex, "至少 1 題含 $ LaTeX 標記"))

    # ── 印出結果 ──
    passed = True
    for ok, desc in checks:
        mark = "  ✓" if ok else "  ✗"
        print(f"{mark} {desc}")
        if not ok:
            passed = False

    return passed


def _fail(msg: str):
    print(f"  ✗ {msg}")


# ── CLI ───────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="ExamParser E2E 煙霧測試")
    parser.add_argument(
        "--format", choices=list(SCENARIOS.keys()),
        help="要測試的版型（na114 / ha114 / cap）",
    )
    parser.add_argument("--all", action="store_true", help="執行所有場景")
    parser.add_argument(
        "--skip-ocr", dest="skip_ocr", action="store_true", default=True,
        help="使用既有 extracted_data.json（預設開啟，加快速度）",
    )
    parser.add_argument(
        "--no-skip-ocr", dest="skip_ocr", action="store_false",
        help="從 PDF 重新跑 OCR（耗時約 3-10 分鐘）",
    )
    args = parser.parse_args()

    if not args.format and not args.all:
        parser.print_help()
        sys.exit(1)

    ts       = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_root = os.path.join(SMOKE_OUT, ts)
    os.makedirs(out_root, exist_ok=True)

    formats = list(SCENARIOS.keys()) if args.all else [args.format]
    results: dict[str, bool] = {}

    for fmt in formats:
        results[fmt] = run_scenario(fmt, skip_ocr=args.skip_ocr, out_root=out_root)

    # ── 最終摘要 ──
    print(f"\n{'='*60}")
    print("  煙霧測試摘要")
    print(f"{'='*60}")
    all_pass = True
    for fmt, ok in results.items():
        mark = "PASS" if ok else "FAIL"
        print(f"  [{mark}]  {SCENARIOS[fmt]['label']}")
        if not ok:
            all_pass = False

    print()
    sys.exit(0 if all_pass else 1)


if __name__ == "__main__":
    main()
