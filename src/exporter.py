# src/exporter.py
# Phase 3：將 extracted_data.json 轉為 Word (.docx) 文件
#
# 功能：
#   - 單欄輸出（reading order 已由 sort_blocks 正確排序）
#   - LaTeX ($...$  /  $$...$$) → OMML（Word 原生公式）
#   - 題目單元分組（keep_with_next 防止整題跨頁分離）
#   - Figure 依 bbox 比例縮放
#   - Form 塌縮頁面輸出警告段落
#   - HTML 殘留標籤清理（<u> 等）
#
# 使用方式（CLI 入口在 main.py）：
#   from exporter import ExamExporter
#   ExamExporter("path/to/extracted_data.json", "output.docx").export()

import json
import os
import re
import html as html_module
from copy import deepcopy

from docx import Document
from docx.shared import Inches, Pt, Cm
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.oxml import OxmlElement
import lxml.etree as etree

# ── 常數 ──────────────────────────────────────────────────────────────────────

# MML2OMML.XSL 路徑（相對此檔案的位置）
_ASSETS_DIR  = os.path.join(os.path.dirname(__file__), "..", "assets")
_MML2OMML    = os.path.join(_ASSETS_DIR, "MML2OMML.XSL")

# 圖片寬度上限（PDF pt 單位，超過此值壓縮；1 pt = 1/72 inch）
MAX_IMG_WIDTH_PT  = 240   # ≈ 8.5 cm
MAX_IMG_HEIGHT_PT = 280   # ≈ 9.9 cm，避免圖片超出半頁

# Form 塌縮偵測：面積比 ≥ 此值視為塌縮（與 analyze_run.py 一致）
FORM_AREA_WARN_RATIO = 0.25

# 題幹偵測 regex：( )1.  ()2.  1.  （1）  等格式
QUESTION_START_RE = re.compile(r'^[（(）)\s]*\d+[\.\．]')

# LaTeX 分段解析（先匹配 $$ 再匹配 $，避免 $$ 被拆為兩個 $）
MATH_SPLIT_RE = re.compile(r'(\$\$[\s\S]+?\$\$|\$[^$\n]+?\$)')


# ── 主類別 ────────────────────────────────────────────────────────────────────

