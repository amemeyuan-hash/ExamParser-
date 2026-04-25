# src/utils.py
import re

# 答題空白標記（如「【解】」「【答】」），不作為 section 邊界
_ANSWER_SPACE_PATTERN = re.compile(r'^【.*】$')


def sort_blocks(blocks, mid_line, section_dividers=None):
    """
    依照台灣考卷閱讀順序排序：
    以 full_width 區塊（跨欄標題）作為分節點，將頁面切成多個區段。
    每個區段內的順序為：左欄（按 Y 軸）→ 右欄（按 Y 軸）。

    section_dividers：
      None  → 所有 SectionHeader 都作為 full_width 分節點（向後相容的原始行為）
      set() → 只有 content 完全匹配集合內字串的 SectionHeader 才升為 full_width；
              空集合表示此版型無跨欄 SectionHeader 需要作為分節點
    """
    full_width = []
    left_col = []
    right_col = []

    for b in blocks:
        x0, y0, x1, y1, content, block_no, block_type = b
        is_span = (x0 < mid_line - 10 and x1 > mid_line + 10)

        if not is_span and block_type == "SectionHeader":
            if section_dividers is None:
                is_span = True                  # 舊行為：全部 SectionHeader 升為 full_width
            elif (content.get("content") if isinstance(content, dict) else content) in section_dividers:
                is_span = True                  # 僅宣告的字串才升為 full_width

        if is_span:
            full_width.append(b)
        elif x1 <= mid_line + 10:
            left_col.append(b)
        else:
            right_col.append(b)

    full_width.sort(key=lambda x: x[1])
    left_col.sort(key=lambda x: x[1])
    right_col.sort(key=lambda x: x[1])

    # 若無跨欄區塊，直接回傳左欄 + 右欄
    if not full_width:
        return left_col + right_col

    # 以每個 full_width 區塊的 Y 座標作為分節邊界
    # section_starts[i] ~ section_ends[i] 定義第 i 個區段的 Y 範圍
    section_starts = [-float('inf')] + [b[1] for b in full_width]
    section_ends   = [b[1] for b in full_width] + [float('inf')]

    result = []
    for i, fw_block in enumerate([None] + full_width):
        start_y = section_starts[i]
        end_y   = section_ends[i]

        # 插入當前的跨欄標題（第一輪為 None，代表標題前的內容）
        if fw_block is not None:
            result.append(fw_block)

        # 取出落在此區段 Y 範圍內的左欄與右欄區塊
        section_left  = [b for b in left_col  if start_y <= b[1] < end_y]
        section_right = [b for b in right_col if start_y <= b[1] < end_y]
        result.extend(section_left)
        result.extend(section_right)

    return result


def assign_section_ids(pages: list) -> None:
    """
    為每個 block 就地加入 section_id（int）和 section_label（str）欄位。
    以 role=='section' 或 block_type=='SectionHeader' 的 block 作為 section 邊界。
    冪等操作：多次呼叫結果一致。
    """
    section_id = 0
    section_label = ""
    for page_obj in pages:
        for b in page_obj["blocks"]:
            role = b.get("role")
            content_str = (b.get("content") or "").strip()
            # 排除純答題空白標記（如「【解】」「【答】」），不論 role 為何
            is_answer_space = bool(_ANSWER_SPACE_PATTERN.match(content_str))
            # role=="section" 明確標記，或 SectionHeader 但排除 continuation / decoration 和答題空白標記
            # decoration SectionHeader（如會考說明頁「注意事項:」「請閱讀下列敘述後」）不作節邊界
            is_section = (not is_answer_space) and (
                role == "section" or
                (b.get("block_type") == "SectionHeader" and role not in ("continuation", "decoration"))
            )
            if is_section:
                section_id += 1
                section_label = (b.get("content") or "").strip()
            b["section_id"] = section_id
            b["section_label"] = section_label