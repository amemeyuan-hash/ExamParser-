# src/visualizer.py
import fitz
import os
from utils import sort_blocks

def visualize_layout(input_pdf, output_pdf):
    # 1. 打開 PDF
    doc = fitz.open(input_pdf)
    
    for page_index in range(len(doc)):
        page = doc[page_index]
        mid_line = page.rect.width / 2
        
        # 繪製中線 (藍色)
        p1 = fitz.Point(mid_line, 0)
        p2 = fitz.Point(mid_line, page.rect.height)
        page.draw_line(p1, p2, color=(0, 0, 1), width=2)

        # 獲取並排序區塊
        raw_blocks = page.get_text("blocks")
        sorted_blocks = sort_blocks(raw_blocks, mid_line)

        # 2. 遍歷排序後的區塊並繪圖
        for i, b in enumerate(sorted_blocks):
            # 只有文字區塊才標記 (block_type == 0)
            if b[6] == 0:
                rect = fitz.Rect(b[:4]) # 取得座標 (x0, y0, x1, y1)
                
                # 繪製紅框
                page.draw_rect(rect, color=(1, 0, 0), width=1.5)
                
                # 在框框左上角標註序號 (綠色文字)
                # 使用 insert_text 來顯示這是第幾個被抓到的區塊
                page.insert_text(
                    (rect.x0, rect.y0 - 2), 
                    f"#{i+1}", 
                    fontsize=10, 
                    color=(0, 0.6, 0)
                )

    # 3. 儲存結果
    doc.save(output_pdf)
    doc.close()
    print(f"✨ 視覺化完成！請查看: {output_pdf}")

if __name__ == "__main__":
    # 以此檔案位置 (src/) 往上一層推算專案根目錄
    BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    IN_PATH  = os.path.join(BASE_DIR, "data", "input", "sample.pdf")
    OUT_PATH = os.path.join(BASE_DIR, "data", "output", "debug_visualization.pdf")

    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)

    if os.path.exists(IN_PATH):
        visualize_layout(IN_PATH, OUT_PATH)
    else:
        print(f"錯誤：找不到輸入檔案 {IN_PATH}")