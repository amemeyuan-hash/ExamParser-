# src/utils.py
def sort_blocks(blocks, mid_line):
    """
    依照台灣考卷閱讀順序排序：
    以 full_width 區塊（跨欄標題）作為分節點，將頁面切成多個區段。
    每個區段內的順序為：左欄（按 Y 軸）→ 右欄（按 Y 軸）。
    """
    full_width = []
    left_col = []
    right_col = []

    for b in blocks:
        x0, y0, x1, y1, content, block_no, block_type = b
        if x0 < mid_line - 10 and x1 > mid_line + 10:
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