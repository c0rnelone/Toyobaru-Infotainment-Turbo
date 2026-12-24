#!/usr/bin/env python3
"""Infotainment Turbo — mockup of the installer UI (VIEW_MODE_APPDOOR).
Faithful to the real layout in AppdoorView.as: title bar, list header
(APPLICATION/STATUS/ACTION), rows with name+pkg+version+status and an
INSTALL/OPEN button, and a footer with the daemon state. GR86 HMI style
(carbon background, cyan/red/green accents). Design 800x480, 4x
supersampled -> 1600x960.
Note: the real view paints BLANK in the VM (a swf view attach/display gap);
this mockup is the design representation of the current layout, renamed to
'Infotainment Turbo' (design decision, 2026-12-22).
"""
import os
from PIL import Image, ImageDraw, ImageFont, ImageFilter

S = 4
W, H = 800 * S, 480 * S
F = "/usr/share/fonts/truetype/dejavu/"
FONT = F + "DejaVuSans.ttf"
FONT_B = F + "DejaVuSans-Bold.ttf"
FONT_O = F + "DejaVuSans-BoldOblique.ttf"
if not os.path.exists(FONT_O):
    FONT_O = FONT_B
CYAN = 0x00E5FF; RED = 0xEB0A1E; GREEN = 0x00E676; AMBER = 0xFFC400
WHITE = 0xF2F4F8; GRAY = 0x8A93A3; PANEL = 0x10131A; DIM = 0x7A8291
BORDER = 0x3A3F4A; ROW_BG = 0x161B25; DARK = 0x0C0E13


def fnt(size, style="b"):
    return ImageFont.truetype({"r": FONT, "b": FONT_B, "o": FONT_O}[style], size * S)


def hexc(h, a=255):
    return ((h >> 16) & 255, (h >> 8) & 255, h & 255, a)


img = Image.new("RGBA", (W, H), (0, 0, 0, 255))
ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
d = ImageDraw.Draw(ov)


def text(t, x, y, size, color, style="b", anchor="mm", a=255, glow=0):
    if glow:
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(layer).text((x * S, y * S), t, font=fnt(size, style),
                                   fill=hexc(color, 160), anchor=anchor)
        ov.alpha_composite(layer.filter(ImageFilter.GaussianBlur(glow * S)))
    d.text((x * S, y * S), t, font=fnt(size, style), fill=hexc(color, a), anchor=anchor)


def rect(x, y, w, h, fill=None, outline=None, ow=1, a=255, oa=255):
    if fill is not None:
        d.rectangle([x * S, y * S, (x + w) * S, (y + h) * S], fill=hexc(fill, a))
    if outline is not None:
        d.rectangle([x * S, y * S, (x + w) * S, (y + h) * S], outline=hexc(outline, oa),
                    width=max(1, int(ow * S)))


def carbon_bg():
    for yy in range(H):
        t = yy / H
        d.line([(0, yy), (W, yy)], fill=(int(17 - 10 * t), int(18 - 10 * t), int(23 - 13 * t), 255))
    for k in range(-H, W + S, 7 * S):
        d.line([(k, 0), (k + H, H)], fill=hexc(0xFFFFFF, 6), width=1 * S)
        d.line([(W - k, 0), (W - k - H, H)], fill=hexc(0x000000, 40), width=1 * S)


def estW(t, size):
    return len(t) * size * 0.6


# example rows (the vehicle app stands out as installable)
ROWS = [
    ("GR Motorsport Telemetry", "gr-telemetry", "1.0", "STAGED"),
    ("Vehicle Data Logger", "vehlog", "0.4", "ACTIVE"),
    ("Shift Light Pro", "shiftlight", "0.2", "STAGED"),
    ("Lap Timer", "laptimer", "0.7", "STAGED"),
]


def draw():
    carbon_bg()
    # --- title bar ---
    rect(0, 0, 800, 40, fill=PANEL)
    text("INFOTAINMENT TURBO", 20, 19, 18, WHITE, "o", "lm")
    rect(20, 33, 168, 3, fill=RED)
    text("INSTALADOR DE APLICACIONES", 780, 20, 11, GRAY, "b", "rm")
    # --- list header ---
    text("APLICACION", 34, 56, 10, GRAY, "b", "lm")
    text("ESTADO", 545, 56, 10, GRAY, "b", "lm")
    text("ACCION", 722, 56, 10, GRAY, "b", "mm")
    rect(20, 66, 760, 2, fill=BORDER)
    # --- rows ---
    y = 74
    rowH = 66
    for (name, pkg, ver, status) in ROWS:
        rect(20, y, 760, rowH - 6, fill=ROW_BG)
        text(name, 34, y + 18, 16, WHITE, "b", "lm")
        text(pkg, 34, y + 42, 10, GRAY, "r", "lm")
        text("v" + ver, 430, y + 30, 12, GRAY, "b", "lm")
        stColor = GREEN if status == "ACTIVE" else (AMBER if status == "STAGED" else DIM)
        text(status, 545, y + 30, 12, stColor, "b", "lm")
        active = (status == "ACTIVE")
        rect(676, y + 14, 92, 32, fill=CYAN if active else GREEN)
        btn = "ABRIR" if active else "INSTALAR"
        text(btn, 676 + 46, y + 30, 12, DARK, "b", "mm")
        y += rowH
    # --- footer ---
    rect(0, 442, 800, 38, fill=PANEL)
    text("daemon: conectado", 20, 461, 11, GREEN, "b", "lm")
    text("/data/apps", 168, 461, 10, DIM, "r", "lm")
    text("Infotainment Turbo · v0.1", 780, 461, 10, DIM, "b", "rm")


OUT_DIR = os.environ.get("OUT_DIR") or os.path.dirname(os.path.abspath(__file__))
os.makedirs(OUT_DIR, exist_ok=True)
draw()
out = Image.alpha_composite(img, ov).convert("RGB").resize((1600, 960), Image.LANCZOS)
path = os.path.join(OUT_DIR, "infotainment-turbo_installer.png")
out.save(path)
print("ok:", path, out.size)