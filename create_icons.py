#!/usr/bin/env python
# create_icons.py
# 生成三套 GUI 的 .ico 應用程式圖標
# 執行：.\venv_marker\Scripts\python.exe create_icons.py

from __future__ import annotations
import os
from PIL import Image, ImageDraw, ImageFont

_ROOT     = os.path.dirname(os.path.abspath(__file__))
ICONS_DIR = os.path.join(_ROOT, "assets", "icons")
os.makedirs(ICONS_DIR, exist_ok=True)

# ── 圖標設定 ────────────────────────────────���─────────────────────────────────
ICONS = [
    {
        "name":   "importer",
        "label":  "入庫",
        "sub":    "OCR",
        "bg":     "#2E6FD9",   # 藍
        "accent": "#EAF0FB",
        "out":    os.path.join(ICONS_DIR, "importer.ico"),
    },
    {
        "name":   "review",
        "label":  "審核",
        "sub":    "HITL",
        "bg":     "#D97C2E",   # 橘
        "accent": "#FBF0EA",
        "out":    os.path.join(ICONS_DIR, "review.ico"),
    },
    {
        "name":   "exporter",
        "label":  "出庫",
        "sub":    "Word",
        "bg":     "#27A85B",   # 綠
        "accent": "#EAF7EF",
        "out":    os.path.join(ICONS_DIR, "exporter.ico"),
    },
    {
        "name":   "manager",
        "label":  "管理",
        "sub":    "DB",
        "bg":     "#7B4FA6",   # 紫
        "accent": "#F5EEFB",
        "out":    os.path.join(ICONS_DIR, "manager.ico"),
    },
]

# ico 需包含多個尺寸以在各情境正確顯示
ICO_SIZES = [16, 32, 48, 64, 128, 256]


def _hex_to_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return tuple(int(h[i:i+2], 16) for i in (0, 2, 4))   # type: ignore[return-value]


# 嘗試載入系統中文字型，失敗就用 default
_FONT_PATHS = [
    r"C:\Windows\Fonts\msjh.ttc",    # 微軟正黑體
    r"C:\Windows\Fonts\msyh.ttc",    # 微軟雅黑
    r"C:\Windows\Fonts\mingliu.ttc", # 細明體
]

def _font(size_pt: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for fp in _FONT_PATHS:
        if os.path.exists(fp):
            try:
                return ImageFont.truetype(fp, size_pt)
            except Exception:
                pass
    return ImageFont.load_default()


def _draw_icon(cfg: dict, size: int) -> Image.Image:
    """各尺寸獨立繪製，小尺寸簡化設計以保持清晰。"""
    img  = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    bg_rgb     = _hex_to_rgb(cfg["bg"])
    accent_rgb = _hex_to_rgb(cfg["accent"])

    # ── 圓角矩形背景 ──
    r   = max(size // 6, 2)
    pad = max(size // 12, 1)
    draw.rounded_rectangle(
        [pad, pad, size - pad - 1, size - pad - 1],
        radius=r,
        fill=bg_rgb + (255,),
    )

    # ≤ 24px：純色背景，不加文字（字太小無意義）
    if size <= 24:
        return img

    def _center_text(text: str, font, y_center: float, fill: tuple):
        bbox = draw.textbbox((0, 0), text, font=font)
        w = bbox[2] - bbox[0]
        h = bbox[3] - bbox[1]
        x = (size - w) / 2 - bbox[0]
        y = y_center - h / 2 - bbox[1]
        draw.text((x, y), text, font=font, fill=fill)

    # 32–40px：只顯示第一個漢字，居中
    if size <= 40:
        fnt = _font(max(size * 52 // 100, 8))
        _center_text(cfg["label"][0], fnt, size * 0.5, accent_rgb + (255,))
        return img

    # 48px+：顯示完整主標
    main_sz = max(size * 38 // 100, 10)
    fnt_main = _font(main_sz)

    if size >= 48:
        sub_sz  = max(size * 16 // 100, 6)
        fnt_sub = _font(sub_sz)
        _center_text(cfg["label"], fnt_main, size * 0.42, accent_rgb + (255,))
        _center_text(cfg["sub"],   fnt_sub,  size * 0.75, accent_rgb + (200,))
    else:
        _center_text(cfg["label"], fnt_main, size * 0.5, accent_rgb + (255,))

    return img


def create_ico(cfg: dict):
    """手動組裝多尺寸 ICO（PIL 的 append_images 對 ICO 無效）。"""
    import io, struct

    # 每個尺寸獨立繪製並編碼為 PNG bytes
    png_chunks: list[bytes] = []
    for s in ICO_SIZES:
        buf = io.BytesIO()
        _draw_icon(cfg, s).save(buf, format="PNG")
        png_chunks.append(buf.getvalue())

    n = len(ICO_SIZES)
    # ICO header（6 bytes）
    header = struct.pack("<HHH", 0, 1, n)
    # 目錄從 header(6) + directory(n*16) 之後開始放圖片資料
    dir_size   = n * 16
    data_offset = 6 + dir_size

    directory = b""
    for i, (s, chunk) in enumerate(zip(ICO_SIZES, png_chunks)):
        w = 0 if s == 256 else s   # ICO 規範：256 以 0 表示
        h = w
        size_bytes  = len(chunk)
        img_offset  = data_offset + sum(len(c) for c in png_chunks[:i])
        directory  += struct.pack("<BBBBHHII",
                                  w, h, 0, 0,      # width height colorCount reserved
                                  1, 32,            # planes bpp
                                  size_bytes, img_offset)

    with open(cfg["out"], "wb") as f:
        f.write(header + directory)
        for chunk in png_chunks:
            f.write(chunk)

    print(f"  OK {os.path.basename(cfg['out'])}")


if __name__ == "__main__":
    print("生成應用程式圖標…")
    for cfg in ICONS:
        create_ico(cfg)
    print(f"\nDone. Icons saved to: {os.path.relpath(ICONS_DIR)}")
