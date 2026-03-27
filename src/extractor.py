# src/extractor.py
import fitz
from .utils import sort_blocks

class ExamExtractor:
    def __init__(self, pdf_path):
        self.pdf_path = pdf_path
        self.doc = fitz.open(pdf_path)

    def extract_raw_data(self):
        structured_data = []
        
        for page_index in range(len(self.doc)):
            page = self.doc[page_index]
            mid_line = page.rect.width / 2
            
            # 獲取原始區塊
            raw_blocks = page.get_text("blocks")
            
            # 使用 utils 的排序邏輯
            sorted_blocks = sort_blocks(raw_blocks, mid_line)
            
            page_content = {
                "page": page_index + 1,
                "blocks": []
            }

            for b in sorted_blocks:
                # 只有 block_type 為 0 (文字) 才加入，並過濾掉空白
                if b[6] == 0 and b[4].strip():
                    page_content["blocks"].append({
                        "text": b[4].strip(),
                        "bbox": b[:4]  # 儲存座標 (x0, y0, x1, y1) 供後續圖片關聯使用
                    })
            
            structured_data.append(page_content)
            
        return structured_data