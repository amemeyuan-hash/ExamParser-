# src/extractor.py
# 第二階段：以 Marker PdfConverter 取代舊有 PyMuPDF get_text 邏輯
# 環境：venv_marker（Python 3.11.9）
#
# 資料流：
#   PdfConverter(JSONRenderer) → rendered.children（頁）
#       → page.children（blocks）
#       → _flatten_block()（遞迴展開 ListGroup/ListItem）
#       → sort_blocks()（雙欄排序，複用 utils.py）
#       → structured JSON（含 block_type / content / bbox / image_path）

import os
import re
import fitz
from utils import sort_blocks


class ExamExtractor:
    def __init__(self, pdf_path, figure_output_dir=None, image_path_base=None,
                 use_doclayout=False, layout_config=None):
        self.pdf_path = pdf_path
        # Figure 截圖的輸出目錄；None 表示不截圖，只記錄 bbox
        self.figure_output_dir = figure_output_dir
        # JSON 中 image_path 相對於此目錄輸出；None 表示保留絕對路徑
        self.image_path_base = image_path_base
        self._model_dict = None
        # DocLayout-YOLO 補建開關及 lazy-loaded 模型
        self.use_doclayout = use_doclayout
        self._doclayout_model = None
        # 版型配置（LayoutConfig 或 None）
        self.layout_config = layout_config

    def _get_model_dict(self):
        """延遲載入 Marker 模型（避免 import 時就佔用記憶體）。"""
        if self._model_dict is None:
            from marker.models import create_model_dict
            self._model_dict = create_model_dict()
        return self._model_dict

    def extract_raw_data(self):
        from marker.converters.pdf import PdfConverter

        model_dict = self._get_model_dict()
        converter = PdfConverter(
            artifact_dict=model_dict,
            renderer="marker.renderers.json.JSONRenderer"
        )
        rendered = converter(self.pdf_path)

        # 開啟 fitz doc 供 Figure 截圖使用
        doc = fitz.open(self.pdf_path)
        if self.figure_output_dir:
            os.makedirs(self.figure_output_dir, exist_ok=True)

        structured_data = []

        for page_data in rendered.children:
            page_index = len(structured_data)
            page = doc[page_index]
            mid_line = page.rect.width / 2

            # 遞迴展開所有 block，過濾 PageHeader/PageFooter
            flat_blocks = []
            for block in page_data.children:
                flat_blocks.extend(self._flatten_block(block))

            # 補充 Marker 未偵測到的圖形
            flat_blocks.extend(self._supplement_figures(flat_blocks, page))

            # 版型配置：過濾頁首區域
            if self.layout_config:
                flat_blocks = self.layout_config.filter_ignored(flat_blocks)

            # 轉為 sort_blocks() 相容的 tuple，排序後取出 block dict
            sort_input = [
                (b["bbox"][0], b["bbox"][1], b["bbox"][2], b["bbox"][3], b, i, b["block_type"])
                for i, b in enumerate(flat_blocks)
            ]
            dividers = self.layout_config.section_dividers if self.layout_config else None
            sorted_blocks = [t[4] for t in sort_blocks(sort_input, mid_line, section_dividers=dividers)]

            # 版型配置：設定 block 的 role 欄位
            if self.layout_config:
                self.layout_config.apply_roles(sorted_blocks)

            # 截取 Figure 圖片（需在排序後執行，使 fig counter 符合閱讀順序）
            if self.figure_output_dir:
                self._extract_figures(sorted_blocks, page, page_index)

            # 建立圖片與題目的關聯
            self._associate_figures(sorted_blocks)

            structured_data.append({
                "page": page_index + 1,
                "blocks": sorted_blocks
            })

        doc.close()

        # 為每個 block 標記所屬 section_id / section_label
        from utils import assign_section_ids
        assign_section_ids(structured_data)

        return structured_data

    # ------------------------------------------------------------------ #
    #  Block 解析                                                          #
    # ------------------------------------------------------------------ #

    def _flatten_block(self, block):
        """
        遞迴解析 Marker block，展開巢狀結構，回傳 block dict 的 list。

        策略：
        - ListGroup → 遞迴展開 children（每個 child 是 ListItem）
        - ListItem  → 直接提取（html 已包含巢狀答案選項）
        - Equation  → 提取 <math> 內的 LaTeX
        - Figure    → 記錄 bbox，image_path 待截圖填入
        - PageHeader / PageFooter → 略過
        - 其他（Text, SectionHeader, Table, Form）→ 提取純文字
        """
        block_type = block.block_type
        bbox = list(block.bbox)
        html = block.html or ""

        if block_type in ("PageHeader", "PageFooter"):
            return []

        if block_type == "ListGroup":
            result = []
            if block.children:
                for child in block.children:
                    result.extend(self._flatten_block(child))
            return result

        if block_type == "Figure":
            return [{
                "block_type": "Figure",
                "bbox": bbox,
                "content": None,
                "image_path": None,
                "role": None,
            }]

        if block_type == "Equation":
            latex = self._extract_latex(html)
            return [{
                "block_type": "Equation",
                "bbox": bbox,
                "content": latex,
                "image_path": None,
                "role": None,
            }]

        # ListItem, Text, SectionHeader, Table, Form …
        text = self._html_to_text(html)
        if not text.strip():
            return []
        return [{
            "block_type": block_type,
            "bbox": bbox,
            "content": text.strip(),
            "image_path": None,
            "role": None,
        }]

    # ------------------------------------------------------------------ #
    #  HTML / LaTeX 工具                                                   #
    # ------------------------------------------------------------------ #

    def _extract_latex(self, html):
        """從 Equation block 的 html 取出 <math> 內容。"""
        match = re.search(r'<math[^>]*>(.*?)</math>', html, re.DOTALL)
        if match:
            return match.group(1).strip()
        return html.strip()

    def _html_to_text(self, html):
        """
        將含有 inline LaTeX 的 HTML 轉為可讀純文字：
        - <math display="inline">...</math> → $...$
        - <math ...>...</math>              → $$...$$
        - 表格儲存格（</td>/</th>）加 ' | ' 分隔，避免數字黏連
        - 表格列（</tr>）加換行
        - 其他 HTML 標籤移除
        - HTML 實體反轉義
        """
        text = re.sub(
            r'<math display="inline">(.*?)</math>',
            lambda m: f'${m.group(1).strip()}$',
            html, flags=re.DOTALL
        )
        text = re.sub(
            r'<math[^>]*>(.*?)</math>',
            lambda m: f'$${m.group(1).strip()}$$',
            text, flags=re.DOTALL
        )
        text = re.sub(r'</(td|th)>', ' | ', text)
        text = re.sub(r'</tr>', '\n', text)
        text = re.sub(r'<[^>]+>', '', text)
        text = (text
                .replace('&lt;', '<')
                .replace('&gt;', '>')
                .replace('&amp;', '&')
                .replace('&nbsp;', ' '))
        return text

    # ------------------------------------------------------------------ #
    #  Figure 截圖                                                         #
    # ------------------------------------------------------------------ #

    def _associate_figures(self, blocks):
        """
        在排序後的 block list 中，為每個 Figure 找到最近的題目 block。

        策略：
        - 取排序後緊鄰的「前一個」非 Figure block
        - 若該 block 是結構性 block（SectionHeader / Table / Form），
          改取「後一個」非 Figure block
        - 結果寫入 Figure block 的 related_block_index / related_content
        """
        STRUCTURAL = {"SectionHeader", "Table", "Form"}

        for i, block in enumerate(blocks):
            if block["block_type"] != "Figure":
                continue

            # 往前找
            prev_idx, prev_block = None, None
            for j in range(i - 1, -1, -1):
                if blocks[j]["block_type"] != "Figure":
                    prev_idx, prev_block = j, blocks[j]
                    break

            # 往後找
            next_idx, next_block = None, None
            for j in range(i + 1, len(blocks)):
                if blocks[j]["block_type"] != "Figure":
                    next_idx, next_block = j, blocks[j]
                    break

            # 選擇：前一個是結構性 block 則優先取後一個
            if prev_block and prev_block["block_type"] not in STRUCTURAL:
                chosen_idx, chosen = prev_idx, prev_block
            elif next_block:
                chosen_idx, chosen = next_idx, next_block
            elif prev_block:
                chosen_idx, chosen = prev_idx, prev_block
            else:
                continue

            block["related_block_index"] = chosen_idx
            block["related_content"] = (chosen.get("content") or "")[:60]

    def _supplement_figures(self, flat_blocks, page):
        """
        補充 Marker 未偵測到的圖形區域，分兩個來源：

        [pymupdf_img] page.get_images()
          - 取頁面所有嵌入點陣圖的 bbox
          - 對數位原生 PDF 有效；掃描 PDF 整頁是底圖，會被 MAX_PAGE_RATIO 過濾
          - 過濾：寬高 >= MIN_SIZE，面積 < 頁面 80%，未被現有 Figure 覆蓋

        [pymupdf_draw] page.get_drawings()
          - 取頁面所有向量繪圖路徑，計算每個 path 的外接矩形
          - 針對「有外框線的圖形區域」（如促銷海報外框、幾何圖形）
          - 過濾：寬高 >= MIN_DRAW_SIZE，面積 < 頁面 80%，rect 色彩為無填色或淺色，未被現有 Figure 覆蓋
        """
        MIN_SIZE      = 30    # pt，get_images 寬高最小值
        MIN_DRAW_SIZE = 40    # pt，get_drawings 寬高最小值（排除短線、底線等裝飾線）
        MAX_PAGE_RATIO = 0.8  # 超過頁面面積 80% 視為全頁底圖，略過

        page_area = page.rect.get_area()
        existing_rects = [
            fitz.Rect(b["bbox"]) for b in flat_blocks if b["block_type"] == "Figure"
        ]
        new_figures = []

        # ── 來源一：嵌入點陣圖 ──────────────────────────────────────────
        seen_xrefs = set()
        for img_info in page.get_images(full=True):
            xref = img_info[0]
            if xref in seen_xrefs:
                continue
            seen_xrefs.add(xref)
            for rect in page.get_image_rects(xref):
                if rect.is_empty:
                    continue
                if rect.width < MIN_SIZE or rect.height < MIN_SIZE:
                    continue
                if rect.get_area() / page_area >= MAX_PAGE_RATIO:
                    continue
                if self._is_covered_by(rect, existing_rects):
                    continue
                new_figures.append({
                    "block_type": "Figure",
                    "bbox": [rect.x0, rect.y0, rect.x1, rect.y1],
                    "content": None,
                    "image_path": None,
                    "source": "pymupdf_img",
                    "role": None,
                })
                existing_rects.append(rect)

        # ── 來源二：向量繪圖外框 ─────────────────────────────────────────
        for path in page.get_drawings():
            rect = path.get("rect")
            if rect is None or rect.is_empty:
                continue
            if rect.width < MIN_DRAW_SIZE or rect.height < MIN_DRAW_SIZE:
                continue
            if rect.get_area() / page_area >= MAX_PAGE_RATIO:
                continue
            # 只保留「閉合路徑」（closed=True）且有實際框線的 path
            if not path.get("closePath", False) and not path.get("fill"):
                continue
            # 排除純黑色填色大區塊（文字底色、分隔線填色等）
            fill = path.get("fill")
            if fill and fill != (1, 1, 1) and sum(fill) < 1.5:
                continue
            if self._is_covered_by(rect, existing_rects):
                continue
            new_figures.append({
                "block_type": "Figure",
                "bbox": [rect.x0, rect.y0, rect.x1, rect.y1],
                "content": None,
                "image_path": None,
                "source": "pymupdf_draw",
                "role": None,
            })
            existing_rects.append(rect)

        # ── 來源三：DocLayout-YOLO ML 偵測 ──────────────────────────────────
        if self.use_doclayout:
            new_figures.extend(
                self._supplement_figures_doclayout(page, page_area, existing_rects)
            )

        return new_figures

    def _supplement_figures_doclayout(self, page, page_area, existing_rects):
        """
        以 DocLayout-YOLO 偵測頁面中 Marker 未偵測到的圖形區域。

        流程：
          1. 以 fitz 1x 渲染頁面為 PIL Image
          2. DocLayout-YOLO 推理，取 "Figure" / "Picture" 標籤的 bbox
          3. 像素座標 → PDF 座標
          4. 過濾：寬高不足、面積過大、已被現有 Figure 覆蓋
        """
        from doclayout_yolo import YOLOv10
        from PIL import Image as PILImage

        MIN_SIZE      = 30    # pt，與 get_images 一致
        MAX_PAGE_RATIO = 0.8
        CONF_THRESHOLD = 0.3
        FIGURE_LABELS  = {"figure", "picture"}  # 大小寫無關，見下方 lower()

        # 延遲載入模型（只在第一次呼叫時初始化）
        if self._doclayout_model is None:
            from huggingface_hub import hf_hub_download
            pt_path = hf_hub_download(
                repo_id="juliozhao/DocLayout-YOLO-DocStructBench",
                filename="doclayout_yolo_docstructbench_imgsz1024.pt",
            )
            self._doclayout_model = YOLOv10(pt_path)

        # 渲染頁面為 PIL Image（1x 解析度，與 Marker layout 偵測一致）
        pix = page.get_pixmap(matrix=fitz.Matrix(1, 1))
        img = PILImage.frombytes("RGB", [pix.width, pix.height], pix.samples)

        # 像素座標 → PDF 座標的縮放比例
        scale_x = page.rect.width  / pix.width
        scale_y = page.rect.height / pix.height

        # DocLayout-YOLO 推理
        det_res = self._doclayout_model.predict(
            img,
            imgsz=1024,
            conf=CONF_THRESHOLD,
            verbose=False,
        )

        new_figures = []
        for result in det_res:
            if result.boxes is None:
                continue
            for box in result.boxes:
                label = result.names[int(box.cls[0])].lower()
                if label not in FIGURE_LABELS:
                    continue

                # 像素 bbox → PDF bbox
                x0p, y0p, x1p, y1p = box.xyxy[0].tolist()
                x0 = x0p * scale_x
                y0 = y0p * scale_y
                x1 = x1p * scale_x
                y1 = y1p * scale_y
                rect = fitz.Rect(x0, y0, x1, y1)

                if rect.width < MIN_SIZE or rect.height < MIN_SIZE:
                    continue
                if rect.get_area() / page_area >= MAX_PAGE_RATIO:
                    continue
                if self._is_covered_by(rect, existing_rects):
                    continue

                new_figures.append({
                    "block_type": "Figure",
                    "bbox": [x0, y0, x1, y1],
                    "content": None,
                    "image_path": None,
                    "source": "doclayout",
                    "role": None,
                })
                existing_rects.append(rect)

        return new_figures

    def _is_covered_by(self, rect, existing_rects, threshold=0.5):
        """
        判斷 rect 是否已被 existing_rects 中某個矩形充分覆蓋。
        覆蓋率 = 交集面積 / rect 面積 >= threshold。
        """
        rect_area = rect.get_area()
        if rect_area == 0:
            return True
        for er in existing_rects:
            intersection = rect & er
            if not intersection.is_empty:
                if intersection.get_area() / rect_area >= threshold:
                    return True
        return False

    def _extract_figures(self, flat_blocks, page, page_index):
        """
        對頁面內所有 Figure block 截取高解析度 PNG。
        截圖路徑寫回 block['image_path']。

        padding：向外擴展 FIGURE_PADDING pt，clamp 至頁面邊界，
        確保圖文之間有適當留白，不因 bbox 貼邊而顯得過緊。
        """
        FIGURE_PADDING = 8   # pt，視覺留白（1pt ≈ 0.35mm）
        fig_counter = 0
        mat = fitz.Matrix(3, 3)  # 3x 倍率，確保清晰度

        for block in flat_blocks:
            if block["block_type"] != "Figure":
                continue
            x0, y0, x1, y1 = block["bbox"]
            # 加 padding 並 clamp 至頁面邊界
            px0 = max(x0 - FIGURE_PADDING, page.rect.x0)
            py0 = max(y0 - FIGURE_PADDING, page.rect.y0)
            px1 = min(x1 + FIGURE_PADDING, page.rect.x1)
            py1 = min(y1 + FIGURE_PADDING, page.rect.y1)
            clip = fitz.Rect(px0, py0, px1, py1)
            pix = page.get_pixmap(matrix=mat, clip=clip)
            filename = f"figure_p{page_index + 1}_{fig_counter}.png"
            out_path = os.path.join(self.figure_output_dir, filename)
            pix.save(out_path)
            if self.image_path_base:
                block["image_path"] = os.path.relpath(out_path, self.image_path_base)
            else:
                block["image_path"] = out_path
            fig_counter += 1
