# src/utils.py

def is_left_column(x1, mid_line, tolerance=10):
    """判斷區塊是否屬於左欄"""
    return x1 <= mid_line + tolerance

def sort_blocks(blocks, mid_line):
    """
    依照台灣考卷閱讀順序排序：
    1. 跨欄位區塊 (如大標題) 優先，按 Y 軸排序。
    2. 左欄區塊，按 Y 軸排序。
    3. 右欄區塊，按 Y 軸排序。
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

    # 分別按 Y 座標 (index 1) 排序
    full_width.sort(key=lambda x: x[1])
    left_col.sort(key=lambda x: x[1])
    right_col.sort(key=lambda x: x[1])

    return full_width + left_col + right_col