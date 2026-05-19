# src/main.py
# 第二階段：Marker OCR 管線
# 第三階段：LaTeX 轉 Word 輸出
# 環境：venv_marker（Python 3.11.9）
#
# 單檔執行（預設路徑）：
#   python src/main.py --input data/input/sample.pdf
#
# 指定測試場次資料夾（結果自動存入 <run-dir>/<pdf檔名>/）：
#   python src/main.py --input data/input/sample.pdf --run-dir data/output/runs/20260331_01
#
# 直接從已有 JSON 輸出 Word（跳過 OCR）：
#   python src/main.py --json data/output/extracted_data.json --word
#
# 完整流程（OCR + Word 輸出）：
#   python src/main.py --input data/input/sample.pdf --word

import os
import sys
import json
import argparse

# 確保無論從哪個目錄執行，都能找到 src/ 模組
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from extractor import ExamExtractor

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    parser = argparse.ArgumentParser(description="台灣考卷 PDF 解析工具")
    parser.add_argument(
        "--input", type=str, default=None,
        help="PDF 檔案路徑（與 --json 二擇一）"
    )
    parser.add_argument(
        "--json", type=str, default=None,
        help="直接指定已有的 extracted_data.json（搭配 --word 跳過 OCR）"
    )
    parser.add_argument(
        "--run-dir", type=str, default=None,
        help="測試場次根目錄（e.g. data/output/runs/20260331_01）。"
             "指定後，輸出路徑自動設為 <run-dir>/<pdf檔名>/extracted_data.json，"
             "圖片存至 <run-dir>/<pdf檔名>/figures/，並自動開啟圖片截取。"
    )
    parser.add_argument(
        "--output", type=str, default=None,
        help="JSON 輸出路徑（未指定 --run-dir 時使用，預設 data/output/extracted_data.json）"
    )
    parser.add_argument(
        "--figures", action="store_true",
        help="截取 Figure 圖片（未使用 --run-dir 時需明確指定）"
    )
    parser.add_argument(
        "--doclayout", action="store_true",
        help="啟用 DocLayout-YOLO 補建 Figure（需安裝 doclayout-yolo）"
    )
    parser.add_argument(
        "--word", action="store_true",
        help="將 JSON 結果轉出為 Word (.docx) 文件（需安裝 python-docx, latex2mathml, lxml）"
    )
    parser.add_argument(
        "--output-word", type=str, default=None,
        help="Word 輸出路徑（預設與 JSON 同目錄，副檔名改為 .docx）"
    )
    parser.add_argument(
        "--layout-config", type=str, default=None,
        help="版型配置 YAML 路徑（e.g. layout_configs/NA114.yaml）；"
             "指定後可修正 SectionHeader 分節邏輯並自動標注 block role"
    )
    parser.add_argument(
        "--rescue-forms", action="store_true",
        help="Phase 4：用 Claude Vision 補救 Form 塌縮 block，展開為逐題合成 block（需 --input 提供 PDF）"
    )
    parser.add_argument(
        "--classify", action="store_true",
        help="用 AI 對 blocks 填入 role 欄位（需 ai_config.yaml 與 ANTHROPIC_API_KEY）"
    )
    parser.add_argument(
        "--verify", action="store_true",
        help="用 AI 審查 OCR 品質，輸出 verification_report.json（需 ai_config.yaml）"
    )
    parser.add_argument(
        "--group", action="store_true",
        help="用規則引擎將 blocks 聚合為 question_entities.json"
    )
    parser.add_argument(
        "--ai-config", type=str, default="ai_config.yaml",
        help="AI API 設定 YAML 路徑（預設 ai_config.yaml）"
    )
    parser.add_argument(
        "--correct", action="store_true",
        help="用 Claude Vision 自動修正 OCR 問題，將修正結果寫入 corrected_content 欄位"
             "（需 --input 指定原始 PDF，建議先執行 --verify）"
    )
    parser.add_argument(
        "--review-word", type=str, nargs="?", const="", default=None,
        help="從 question_entities.json 輸出人工審核用 Word（不帶路徑則自動命名）"
    )
    parser.add_argument(
        "--vision-rebuild", action="store_true",
        help="Phase 4.6：Vision 整頁重建 + 多源交叉驗證 + AI 信心度評鑑"
             "（需 --input 指定原始 PDF，建議先執行 --group）"
    )
    parser.add_argument(
        "--math-fix", action="store_true",
        help="Phase 7a：數學公式精準修復，對 Equation block 及可疑 inline LaTeX"
             "使用數學專項 Prompt 重新辨識（需 --input 指定原始 PDF）"
    )
    parser.add_argument(
        "--second-verify", action="store_true",
        help="Phase 4.5：對 has_review 或低信心度題目做整題截圖 Vision 二次驗證（需 --input PDF，建議先執行 --group）",
    )
    args = parser.parse_args()

    # ── 模式判斷 ──────────────────────────────────────────────────────────────

    # 解析 ai_config 路徑（後續步驟共用）
    ai_cfg_path = args.ai_config
    if not os.path.isabs(ai_cfg_path):
        ai_cfg_path = os.path.join(BASE_DIR, ai_cfg_path)

    # --json 模式：直接從現有 JSON 輸出 Word 或進行 Phase 4 處理
    # 若同時指定 --input，則 --input 僅作為 --correct 截圖用的 PDF 路徑（不重跑 OCR）
    if args.json:
        if not os.path.exists(args.json):
            print(f"找不到 JSON：{args.json}")
            return

        json_path = args.json
        run_dir   = os.path.dirname(json_path)

        with open(json_path, encoding="utf-8") as f:
            pages = json.load(f)

        # 防呆：--classify / --group 需要 extracted_data.json（每個物件含 'blocks' 欄位），
        # 而非 question_entities.json（每個物件含 'stem_text' 欄位）。
        if pages and isinstance(pages[0], dict) and 'blocks' not in pages[0]:
            print("❌ 指定的 JSON 格式不符：")
            print("   --classify / --verify / --group 需要 extracted_data.json（OCR 原始輸出）")
            print("   而非 question_entities.json（--group 的輸出結果）")
            print("   請改用：--json data/output/extracted_data.json")
            return

        # --json 模式下若指定 --layout-config，對已載入的 blocks 補套用版型規則
        # （--input 模式下此步驟在 ExamExtractor 內完成；--json 模式需手動補）
        if args.layout_config:
            from layout_config import LayoutConfig
            cfg_path = args.layout_config
            if not os.path.isabs(cfg_path):
                cfg_path = os.path.join(BASE_DIR, cfg_path)
            lc = LayoutConfig(cfg_path)
            print(f"[--json] 套用版型配置：{cfg_path}")
            for page_obj in pages:
                # 過濾頁首忽略區域
                page_obj["blocks"] = lc.filter_ignored(page_obj["blocks"])
                # 為尚未設定 role 的 block 套用版型規則（不覆蓋已有 role）
                lc.apply_roles(page_obj["blocks"])
            # 傳遞 section_gate / rule_fallback 至 EntityGrouper
            args._section_gate  = lc.section_gate
            args._rule_fallback = lc.rule_fallback

        if args.word:
            _export_word(json_path, args.output_word, image_base_dir=BASE_DIR)

        _run_phase4(pages, json_path, run_dir, ai_cfg_path, args)

        if args.review_word is not None:
            _export_review_word(json_path, args.review_word, run_dir)

        if not args.word and not any([args.classify, args.verify, args.correct, args.group, args.second_verify]) and args.review_word is None:
            print("提示：指定 --json 時請同時加上 --word / --classify / --verify / --correct / --group / --second-verify / --review-word。")
        return

    # --input 模式：OCR 提取（+ 可選 Word 輸出）
    if not args.input:
        args.input = os.path.join(BASE_DIR, "data", "input", "sample.pdf")

    if not os.path.exists(args.input):
        print(f"找不到檔案: {args.input}")
        return

    # 解析輸出路徑
    pdf_stem = os.path.splitext(os.path.basename(args.input))[0]

    if args.run_dir:
        sample_dir = os.path.join(args.run_dir, pdf_stem)
        json_path  = os.path.join(sample_dir, "extracted_data.json")
        figure_dir = os.path.join(sample_dir, "figures")
    else:
        json_path  = args.output or os.path.join(BASE_DIR, "data", "output", "extracted_data.json")
        figure_dir = os.path.join(BASE_DIR, "data", "output", "figures") if args.figures else None

    # --word 需要圖片才能嵌入，自動開啟截圖
    if args.word and not figure_dir:
        figure_dir = os.path.join(os.path.dirname(json_path), "figures")

    print(f"開始解析: {args.input}")
    if figure_dir:
        print(f"Figure 截圖輸出至: {figure_dir}")

    layout_config = None
    if args.layout_config:
        from layout_config import LayoutConfig
        cfg_path = args.layout_config
        if not os.path.isabs(cfg_path):
            cfg_path = os.path.join(BASE_DIR, cfg_path)
        layout_config = LayoutConfig(cfg_path)
        print(f"版型配置：{cfg_path}")
        # 傳遞 section_gate / rule_fallback 至 EntityGrouper（via _run_phase4）
        args._section_gate  = layout_config.section_gate
        args._rule_fallback = layout_config.rule_fallback

    extractor = ExamExtractor(
        args.input,
        figure_output_dir=figure_dir,
        image_path_base=BASE_DIR,
        use_doclayout=args.doclayout,
        layout_config=layout_config,
    )
    data = extractor.extract_raw_data()

    os.makedirs(os.path.dirname(json_path), exist_ok=True)
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=4)

    total_blocks = sum(len(p["blocks"]) for p in data)
    print(f"解析完成：{len(data)} 頁，共 {total_blocks} 個區塊")
    print(f"結果存至: {json_path}")

    if args.word:
        _export_word(json_path, args.output_word, image_base_dir=BASE_DIR)

    _run_phase4(data, json_path, os.path.dirname(json_path), ai_cfg_path, args)