class ExamExporter:
    def __init__(self, json_path, output_path, image_base_dir=None):
        """
        json_path       : extracted_data.json 路徑
        output_path     : 輸出 .docx 路徑
        image_base_dir  : 解析 image_path 相對路徑的基底目錄（預設與 json_path 同層）
        """
        self.json_path      = json_path
        self.output_path    = output_path
        self.image_base_dir = image_base_dir or os.path.dirname(json_path)
        self._xslt          = None  # lazy-loaded XSLT transform

    # ── 公開介面 ─────────────────────────────────────────────────────────────

    def export(self):
        data = self._load_json()
        doc  = self._setup_document()

        for page_entry in data:
            blocks = page_entry["blocks"]
            units  = self._group_into_question_units(blocks)
            for unit in units:
                self._render_unit(doc, unit)

        doc.save(self.output_path)
        print(f"[exporter] 已輸出：{self.output_path}")

    # ── 文件初始化 ────────────────────────────────────────────────────────────

    def _setup_document(self):
        doc = Document()

        # A4，上下左右各 2.5 cm
        section = doc.sections[0]
        section.page_height = Cm(29.7)
        section.page_width  = Cm(21.0)
        for attr in ("top_margin", "bottom_margin", "left_margin", "right_margin"):
            setattr(section, attr, Cm(2.5))

        # 預設字型大小 12pt（不指定字體名稱，使用系統預設）
        style = doc.styles["Normal"]
        style.font.size = Pt(12)

        return doc

    # ── 題目單元分組 ──────────────────────────────────────────────────────────

    def _group_into_question_units(self, blocks):
        """
        將 blocks 分組為「題目單元」，使 keep_with_next 能保持整題在同一頁。

        規則：
        - SectionHeader         → 單獨成一組
        - Text/ListItem 符合題幹 regex → 開啟新組
        - 其他 block（選項、Figure、Equation）附屬至當前組
        - 開頭若無群組（第一個 block 不是題幹），自動建立初始組
        """
        units       = []
        current     = []

        for block in blocks:
            bt = block["block_type"]

            if bt == "SectionHeader":
                if current:
                    units.append(current)
                units.append([block])
                current = []
                continue

            is_question_start = (
                bt in ("Text", "ListItem")
                and bool(QUESTION_START_RE.match(block.get("content") or ""))
            )

            if is_question_start:
                if current:
                    units.append(current)
                current = [block]
            else:
                current.append(block)

        if current:
            units.append(current)

        return units

    # ── 單元渲染 ──────────────────────────────────────────────────────────────

    def _render_unit(self, doc, unit):
        """渲染一個題目單元。除最後一個 block 外均設 keep_with_next。"""
        for i, block in enumerate(unit):
            is_last = (i == len(unit) - 1)
            self._render_block(doc, block, keep_next=not is_last)

    def _render_block(self, doc, block, keep_next=False):
        bt = block["block_type"]

        if bt == "SectionHeader":
            self._add_section_header(doc, block["content"])

        elif bt in ("Text", "ListItem"):
            self._add_text_paragraph(doc, block["content"], keep_next=keep_next)

        elif bt == "Equation":
            self._add_block_equation(doc, block["content"], keep_next=keep_next)

        elif bt == "Figure":
            self._add_figure(doc, block, keep_next=keep_next)

        elif bt == "Table":
            self._add_table_text(doc, block["content"], keep_next=keep_next)

        elif bt == "Form":
            self._add_form(doc, block, keep_next=keep_next)

    # ── Block 渲染：各類型 ────────────────────────────────────────────────────

    def _add_section_header(self, doc, content):
        text = self._clean_html(content)
        p = doc.add_heading(text, level=2)
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        p.paragraph_format.space_before = Pt(12)

    def _add_text_paragraph(self, doc, content, keep_next=False):
        """解析 content 中的 $...$ / $$...$$ 並插入行內公式或文字 run。"""
        p = doc.add_paragraph()
        if keep_next:
            _set_keep_with_next(p)
        self._fill_paragraph_with_math(p, content)

    def _add_block_equation(self, doc, latex, keep_next=False):
        """獨立一行的公式（Equation block）。"""
        p = doc.add_paragraph()
        if keep_next:
            _set_keep_with_next(p)
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        omml = self._latex_to_omml(latex)
        if omml is not None:
            p._p.append(omml)
        else:
            p.add_run(f"$$[公式] {latex}$$")

    def _add_figure(self, doc, block, keep_next=False):
        """插入圖片；若 image_path 無效則輸出佔位符。"""
        image_path = block.get("image_path")
        bbox       = block.get("bbox", [0, 0, 100, 100])

        p = doc.add_paragraph()
        if keep_next:
            _set_keep_with_next(p)
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT

        if image_path:
            abs_path = os.path.join(self.image_base_dir, image_path) \
                       if not os.path.isabs(image_path) else image_path
            abs_path = os.path.normpath(abs_path)
            if os.path.exists(abs_path):
                width_in = self._bbox_to_inches(bbox)
                try:
                    p.add_run().add_picture(abs_path, width=Inches(width_in))
                    return
                except Exception:
                    pass

        # fallback：圖片不存在或插入失敗
        run = p.add_run("[圖片]")
        run.italic = True

    def _add_table_text(self, doc, content, keep_next=False):
        """Table block：以帶格線的段落輸出（content 已含 ' | ' 分隔）。"""
        p = doc.add_paragraph()
        if keep_next:
            _set_keep_with_next(p)
        self._fill_paragraph_with_math(p, content)

    def _add_form(self, doc, block, keep_next=False):
        """
        Form block 處理：
        - 面積比 ≥ FORM_AREA_WARN_RATIO → 視為塌縮，輸出警告 + 原始內容
        - 其他 → 正常文字輸出
        """
        bbox    = block.get("bbox", [0, 0, 0, 0])
        content = block.get("content") or ""

        # 嘗試計算面積比（不一定有頁面尺寸資訊，用 bbox 保守估算）
        x0, y0, x1, y1 = bbox
        form_area = (x1 - x0) * (y1 - y0)
        # 用 A4 PDF 典型頁面大小估算（595 × 842 pt）
        page_area = 595 * 842
        ratio = form_area / page_area if page_area > 0 else 0

        if ratio >= FORM_AREA_WARN_RATIO:
            warn = doc.add_paragraph()
            if keep_next:
                _set_keep_with_next(warn)
            warn_run = warn.add_run("⚠ [Form 塌縮] 此區域無法逐題提取，原始內容如下：")
            warn_run.bold = True
            if content.strip():
                body = doc.add_paragraph()
                body.add_run(self._clean_html(content))
        else:
            self._add_text_paragraph(doc, content, keep_next=keep_next)

    # ── 數學公式工具 ──────────────────────────────────────────────────────────

    def _fill_paragraph_with_math(self, paragraph, text):
        """
        解析 text 中的 $...$ / $$...$$ 片段，交替插入文字 run 與 OMML 公式。
        HTML 殘留標籤在文字片段中清理。
        """
        parts = MATH_SPLIT_RE.split(text)
        for part in parts:
            if not part:
                continue
            if part.startswith("$$") and part.endswith("$$"):
                latex = part[2:-2].strip()
                omml  = self._latex_to_omml(latex)
                if omml is not None:
                    paragraph._p.append(omml)
                else:
                    paragraph.add_run(f"$$[公式] {latex}$$")
            elif part.startswith("$") and part.endswith("$"):
                latex = part[1:-1].strip()
                omml  = self._latex_to_omml(latex)
                if omml is not None:
                    paragraph._p.append(omml)
                else:
                    paragraph.add_run(f"$[公式] {latex}$")
            else:
                cleaned = self._clean_html(part)
                if cleaned:
                    paragraph.add_run(cleaned)

    def _get_xslt(self):
        """Lazy-load MML2OMML XSLT transform。"""
        if self._xslt is None:
            xsl_path = os.path.normpath(_MML2OMML)
            if not os.path.exists(xsl_path):
                raise FileNotFoundError(
                    f"找不到 MML2OMML.XSL：{xsl_path}\n"
                    "請確認 assets/MML2OMML.XSL 存在（從 Office 安裝目錄複製）"
                )
            xsl_doc    = etree.parse(xsl_path)
            self._xslt = etree.XSLT(xsl_doc)
        return self._xslt

    def _latex_to_omml(self, latex):
        """
        LaTeX → MathML → OMML (Office Math Markup Language)。
        失敗時回傳 None（呼叫端 fallback 為純文字）。
        """
        try:
            import latex2mathml.converter
            mathml_str = latex2mathml.converter.convert(latex)
            # MML2OMML 需要 MathML 命名空間前綴
            mathml_xml = etree.fromstring(mathml_str.encode("utf-8"))
            xslt       = self._get_xslt()
            omml_tree  = xslt(mathml_xml)
            return omml_tree.getroot()
        except Exception:
            return None

    # ── 圖片尺寸 ──────────────────────────────────────────────────────────────

    def _bbox_to_inches(self, bbox):
        """
        PDF bbox (pt) → Word 圖片寬度 (inches)。
        上限 MAX_IMG_WIDTH_PT，確保圖片不超出可用版寬。
        """
        x0, y0, x1, y1 = bbox
        width_pt = x1 - x0
        width_pt = min(width_pt, MAX_IMG_WIDTH_PT)
        return width_pt / 72.0  # 1 pt = 1/72 inch

    # ── 工具方法 ──────────────────────────────────────────────────────────────

    @staticmethod
    def _clean_html(text):
        """移除 HTML 標籤並反轉義實體（處理 content 中殘留的 <u> 等）。"""
        text = re.sub(r'<[^>]+>', '', text or '')
        text = html_module.unescape(text)
        return text

    def _load_json(self):
        with open(self.json_path, encoding="utf-8") as f:
            return json.load(f)


# ── 段落工具 ──────────────────────────────────────────────────────────────────

def _set_keep_with_next(paragraph):
    """設定段落 keepNext 屬性，使此段落與下一段保持在同一頁。"""
    pPr = paragraph._p.get_or_add_pPr()
    keepNext = OxmlElement("w:keepNext")
    pPr.append(keepNext)
