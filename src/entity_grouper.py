# src/entity_grouper.py
# Phase 4 Step 2：以 role == "question_stem" 為邊界，將 blocks 聚合為 QuestionEntity list
#
# 設計原則：
#   - 純規則引擎，不需 AI
#   - 以題號 regex 為邊界（可對應 Phase 3 exporter 現有邏輯）
#   - section / decoration block 不歸入任何題目
#   - 跨頁題目自動合併（同一題號在下一頁繼續）
#   - 每個 entity 附帶 has_review 旗標（任一 block needs_review=True 時為 True）

import re
from utils import assign_section_ids

# 題幹邊界正規表達式：( )1. / 1. / （1）. 等台灣考卷常見題號格式
STEM_REGEX = re.compile(r'^[（(）)\s]*\d+[\.\．]')

# 子題邊界正規表達式：(1) / （2） 等非選擇題子題格式
# 與選擇題選項 (A)(B)(C)(D) 不衝突（選項用字母，非數字）
SUBQ_REGEX = re.compile(r'^[（(]\s*\d+\s*[）)]')


class EntityGrouper:
    """
    Step 2：將排序後的 blocks 聚合為 QuestionEntity list。

    輸出 question_entities.json 的每個 entity 結構：
    {
      "question_no":        int | null,   # 從 stem content 解析的題號
      "subquestion_no":     int | null,   # 子題序號（非選擇題 (1)(2)(3)）；null = 一般題目
      "parent_question_no": int | null,   # 父題 question_no；null = 頂層題目
      "is_group_header":    bool,         # True = 非選擇題引導文（含子題的父題）
      "page": int,                        # 題幹所在頁（1-indexed）
      "stem": block_dict,                 # 題幹原始 block（保留 bbox 供溯源）
      "stem_text": str,                   # 合併 continuation 後的完整題幹文字
      "options": [block_dict],            # 選項 blocks（A/B/C/D 或甲乙丙丁）
      "figures": [block_dict],            # 圖片 blocks
      "equations": [block_dict],          # 獨立公式 blocks
      "continuations": [block_dict],      # OCR 碎片化接續 block（已合併至 stem_text）
      "extra": [block_dict],              # role=null 未分類的附屬 block
      "has_review": bool                  # 任一 block 的 needs_review=True
    }
    """

    def group(self, pages: list, section_gate: str | None = None) -> list:
        """
        輸入：extract_raw_data 輸出的 pages（list[{page, blocks}]）。
        輸出：question_entities list。

        section_gate：若不為 None，則僅在 section_label 含此子字串的節中收集題目。
                      用途：CAP 版型過濾作答說明頁（'部分:' 只出現在真正的考題節）。
        """
        # 向後相容舊版 JSON（無 section_id）：補算 section 標記（冪等）
        assign_section_ids(pages)

        entities = []
        current = None
        current_parent_no = None   # 目前非選擇題父題的 question_no（供子題偵測用）

        for page_obj in pages:
            page_no = page_obj["page"]
            for b in page_obj["blocks"]:
                role          = b.get("role")
                section_label = b.get("section_label", "") or ""
                in_open       = "非選擇" in section_label
                content_str   = b.get("content") or ""

                # section / decoration 不屬於任何題目，直接跳過
                if role in ("section", "decoration"):
                    continue

                # continuation：OCR 碎片化的接續文字，合併回前一題 stem_text
                if role == "continuation" and current is not None:
                    if content_str:
                        current["stem_text"] = current["stem_text"] + " " + content_str
                    current["continuations"].append(b)
                    continue

                # ── 子題邊界偵測（僅限非選擇題段落）────────────────────────────
                # 匹配 (1)、（2）等子題格式，且必須已有父題（current_parent_no 有值）
                if in_open and SUBQ_REGEX.match(content_str) and current_parent_no is not None:
                    # 推入前一個 entity（父題或上一個子題）
                    if current is not None:
                        if current.get("subquestion_no") is None:
                            # 推入的是父題 entity → 標記為群組標頭
                            current["is_group_header"] = True
                        entities.append(current)
                    # 建立子題 entity
                    current = {
                        "question_no":        current_parent_no,
                        "subquestion_no":     self._parse_subq_no(content_str),
                        "parent_question_no": current_parent_no,
                        "is_group_header":    False,
                        "section_id":         b.get("section_id", 0),
                        "section_label":      section_label,
                        "page":               page_no,
                        "stem":               b,
                        "stem_text":          content_str,
                        "options":            [],
                        "figures":            [],
                        "equations":          [],
                        "continuations":      [],
                        "extra":              [],
                        "has_review":         b.get("needs_review", False),
                    }
                    continue
                # ── 子題偵測結束 ──────────────────────────────────────────────

                # 判斷是否為新題目邊界
                # 雙重驗證：AI role + STEM_REGEX 同時成立才開新題
                # 若 AI 標為 question_stem 但 regex 不符，強制降級為 continuation
                regex_confirms = bool(STEM_REGEX.match(content_str))
                ai_says_stem   = role == "question_stem"

                if ai_says_stem and not regex_confirms and current is not None:
                    # AI 誤標：沒有題號格式，視為前一題的接續
                    b["role"] = "continuation"
                    if content_str:
                        current["stem_text"] = current["stem_text"] + " " + content_str
                    current["continuations"].append(b)
                    continue

                # STEM_REGEX 為最終裁決：通過即為 stem，不論 AI role 為何
                is_stem = regex_confirms

                # section_gate 過濾：若設定了 gate 字串，只在節標籤含此字串的節中收集題目
                # 用途：CAP 版型的作答說明頁中也有編號文字（1. 試題本...），
                # 但其 section_label 為「注意事項:」等，不含「部分:」，故被過濾掉。
                if is_stem and section_gate and section_gate not in section_label:
                    continue

                if is_stem:
                    if current:
                        entities.append(current)
                    current = {
                        "question_no":        self._parse_no(content_str),
                        "subquestion_no":     None,
                        "parent_question_no": None,
                        "is_group_header":    False,
                        "section_id":         b.get("section_id", 0),
                        "section_label":      section_label,
                        "page":               page_no,
                        "stem":               b,
                        "stem_text":          content_str,
                        "options":            [],
                        "figures":            [],
                        "equations":          [],
                        "continuations":      [],
                        "extra":              [],
                        "has_review":         b.get("needs_review", False),
                    }
                    # 若在非選擇題段落，記錄此父題 question_no 供後續子題使用
                    if in_open:
                        current_parent_no = current["question_no"]

                elif current is not None:
                    # 歸入當前題目
                    if role == "option":
                        current["options"].append(b)
                    elif role == "figure":
                        current["figures"].append(b)
                    elif role == "equation":
                        current["equations"].append(b)
                    else:
                        # role=null 或其他未知 role：歸入 extra 供人工審閱
                        current["extra"].append(b)

                    if b.get("needs_review"):
                        current["has_review"] = True

                # current is None 且不是 stem：忽略（題號前的裝飾 block）

        if current:
            entities.append(current)

        return entities

    @staticmethod
    def _parse_no(content: str) -> int | None:
        """從題幹 content 解析題號數字。"""
        m = re.search(r'\d+', content)
        return int(m.group()) if m else None

    @staticmethod
    def _parse_subq_no(content: str) -> int | None:
        """從 (1) / （2） 格式解析子題序號。"""
        m = re.search(r'\d+', content[:10])
        return int(m.group()) if m else None
