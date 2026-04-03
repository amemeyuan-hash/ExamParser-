# src/role_classifier.py
# Phase 4 Step 1：用 AI 對每頁的 blocks 填入 role 欄位
#
# 設計原則：
#   - Figure / Equation 由 block_type 直接推斷，不送 AI（省 token）
#   - 每頁獨立分批，batch_size 由 ai_config.yaml 設定
#   - confidence < threshold 的 block 標記 needs_review = True
#   - 模型與 API key 全部從 ai_config.yaml 讀取，不硬寫在程式碼中

import json
import os
import yaml


class RoleClassifier:
    """
    Step 1：用 AI 對每頁的 blocks 填入 role 欄位。

    role 值域：
      question_stem  — 題幹（含題號，如「( )1.」「1.」）
      option         — 選項（A B C D 或 (甲)(乙)...）
      section        — 章節標題（一、選擇題 / 1-1 二元一次方程式 等）
      decoration     — 裝飾文字（年班號、評分說明等，與題目無關）
      figure         — 圖片（由 block_type 直接推斷）
      equation       — 獨立公式（由 block_type 直接推斷）
    """

    SYSTEM_PROMPT = (
        "你是台灣數學考卷的結構分析助理。\n"
        "請將每個 block 的 role 填入下列值之一：\n"
        "\n"
        "- question_stem：題幹。\n"
        "  【必要條件】block 內容以「阿拉伯數字 + 句點或全形句號」開頭，\n"
        "  前方可有括號（如 `( )1.`、`( ) 2.`、`1.`、`1．`）。\n"
        "  不論後方是 ABCD 選項（選擇題）、底線空格（填充題）或純敘述（計算題），一律為 question_stem。\n"
        "  ⚠ 若 current_section 含「填充題」或「計算題」，以數字開頭的段落一律標為 question_stem。\n"
        "  ⚠ 若 block 不以此格式開頭，即使語意像題目說明，也絕對不是 question_stem。\n"
        "\n"
        "- option：選項，以 A/B/C/D 或 (甲)(乙)(丙)(丁) 開頭的條列項目。\n"
        "\n"
        "- section：章節標題（如「一、選擇題」「二、填充題」「1-1 二元一次方程式」）。\n"
        "\n"
        "- continuation：屬於上一題的語意延續，被 OCR 意外切成獨立 block。\n"
        "  特徵：不以數字題號開頭，但語意明顯承接前一個題目（如接續的說明文字、表格）。\n"
        "\n"
        "- decoration：裝飾性文字，與題目無關（年班號、評分說明、頁碼、空白 Form 亂碼等）。\n"
        "\n"
        "輸入：JSON array，每項含 index（整數）、content（字串）、current_section（字串，目前所在的大題標題）。\n"
        "輸出：僅回傳 JSON array，每項含 index、role、confidence（0~1 的浮點數）。\n"
        "每個 block 都必須有 role，不得回傳 null。無法確定時 confidence < 0.7 並選最接近的值。\n"
        "不要輸出任何其他文字，只輸出 JSON array。"
    )

    def __init__(self, config_path="ai_config.yaml"):
        if not os.path.isabs(config_path):
            # 若為相對路徑，以 main.py 所在目錄（BASE_DIR）為基準
            base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            config_path = os.path.join(base, config_path)

        with open(config_path, encoding="utf-8") as f:
            cfg = yaml.safe_load(f)

        self.model      = cfg["model"]
        self.max_tok    = cfg.get("max_tokens", 2048)
        self.temp       = cfg.get("temperature", 0.0)
        self.batch_sz   = cfg.get("batch_size", 30)
        self.threshold  = cfg.get("confidence_threshold", 0.7)

        api_key = os.environ.get(cfg["api_key_env"])
        if not api_key:
            raise EnvironmentError(
                f"環境變數 {cfg['api_key_env']} 未設定，請先 set {cfg['api_key_env']}=sk-..."
            )

        import anthropic
        self.client = anthropic.Anthropic(api_key=api_key)

    def classify_page(self, blocks: list) -> list:
        """
        輸入：一頁的 block dict list（含 content / block_type）。
        輸出：同 list，role 欄位已填入；confidence < threshold 的 block 附加 needs_review=True。
        Figure / Equation 由 block_type 直接填入，不送 AI。
        已有 role 的 block（如 layout_config 已標注的）不覆蓋。
        """
        # 不需 AI 的 block 直接推斷 role
        for b in blocks:
            if b.get("role") is not None:
                continue
            btype = b.get("block_type", "")
            if btype == "Figure":
                b["role"] = "figure"
            elif btype == "Equation":
                b["role"] = "equation"

        # 建立每個 block 的 current_section context
        # layout_config.apply_roles() 在 extractor 階段已將 SectionHeader 標為 role="section"
        # 掃描同頁 blocks，追蹤最近的 section 標題
        current_section = ""
        section_map = {}
        for i, b in enumerate(blocks):
            if b.get("role") == "section":
                current_section = b.get("content", "")
            section_map[i] = current_section

        # 蒐集需要 AI 判斷的 block（role 仍為 null），附帶 current_section
        ai_targets = [
            {
                "index": i,
                "content": b.get("content", "") or "",
                "current_section": section_map.get(i, ""),
            }
            for i, b in enumerate(blocks)
            if b.get("role") is None
        ]
        if not ai_targets:
            return blocks

        # 分批呼叫 API
        for batch_start in range(0, len(ai_targets), self.batch_sz):
            batch = ai_targets[batch_start: batch_start + self.batch_sz]
            results = self._call_api(batch)
            for r in results:
                idx = r.get("index")
                if idx is None or idx >= len(blocks):
                    continue
                b = blocks[idx]
                b["role"]       = r.get("role")
                b["confidence"] = round(float(r.get("confidence", 1.0)), 3)
                if b["confidence"] < self.threshold:
                    b["needs_review"] = True

        return blocks

    def classify_all(self, pages: list) -> list:
        """
        輸入：extract_raw_data 輸出的 pages（list[{page, blocks}]）。
        輸出：原 list（in-place 修改 blocks），每頁顯示進度。
        """
        for i, page_obj in enumerate(pages, 1):
            print(f"  [RoleClassifier] 第 {i}/{len(pages)} 頁…")
            self.classify_page(page_obj["blocks"])
        return pages

    def _call_api(self, items: list) -> list:
        """呼叫 Anthropic API，回傳解析後的 JSON list。"""
        payload = json.dumps(items, ensure_ascii=False)
        msg = self.client.messages.create(
            model=self.model,
            max_tokens=self.max_tok,
            temperature=self.temp,
            system=self.SYSTEM_PROMPT,
            messages=[{"role": "user", "content": payload}],
        )
        raw = msg.content[0].text.strip()
        # 防禦：模型有時在 JSON 前後加說明文字，嘗試擷取 JSON array
        if not raw.startswith("["):
            start = raw.find("[")
            end   = raw.rfind("]")
            if start != -1 and end != -1:
                raw = raw[start: end + 1]
        return json.loads(raw)