def _run_phase4(pages, json_path, run_dir, ai_cfg_path, args):
    """Phase 4：Role 分類 → 內容驗證 → 題目實體聚合。"""

    # Step 0：Form 塌縮補救（需 --input 指定 PDF）
    if args.rescue_forms:
        pdf_path = getattr(args, "input", None)
        if not pdf_path or not os.path.exists(pdf_path):
            print("--rescue-forms 需要 --input 指定原始 PDF 路徑（且檔案必須存在）")
        else:
            print("Phase 4：Form 塌縮補救中…")
            from form_rescuer import FormRescuer
            rescuer = FormRescuer(ai_cfg_path, pdf_path)
            count = rescuer.rescue_all(pages)
            with open(json_path, "w", encoding="utf-8") as f:
                json.dump(pages, f, ensure_ascii=False, indent=4)
            print(f"  補救完成：{count} 個 Form block 已展開 → {json_path}")

    # Step 1：AI Role Classification
    if args.classify:
        print("Phase 4：AI Role 分類中…")
        from role_classifier import RoleClassifier
        clf = RoleClassifier(ai_cfg_path)
        clf.classify_all(pages)
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(pages, f, ensure_ascii=False, indent=4)
        classified = sum(
            1 for p in pages for b in p["blocks"] if b.get("role") is not None
        )
        needs_review = sum(
            1 for p in pages for b in p["blocks"] if b.get("needs_review")
        )
        print(f"  分類完成：{classified} 個 block 已標注 role，{needs_review} 個需人工審核")
        print(f"  結果覆寫至：{json_path}")

    # Step 2：Content Verification（選用）
    if args.verify:
        print("Phase 4：AI OCR 品質驗證中…")
        from content_verifier import ContentVerifier
        vrf = ContentVerifier(ai_cfg_path)
        vrf.verify_all(pages)
        report = vrf.build_report(pages)
        report_path = os.path.join(run_dir, "verification_report.json")
        with open(report_path, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=4)
        print(f"  驗證完成：{len(report)} 個 block 有 OCR 問題 → {report_path}")

    # Step 2b：OCR 自動修正（選用，需 --input 指定原始 PDF）
    if args.correct:
        pdf_path = getattr(args, "input", None)
        if not pdf_path or not os.path.exists(pdf_path):
            print("--correct 需要 --input 指定原始 PDF 路徑（且檔案必須存在）")
        else:
            print("Phase 4：OCR 自動修正中…")
            from ocr_corrector import OcrCorrector
            corrector = OcrCorrector(ai_cfg_path, pdf_path)
            count = corrector.correct_all(pages)
            with open(json_path, "w", encoding="utf-8") as f:
                json.dump(pages, f, ensure_ascii=False, indent=4)
            print(f"  修正完成：{count} 個 block 已寫入 corrected_content → {json_path}")

    # Step 2c：數學公式精準修復（選用，需 --input 指定原始 PDF）
    if args.math_fix:
        pdf_path = getattr(args, "input", None)
        if not pdf_path or not os.path.exists(pdf_path):
            print("--math-fix 需要 --input 指定原始 PDF 路徑（且檔案必須存在）")
        else:
            print("Phase 7a：數學公式精準修復中…")
            from math_fixer import MathFixer
            fixer = MathFixer(ai_cfg_path, pdf_path)
            count = fixer.fix_all(pages)
            with open(json_path, "w", encoding="utf-8") as f:
                json.dump(pages, f, ensure_ascii=False, indent=4)
            print(f"  修復完成：{count} 個 block 已更新 corrected_content → {json_path}")

    # Step 3：Entity Grouping（選用）
    if args.group:
        print("Phase 4：題目實體聚合中…")
        from entity_grouper import EntityGrouper
        _section_gate    = getattr(args, "_section_gate", None)
        _rule_fallback   = getattr(args, "_rule_fallback", False)
        entities = EntityGrouper().group(
            pages,
            section_gate=_section_gate,
            use_rule_fallback=_rule_fallback,
        )
        entity_path = os.path.join(run_dir, "question_entities.json")
        with open(entity_path, "w", encoding="utf-8") as f:
            json.dump(entities, f, ensure_ascii=False, indent=4)
        needs_review = sum(1 for e in entities if e.get("has_review"))
        print(f"  聚合完成：{len(entities)} 道題目，{needs_review} 道含需審核 block → {entity_path}")

    # Step 4：Vision 整頁重建 + 多源交叉驗證（選用，需先執行 --group）
    if getattr(args, "vision_rebuild", False):
        pdf_path = getattr(args, "input", None)
        if not pdf_path or not os.path.exists(pdf_path):
            print("--vision-rebuild 需要 --input 指定原始 PDF 路徑（且檔案必須存在）")
        else:
            entity_path = os.path.join(run_dir, "question_entities.json")
            if not os.path.exists(entity_path):
                print("--vision-rebuild 需要先執行 --group 產生 question_entities.json")
            else:
                print("Phase 4.6：Vision 整頁重建 + 多源交叉驗證中…")
                with open(entity_path, encoding="utf-8") as f:
                    current_entities = json.load(f)

                from page_vision_rebuilder import PageVisionRebuilder
                rebuilder = PageVisionRebuilder(ai_cfg_path, pdf_path)
                vision_pages = rebuilder.rebuild_pages(pages, current_entities)

                from result_arbiter import ResultArbiter
                arbiter = ResultArbiter(ai_cfg_path, pdf_path)
                final_entities = arbiter.arbitrate(current_entities, vision_pages)

                with open(entity_path, "w", encoding="utf-8") as f:
                    json.dump(final_entities, f, ensure_ascii=False, indent=4)

                rebuilt = sum(
                    1 for e in final_entities
                    if e.get("arbiter", {}).get("was_divergent")
                )
                low_conf = sum(
                    1 for e in final_entities
                    if e.get("arbiter", {}).get("confidence", 1.0) < 0.8
                )
                print(f"  仲裁完成：{rebuilt} 道題目經過重建，{low_conf} 道信心度 < 0.8 → {entity_path}")

    # Step 4.5：整題截圖二次驗證（選用，需先執行 --group）
    if getattr(args, "second_verify", False):
        pdf_path = getattr(args, "input", None)
        entity_path = os.path.join(run_dir, "question_entities.json")
        if not pdf_path or not os.path.exists(pdf_path):
            print("  ⚠ --second-verify 需要 --input 指定原始 PDF，跳過")
        elif not os.path.exists(entity_path):
            print("  ⚠ 找不到 question_entities.json，請先執行 --group，跳過")
        else:
            print("Phase 4.5：整題截圖 Vision 二次驗證中…")
            with open(entity_path, encoding="utf-8") as f:
                entities = json.load(f)
            from second_verifier import SecondVerifier
            verifier = SecondVerifier(ai_cfg_path, pdf_path)
            entities = verifier.verify(entities)
            with open(entity_path, "w", encoding="utf-8") as f:
                json.dump(entities, f, ensure_ascii=False, indent=4)
            flagged = sum(1 for e in entities if e.get("second_verify"))
            updated = sum(
                1 for e in entities
                if (e.get("second_verify") or {}).get("confidence", 0) >= 0.88
            )
            print(f"  二次驗證完成：{flagged} 題驗證，{updated} 題已更新 stem_text → {entity_path}")


def _export_review_word(json_path, output_path, run_dir):
    """從 question_entities.json 輸出人工審核用 Word。"""
    from exporter import EntityReviewExporter

    entity_path = os.path.join(run_dir, "question_entities.json")
    if not os.path.exists(entity_path):
        print(f"找不到 question_entities.json，請先執行 --group：{entity_path}")
        return

    if not output_path:
        base = os.path.splitext(entity_path)[0]
        output_path = base + "_review.docx"

    print("輸出人工審核 Word 中…")
    EntityReviewExporter(
        entity_path,
        output_path,
        image_base_dir=os.path.dirname(json_path),
    ).export()


def _export_word(json_path, output_word_path, image_base_dir=None):
    """從 JSON 呼叫 ExamExporter 輸出 Word 文件。"""
    from exporter import ExamExporter

    if not output_word_path:
        base = os.path.splitext(json_path)[0]
        output_word_path = base + ".docx"

    print(f"轉換 Word 輸出中…")
    ExamExporter(
        json_path,
        output_word_path,
        image_base_dir=image_base_dir,
    ).export()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n中斷執行")
        sys.exit(0)
    except Exception as e:
        print(f"❌ 執行失敗：{e}")
        sys.exit(1)
