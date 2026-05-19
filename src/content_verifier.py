# src/content_verifier.py
# Phase 4 Step 3（選用）：AI 審查 blocks 的文字品質
#
# 設計原則：
#   - 不修改 content，只附加 ocr_issues 診斷欄位
#   - 偵測：missing_char（缺字）/ broken_latex（LaTeX 殘缺）/ incomplete_question（題目不完整）
#   - 輸出 verification_report.json（只含有問題的 blocks）

import json
import os
import yaml


class ContentVerifier:
    """
    Step 3（選用）：AI 審查 blocks 的 OCR 文字品質。

    每個有問題的 block 附加 ocr_issues 欄位：
    {
      "issues": ["missing_char", "broken_latex", "incomplete_question"],  # 可複選
      "note": "簡短說明"
    }

    偵測項目：
      missing_char       — 明顯缺字（如「他今年___歲」中的空白、數字後斷句）
      broken_latex       — LaTeX 語法不完整（括號未閉合、命令截斷如「\\fra」）
      incomplete_question — 題幹可能被截斷（句子突然中止、選項數量不足）
    """

    SYSTEM_PROMPT = (
        "你是台灣數學考卷的 OCR 品質審查員。\n"
        "給你一頁的 block 列表（JSON array），每項含 index 與 content（可能含 LaTeX）。\n"
        "請找出以下問題（可複選）：\n"
        "- missing_char：內容有明顯缺字（中文語意斷裂、數字後接空白、OCR 未辨識的字元）\n"
        "- broken_latex：LaTeX 語法不完整（括號未閉合、命令截斷如 \\\\fra、\\\\sqr）；"
        "或聯立方程式結構截斷（\\\\left\\\\{ 未配對 \\\\right.、\\\\begin{cases} 未配對 \\\\end{cases}、"
        "\\\\begin{matrix} 未配對 \\\\end{matrix}、方程式行數明顯偏少如聯立方程只剩一行）\n"
        "- incomplete_question：題幹可能被截斷（句子突然中止、無法形成完整問句）\n"
        "\n"
        "輸出：JSON array，每項含 index、issues（list）、note（一句中文說明）。\n"
        "沒有問題的 block 不須出現在輸出中。\n"
        "只輸出 JSON array，不要其他文字。"
    )

    def __init__(self, config_path="ai_config.yaml"):
        if not os.path.isabs(config_path):
            base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            config_path = os.path.join(base, config_path)

        with open(config_path, encoding="utf-8") as f:
            cfg = yaml.safe_load(f)

        self.model    = cfg["model"]
        self.max_tok  = cfg.get("max_tokens", 2048)
        self.batch_sz = cfg.get("batch_size", 30)

        api_key = os.environ.get(cfg["api_key_env"])
        if not api_key:
            raise EnvironmentError(
                f"環境變數 {cfg['api_key_env']} 未設定，請先 set {cfg['api_key_env']}=sk-..."
            )

        import anthropic
        self.client = anthropic.Anthropic(api_key=api_key)

    def verify_page(self, blocks: list) -> list:
        """
        輸入/輸出：同一 blocks list（in-place）。
        有問題的 block 附加 ocr_issues 欄位。
        只傳送有 content 的 block（Figure 等無文字 block 不送）。
        """
        targets = [
            {"index": i, "content": b.get("content", "") or ""}
            for i, b in enumerate(blocks)
            if b.get("content")
        ]
        if not targets:
            return blocks

        for batch_start in range(0, len(targets), self.batch_sz):
            batch = targets[batch_start: batch_start + self.batch_sz]
            results = self._call_api(batch)
            for r in results:
                idx = r.get("index")
                if idx is None or idx >= len(blocks):
                    continue
                blocks[idx]["ocr_issues"] = {
                    "issues": r.get("issues", []),
                    "note":   r.get("note", ""),
                }
        return blocks

    def verify_all(self, pages: list) -> list:
        """
        輸入：pages（list[{page, blocks}]）。
        輸出：原 list（in-place），顯示進度。
        """
        for i, page_obj in enumerate(pages, 1):
            print(f"  [ContentVerifier] 第 {i}/{len(pages)} 頁…")
            self.verify_page(page_obj["blocks"])
        return pages

    def build_report(self, pages: list) -> list:
        """
        從已完成 verify 的 pages 中，整理有問題的 block 清單。
        回傳 list[{page, block_index, issues, note}]，供輸出至 verification_report.json。
        """
        report = []
        for page_obj in pages:
            for i, b in enumerate(page_obj["blocks"]):
                if b.get("ocr_issues"):
                    report.append({
                        "page":        page_obj["page"],
                        "block_index": i,
                        "content":     b.get("content", ""),
                        "issues":      b["ocr_issues"]["issues"],
                        "note":        b["ocr_issues"]["note"],
                    })
        return report

    def _call_api(self, items: list) -> list:
        payload = json.dumps(items, ensure_ascii=False)
        msg = self.client.messages.create(
            model=self.model,
            max_tokens=self.max_tok,
            temperature=0.0,
            system=self.SYSTEM_PROMPT,
            messages=[{"role": "user", "content": payload}],
        )
        raw = msg.content[0].text.strip()
        if not raw.startswith("["):
            start = raw.find("[")
            end   = raw.rfind("]")
            if start != -1 and end != -1:
                raw = raw[start: end + 1]
        return json.loads(raw)
