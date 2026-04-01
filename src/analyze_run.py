# src/analyze_run.py
# 多頁測試結果分析工具
#
# 讀取 extracted_data.json，輸出：
#   - 逐頁 Figure 統計（來源分佈）
#   - 異常大 Form block 警告（疑似 Form 塌縮）
#   - 每回（pages_per_round 頁一組）的摘要
#
# 使用方式：
#   python src/analyze_run.py --run-dir data/output/runs/20260401_01 --input <pdf名稱>
#   python src/analyze_run.py --json data/output/extracted_data.json
#   python src/analyze_run.py --json ... --pages-per-round 4

import os
import sys
import json
import argparse

# Form block 面積佔頁面比例超過此值時視為異常（疑似塌縮）
FORM_AREA_WARN_RATIO = 0.25

# Figure 最小面積門檻（pt²），低於此值視為可疑小框
MIN_FIGURE_AREA = 30 * 30


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def analyze(data, pages_per_round):
    total_pages = len(data)
    print(f"總頁數：{total_pages}　每回：{pages_per_round} 頁　共 {total_pages // pages_per_round} 回\n")
    print("=" * 72)

    round_num = 0
    for i, page in enumerate(data):
        # 每回開始時印標題
        if i % pages_per_round == 0:
            round_num += 1
            round_end = min(i + pages_per_round - 1, total_pages - 1)
            print(f"\n【第 {round_num} 回】P{i+1}–P{round_end+1}")
            print("-" * 40)

        page_no = page["page"]
        blocks  = page["blocks"]

        # Figure 統計
        figures = [b for b in blocks if b["block_type"] == "Figure"]
        by_src  = {}
        for b in figures:
            s = b.get("source", "marker")
            by_src[s] = by_src.get(s, 0) + 1

        fig_summary = ", ".join(f"{s}×{n}" for s, n in sorted(by_src.items())) or "0"
        print(f"  P{page_no}  Figure={len(figures):2d} ({fig_summary})")

        # 警告：0 Figure（排除無圖型考卷版型）
        if len(figures) == 0:
            print(f"       ⚠ Figure=0，無圖偵測")

        # 警告：異常大的 Form block
        for b in blocks:
            if b["block_type"] != "Form":
                continue
            x0, y0, x1, y1 = b["bbox"]
            w, h = x1 - x0, y1 - y0
            # 取頁面尺寸估算（從最大 block bbox 推估）
            all_bboxes = [bl["bbox"] for bl in blocks]
            page_w = max(bb[2] for bb in all_bboxes)
            page_h = max(bb[3] for bb in all_bboxes)
            area_ratio = (w * h) / (page_w * page_h) if page_w * page_h > 0 else 0
            if area_ratio >= FORM_AREA_WARN_RATIO:
                print(f"       🔴 Form 塌縮警告：bbox=[{int(x0)},{int(y0)},{int(x1)},{int(y1)}] "
                      f"{int(w)}×{int(h)}pt，佔頁面 {area_ratio:.0%}")

    print("\n" + "=" * 72)
    _print_totals(data)


def _print_totals(data):
    total_figs = 0
    src_total  = {}
    form_warn  = 0

    for page in data:
        blocks = page["blocks"]
        for b in blocks:
            if b["block_type"] == "Figure":
                total_figs += 1
                s = b.get("source", "marker")
                src_total[s] = src_total.get(s, 0) + 1
            elif b["block_type"] == "Form":
                x0, y0, x1, y1 = b["bbox"]
                all_bboxes = [bl["bbox"] for bl in blocks]
                page_w = max(bb[2] for bb in all_bboxes)
                page_h = max(bb[3] for bb in all_bboxes)
                area_ratio = ((x1-x0)*(y1-y0)) / (page_w*page_h) if page_w*page_h > 0 else 0
                if area_ratio >= FORM_AREA_WARN_RATIO:
                    form_warn += 1

    print(f"\n全文統計：")
    print(f"  Figure 總數：{total_figs}")
    for s, n in sorted(src_total.items()):
        print(f"    {s:<15} {n}")
    if form_warn:
        print(f"  🔴 Form 塌縮警告頁數：{form_warn}")
    else:
        print(f"  Form 塌縮：無")


def main():
    parser = argparse.ArgumentParser(description="多頁測試結果分析工具")
    parser.add_argument("--run-dir", default=None,
                        help="測試場次根目錄（需同時指定 --input）")
    parser.add_argument("--input", default=None,
                        help="PDF 檔名（不含副檔名），配合 --run-dir 使用")
    parser.add_argument("--json", default=None,
                        help="直接指定 extracted_data.json 路徑")
    parser.add_argument("--pages-per-round", type=int, default=2,
                        help="每回頁數（預設 2）")
    args = parser.parse_args()

    # 解析 JSON 路徑
    if args.run_dir and args.input:
        pdf_stem = os.path.splitext(os.path.basename(args.input))[0]
        json_path = os.path.join(args.run_dir, pdf_stem, "extracted_data.json")
    elif args.json:
        json_path = args.json
    else:
        print("錯誤：請指定 --json，或同時指定 --run-dir 與 --input")
        sys.exit(1)

    if not os.path.exists(json_path):
        print(f"錯誤：找不到 JSON：{json_path}")
        sys.exit(1)

    data = load_json(json_path)
    analyze(data, args.pages_per_round)


if __name__ == "__main__":
    main()
