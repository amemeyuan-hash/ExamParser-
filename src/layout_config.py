# src/layout_config.py
# 版型配置檔解析器
#
# 功能：
#   - 解析 layout_configs/*.yaml，提供結構化存取
#   - filter_ignored()  ：移除頁首等忽略區域的 block
#   - section_dividers  ：作為 sort_blocks full_width 分節點的確切字串集合
#   - apply_roles()     ：為 block dict 設定 role 欄位（section / decoration）
#
# 依賴：pyyaml（pip install pyyaml）
#
# 使用方式：
#   from layout_config import LayoutConfig
#   cfg = LayoutConfig("layout_configs/NA114.yaml")
#   flat_blocks = cfg.filter_ignored(flat_blocks)
#   sorted_result = sort_blocks(sort_input, mid_line, section_dividers=cfg.section_dividers)
#   cfg.apply_roles(output_blocks)

import re


class LayoutConfig:
    def __init__(self, config_path):
        import yaml
        with open(config_path, encoding="utf-8") as f:
            self._cfg = yaml.safe_load(f) or {}

    # ── 公開屬性 ──────────────────────────────────────────────────────────────

    @property
    def section_dividers(self) -> set:
        """
        content 字串完全匹配這些值的 SectionHeader 才作為 sort_blocks 的
        full_width 分節點。空集合表示此版型無跨欄分節標題。
        """
        return set(self._cfg.get("section_dividers") or [])

    @property
    def section_gate(self) -> str | None:
        """
        只在 section_label 含此子字串的節中收集 entity。
        None 表示不限制（NA114 等不需要此過濾的版型）。
        """
        return self._cfg.get("section_gate") or None

    @property
    def rule_fallback(self) -> bool:
        """
        啟用規則備援分類（無 AI role 時的啟發式處理）。
        適用於 CAP 版型：無 AI 分類時自動偵測選項格式 + 合入接續文字。
        """
        return bool(self._cfg.get("rule_fallback", False))

    @property
    def ignore_y_max(self):
        """頁首忽略區域的 Y 上限（pt）；None 表示不過濾。"""
        for region in self._cfg.get("ignore_regions") or []:
            if region.get("name") == "page_header":
                return float(region["y_max"])
        return None

    # ── 公開方法 ──────────────────────────────────────────────────────────────

    def filter_ignored(self, flat_blocks: list) -> list:
        """
        移除落在忽略區域的 block（如頁首）。
        判斷條件：block 的 bbox 頂部（y0）落在頁首 y_max 之內。

        flat_blocks：_flatten_block 後的 list[dict]（每個 dict 含 'bbox' 鍵）。
        """
        y_max = self.ignore_y_max
        if y_max is None:
            return flat_blocks
        return [b for b in flat_blocks if b["bbox"][1] >= y_max]

    def apply_roles(self, blocks: list) -> list:
        """
        根據配置規則，為 blocks 中 role 仍為 None 的 block 設定 role 值。
        不改變 block 順序；已有 role 值的 block 不覆蓋。

        可設定的 role：
          "section"     — SectionHeader 或子標題
          "decoration"  — 裝飾文字（班號姓名、評分說明等）
        """
        decoration_pats = self._cfg.get("decoration_patterns") or []
        subsection_pat  = self._cfg.get("subsection_pattern")
        dividers        = self.section_dividers

        for b in blocks:
            content = b.get("content") or ""
            btype   = b.get("block_type", "")

            if btype == "SectionHeader":
                # SectionHeader 的 decoration 判斷永遠優先，即使已有 role（如重跑 --json 時
                # 版型 YAML 更新，可將先前誤標為 "section" 的引言 block 修正為 "decoration"）
                if any(pat in content for pat in decoration_pats):
                    b["role"] = "decoration"
                elif b.get("role") is None:
                    b["role"] = "section"

            elif btype in ("Text", "ListItem"):
                if b.get("role") is not None:
                    continue
                # 子標題 pattern（如 "1-1 二元一次方程式"）
                if subsection_pat and re.search(subsection_pat, content):
                    b["role"] = "section"
                # 裝飾文字（班號姓名等）
                elif any(pat in content for pat in decoration_pats):
                    b["role"] = "decoration"

            elif btype == "Form":
                if b.get("role") is not None:
                    continue
                if any(pat in content for pat in decoration_pats):
                    b["role"] = "decoration"

        return blocks
