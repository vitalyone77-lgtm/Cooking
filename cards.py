"""
Фирменные рисованные карточки (Pillow): тёплый кремовый фон с лёгкой фактурой,
тонкая рамка, крупный заголовок слева и живая сезонная сцена справа.
Без нейросети: бесплатно, быстро, всегда получается. Сезонные и праздничные
наборы декора делают карточки разными круглый год.
"""
import math
import os
import random
import re
from io import BytesIO

from PIL import Image, ImageDraw, ImageFont

W, H = 1200, 800
BG, GREEN, SOFT, PEACH = "#FBF7F2", "#2F6B4F", "#E6F0EA", "#FBE3C4"
INK, MUTED, GREEN_DARK = "#2B2622", "#6B625A", "#24593F"

# Палитры сцены и акцентов. Ключи совпадают со style из calendar_themes.
PALETTES = {
    "default":     {"circle": "#E6F0EA", "accent": "#2F6B4F", "soft": "#FBE3C4", "extra": "#D97A4A"},
    "winter":      {"circle": "#DCE8F3", "accent": "#2F5D7A", "soft": "#F7EBDD", "extra": "#C96B4A"},
    "newyear":     {"circle": "#1F4A3A", "accent": "#F2C14E", "soft": "#C94C4C", "extra": "#F7E7CF"},
    "spring":      {"circle": "#E3F0DC", "accent": "#4F7A3A", "soft": "#F7D9E3", "extra": "#E08AA6"},
    "mar8":        {"circle": "#F6DDE6", "accent": "#B84F72", "soft": "#FBE3C4", "extra": "#6E9A4E"},
    "summer":      {"circle": "#FDE7BF", "accent": "#D9822B", "soft": "#D64545", "extra": "#4F7A3A"},
    "autumn":      {"circle": "#F7E1CC", "accent": "#A8542B", "soft": "#E0A33A", "extra": "#6E7A3A"},
    "maslenitsa":  {"circle": "#FBE7C6", "accent": "#D79A2B", "soft": "#FFF6E5", "extra": "#C96B4A"},
    "easter":      {"circle": "#EDE4F4", "accent": "#7A5A9A", "soft": "#F7D9E3", "extra": "#6E9A4E"},
    "may":         {"circle": "#E6EFDA", "accent": "#4F7A3A", "soft": "#D9822B", "extra": "#C96B4A"},
    "rozhestvo":   {"circle": "#E4E8F6", "accent": "#3E4E8A", "soft": "#F7E7C4", "extra": "#D79A2B"},
    "kreschenie":  {"circle": "#D6E9F2", "accent": "#2F5D7A", "soft": "#FFFFFF", "extra": "#5C93A8"},
    "troitsa":     {"circle": "#DFF0D8", "accent": "#3F7A3A", "soft": "#F7EFD9", "extra": "#7A9A4E"},
    "kupala":      {"circle": "#E2EEDB", "accent": "#9A4A2B", "soft": "#FBE3C4", "extra": "#4F7A3A"},
    "pokrov":      {"circle": "#EFE2D6", "accent": "#6B4A7A", "soft": "#DCE8F3", "extra": "#D79A2B"},
}

_FONTS = [
    ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    (r"C:\Windows\Fonts\segoeui.ttf", r"C:\Windows\Fonts\segoeuib.ttf"),
    (r"C:\Windows\Fonts\arial.ttf", r"C:\Windows\Fonts\arialbd.ttf"),
    (os.getenv("CARD_FONT", ""), os.getenv("CARD_FONT_BOLD", "")),
]

# Заголовки — антиква: она делает карточку «книжной», а не служебной.
_SERIFS = [
    ("/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"),
    (r"C:\Windows\Fonts\georgia.ttf", r"C:\Windows\Fonts\georgiab.ttf"),
    (r"C:\Windows\Fonts\times.ttf", r"C:\Windows\Fonts\timesbd.ttf"),
]


def _font(size: int, bold: bool = False, serif: bool = False) -> ImageFont.FreeTypeFont:
    for regular, heavy in (_SERIFS if serif else []) + _FONTS:
        path = heavy if bold else regular
        if path and os.path.exists(path):
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def _palette(style: str) -> dict:
    return PALETTES.get((style or "default").lower(), PALETTES["default"])


def _mix(c1: str, c2: str, t: float) -> str:
    """Смешать два цвета: t=0 — c1, t=1 — c2."""
    t = max(0.0, min(1.0, t))
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{int(x + (y - x) * t):02X}" for x, y in zip(a, b))


def _luminance(color: str) -> float:
    r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    return (0.299 * r + 0.587 * g + 0.114 * b) / 255


def _readable(color: str) -> str:
    """Тёмный вариант акцента для текста: жёлтый на кремовом не читается."""
    return color if _luminance(color) < 0.62 else _mix(color, INK, 0.62)


def _blob(d, cx, cy, r, fill):
    """Мягкая органическая форма — не обязательный ровный круг."""
    pts = []
    for i in range(72):
        a = 2 * math.pi * i / 72
        rr = r * (1 + 0.035 * math.sin(3 * a + 0.8) + 0.02 * math.cos(5 * a + 1.7))
        pts.append((cx + math.cos(a) * rr * 1.03, cy + math.sin(a) * rr * 0.96))
    d.polygon(pts, fill=fill)


def _star(d, x, y, r, color):
    d.polygon([(x, y - r), (x + r * 0.26, y - r * 0.26), (x + r, y),
               (x + r * 0.26, y + r * 0.26), (x, y + r),
               (x - r * 0.26, y + r * 0.26), (x - r, y), (x - r * 0.26, y - r * 0.26)],
              fill=color)


def _heart(d, x, y, r, color):
    d.ellipse((x - r, y - r * 0.9, x, y + r * 0.1), fill=color)
    d.ellipse((x, y - r * 0.9, x + r, y + r * 0.1), fill=color)
    d.polygon([(x - r, y - r * 0.05), (x + r, y - r * 0.05), (x, y + r)], fill=color)


def _capsule(d, x, y, length, width, angle, fill, outline=None):
    ux, uy = math.cos(angle), math.sin(angle)
    x0, y0 = x - ux * length / 2, y - uy * length / 2
    x1, y1 = x + ux * length / 2, y + uy * length / 2
    d.line([(x0, y0), (x1, y1)], fill=fill, width=int(width))
    r = width / 2
    d.ellipse((x0 - r, y0 - r, x0 + r, y0 + r), fill=fill)
    d.ellipse((x1 - r, y1 - r, x1 + r, y1 + r), fill=fill)
    if outline:
        d.line([(x0, y0), (x1, y1)], fill=outline, width=max(2, int(width * 0.22)))


def parse(title: str, recipe_text: str) -> dict:
    """Название и числа из рецепта (формат: «⏱ Время: 30 мин | 👥 Порций: 2», «Калорийность: 320 ккал | Б: 24 г | ...»)."""
    t = recipe_text or ""
    num = lambda pat: (re.search(pat, t) or [None, None])[1]
    clean = re.sub(r"^[^\wА-Яа-яЁё]+", "", title or "").strip() or "Рецепт дня"
    time_ = (re.search(r"Время:\s*([^|\n]+)", t) or [None, ""])[1].strip()
    return {"title": clean, "time": time_, "servings": num(r"Порций:\s*(\d+)"), "kcal": num(r"(\d[\d.,]*)\s*ккал"),
            "protein": num(r"Б:\s*([\d.,]+)"), "fat": num(r"Ж:\s*([\d.,]+)"), "carb": num(r"У:\s*([\d.,]+)")}


def _wrap(draw, text: str, font, max_width: int) -> list[str]:
    lines, cur = [], ""
    for word in (text or "").split():
        trial = f"{cur} {word}".strip()
        if draw.textlength(trial, font=font) <= max_width or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    return lines + ([cur] if cur else [])


def _fit(draw, text: str, max_width: int, sizes, max_lines: int, serif: bool = True):
    """Подобрать размер шрифта так, чтобы строк было не больше max_lines."""
    fsize, lines = sizes[-1], []
    for fsize in sizes:
        lines = _wrap(draw, text, _font(fsize, True, serif), max_width)
        if len(lines) <= max_lines:
            break
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        last = lines[-1]
        while last and draw.textlength(last + "…", font=_font(fsize, True, serif)) > max_width:
            last = last[:-1].rstrip()
        lines[-1] = last + "…"
    return fsize, lines


def _pill(draw, x: int, y: int, text: str, font, fill=SOFT, color=GREEN_DARK, pad_x: int = 24, pad_y: int = 10) -> int:
    w = int(draw.textlength(text, font=font))
    h = font.size + pad_y * 2
    draw.rounded_rectangle((x, y, x + w + pad_x * 2, y + h), radius=h // 2, fill=fill)
    draw.text((x + pad_x, y + pad_y - 2), text, font=font, fill=color)
    return x + w + pad_x * 2 + 14


# ---------- векторные примитивы ----------

def _leaf(d, x, y, length, width, angle, fill):
    """Гладкий лист: две симметричные дуги, а не ромб."""
    ux, uy = math.cos(angle), math.sin(angle)
    vx, vy = -uy, ux
    pts = []
    for i in range(9):
        t = i / 8
        w = math.sin(math.pi * t) * width
        pts.append((x + ux * length * t + vx * w, y + uy * length * t + vy * w))
    for i in range(7, -1, -1):
        t = i / 8
        w = math.sin(math.pi * t) * width
        pts.append((x + ux * length * t - vx * w, y + uy * length * t - vy * w))
    d.polygon(pts, fill=fill)
    d.line([(x, y), (x + ux * length * 0.82, y + uy * length * 0.82)],
           fill=_mix(fill, "#FFFFFF", 0.28), width=2)


def _snowflake(d, x, y, size, color, width=3):
    for ang in (0, math.pi / 3, 2 * math.pi / 3):
        dx, dy = math.cos(ang) * size, math.sin(ang) * size
        d.line((x - dx, y - dy, x + dx, y + dy), fill=color, width=width)


def _pine(d, x, y, length, angle, color):
    ux, uy = math.cos(angle), math.sin(angle)
    tip = (x + ux * length, y + uy * length)
    d.line([(x, y), tip], fill=color, width=5)
    for i in range(1, 8):
        t = i / 8
        px, py = x + ux * length * t, y + uy * length * t
        for side in (-1, 1):
            d.line([(px, py), (px - uy * 16 * side + ux * 9, py + ux * 16 * side + uy * 9)], fill=color, width=3)
    for t in (0.35, 0.55, 0.75, 0.9):
        px, py = x + ux * length * t, y + uy * length * t
        _leaf(d, px, py, length * 0.16, length * 0.035, angle + 0.9, color)
        _leaf(d, px, py, length * 0.16, length * 0.035, angle - 0.9, color)


def _tulip(d, x, y, height, color, green):
    top = y - height
    d.line([(x, y), (x, top + height * 0.22)], fill=green, width=5)
    _leaf(d, x, y - height * 0.10, height * 0.30, height * 0.075, math.radians(-155), green)
    _leaf(d, x, y - height * 0.03, height * 0.26, height * 0.065, math.radians(-25), green)
    r = height * 0.16
    d.ellipse((x - r * 1.10, top - r * 0.30, x + r * 1.10, top + r * 2.25), fill=color)
    d.ellipse((x - r * 1.02, top - r * 0.95, x + r * 0.12, top + r * 1.35), fill=color)
    d.ellipse((x - r * 0.12, top - r * 0.95, x + r * 1.02, top + r * 1.35), fill=color)
    d.line([(x, top + r * 0.55), (x, top + r * 1.9)], fill=_mix(color, "#FFFFFF", 0.28), width=3)


def _berry(d, x, y, r, color):
    d.ellipse((x - r, y - r, x + r, y + r), fill=color)
    d.ellipse((x - r * 0.45, y - r * 0.55, x - r * 0.05, y - r * 0.15), fill="#FFFFFF")


def _mandarin(d, x, y, r, color, green):
    d.ellipse((x - r, y - r, x + r, y + r), fill=color)
    d.arc((x - r * 0.7, y - r * 0.8, x + r * 0.2, y + r * 0.1), 190, 300, fill="#FFFFFF", width=4)
    _leaf(d, x, y - r * 0.9, r * 0.9, r * 0.28, math.radians(-55), green)


def _candle(d, x, y, h, width, color, flame, glow, back):
    """Свеча с мягким тёплым ореолом: плавный градиент от цвета фона к тёплому."""
    steps = 14
    for i in range(steps, 0, -1):
        t = i / steps
        k = 0.5 + 2.7 * t
        fill = _mix(back, glow, 0.04 + 0.22 * (1 - t))
        d.ellipse((x - width * k, y - h - width * k * 1.15,
                   x + width * k, y - h + width * k * 1.05), fill=fill)
    d.rounded_rectangle((x - width / 2, y - h, x + width / 2, y), radius=width * 0.18, fill=color)
    d.line([(x, y - h), (x, y - h - width * 0.35)], fill=INK, width=4)
    d.polygon([(x, y - h - width * 1.35), (x + width * 0.42, y - h - width * 0.45),
               (x, y - h - width * 0.2), (x - width * 0.42, y - h - width * 0.45)], fill=flame)
    d.ellipse((x - width * 0.13, y - h - width * 0.75, x + width * 0.13, y - h - width * 0.35), fill="#FFF3C4")


def _pumpkin(d, x, y, r, color, dark, green):
    for dx in (-r * 0.55, 0, r * 0.55):
        d.ellipse((x + dx - r * 0.55, y - r, x + dx + r * 0.55, y + r), fill=color, outline=dark, width=2)
    d.rectangle((x - r * 0.1, y - r * 1.18, x + r * 0.1, y - r * 0.82), fill=green)
    _leaf(d, x + r * 0.08, y - r * 1.0, r * 0.55, r * 0.16, math.radians(-35), green)


def _pancakes(d, x, y, r, color, butter):
    for i in range(4):
        yy = y + r * 0.30 - i * r * 0.15
        d.ellipse((x - r, yy - r * 0.22, x + r, yy + r * 0.22), fill=color, outline="#D69A2F", width=2)
        d.arc((x - r * 0.86, yy - r * 0.10, x + r * 0.86, yy + r * 0.22), 20, 160,
              fill="#C9882A", width=3)
    top = y - r * 0.15
    # мёд: лужица сверху и подтёки по бокам
    d.ellipse((x - r * 0.44, top - r * 0.14, x + r * 0.44, top + r * 0.08), fill="#C9882A")
    for dx, hh in ((-0.30, 0.34), (0.02, 0.48), (0.30, 0.26)):
        d.rounded_rectangle((x + r * dx - r * 0.035, top - r * 0.02,
                             x + r * dx + r * 0.035, top + r * hh), radius=r * 0.035, fill="#C9882A")
    # масло и ягоды
    d.rounded_rectangle((x - r * 0.16, top - r * 0.26, x + r * 0.16, top - r * 0.12),
                        radius=5, fill=butter, outline="#F2D79A", width=2)
    d.ellipse((x - r * 0.42, top - r * 0.20, x - r * 0.22, top), fill="#C94C4C")
    d.ellipse((x + r * 0.22, top - r * 0.18, x + r * 0.42, top + r * 0.02), fill="#B84F72")


def _kulich(d, x, y, w, h, cake, icing, sprinkle):
    d.rounded_rectangle((x - w / 2, y - h, x + w / 2, y), radius=w * 0.12, fill=cake)
    d.rounded_rectangle((x - w * 0.58, y - h - h * 0.18, x + w * 0.58, y - h + h * 0.12), radius=w * 0.14, fill=icing)
    for i, dx in enumerate((-w * 0.38, -w * 0.1, w * 0.18, w * 0.4)):
        d.ellipse((x + dx - 8, y - h + h * 0.05, x + dx + 8, y - h + h * 0.21), fill=icing)
        d.line([(x + dx, y - h - h * 0.05), (x + dx + 8, y - h + h * 0.05)], fill=sprinkle, width=3)
        d.line([(x + dx, y - h - h * 0.02), (x + dx - 7, y - h + h * 0.08)], fill=sprinkle, width=3)


def _skewer(d, x, y, length, meat, veg, flame=None):
    d.line([(x - length / 2, y + length * 0.18), (x + length / 2, y - length * 0.18)], fill="#8A6A4A", width=5)
    for i in range(3):
        t = i / 3
        cx = x - length * 0.28 + length * 0.28 * i
        cy = y + length * 0.10 - length * 0.10 * i
        d.rounded_rectangle((cx - 22, cy - 22, cx + 22, cy + 22), radius=8, fill=meat if i % 2 else veg)
        d.ellipse((cx - 13, cy - 13, cx + 5, cy + 3), fill=_mix(meat if i % 2 else veg, "#FFFFFF", 0.30))
        for gx in (-9, 2, 13):
            d.line([(cx + gx - 4, cy - 14), (cx + gx + 6, cy + 14)],
                   fill=_mix(meat if i % 2 else veg, "#000000", 0.16), width=2)
    if flame:
        d.polygon([(x + length * 0.38, y + length * 0.02), (x + length * 0.50, y + length * 0.16),
                   (x + length * 0.40, y + length * 0.28)], fill=flame)
        d.polygon([(x + length * 0.45, y + length * 0.06), (x + length * 0.56, y + length * 0.18),
                   (x + length * 0.46, y + length * 0.28)], fill="#F2C14E")


def _spoon(d, x, y, length, angle, color):
    ux, uy = math.cos(angle), math.sin(angle)
    d.line([(x, y), (x + ux * length, y + uy * length)], fill=color, width=9)
    d.rounded_rectangle((x - 15, y - 21, x + 15, y + 21), radius=14, fill=color)
    d.ellipse((x - 8, y - 13, x + 7, y + 8), fill=_mix(color, "#FFFFFF", 0.18))


def _tomato(d, x, y, r, green):
    d.ellipse((x - r, y - r * 0.92, x + r, y + r * 0.98), fill="#D64545")
    d.arc((x - r * 0.72, y - r * 0.70, x + r * 0.18, y + r * 0.12), 190, 300, fill="#F08A7A", width=4)
    for ang in range(0, 360, 60):
        _leaf(d, x, y - r * 0.78, r * 0.52, r * 0.14, math.radians(ang), green)


def _cucumber(d, x, y, length, width, angle, color, dark):
    _capsule(d, x, y, length, width, angle, color, dark)
    ux, uy = math.cos(angle), math.sin(angle)
    d.line([(x - ux * length * 0.36, y - uy * length * 0.36),
            (x + ux * length * 0.36, y + uy * length * 0.36)],
           fill=_mix(color, "#FFFFFF", 0.55), width=3)
    for t in (-0.22, 0.0, 0.22):
        px, py = x + ux * length * t, y + uy * length * t
        d.ellipse((px - 3, py - 3, px + 3, py + 3), fill=dark)


def _herb(d, x, y, length, angle, color):
    ux, uy = math.cos(angle), math.sin(angle)
    d.line([(x, y), (x + ux * length, y + uy * length)], fill=color, width=4)
    for t, side in ((0.24, 1), (0.42, -1), (0.60, 1), (0.78, -1)):
        px, py = x + ux * length * t, y + uy * length * t
        _leaf(d, px, py, length * 0.30, length * 0.075, angle + side * 0.95, color)


def _mug(d, x, y, w, h, color, drink, accent, steam):
    # ручка рисуется первой и «прячется» за корпусом — иначе висит отдельной дугой
    d.arc((x + w * 0.26, y - h * 0.70, x + w * 0.92, y - h * 0.18), -75, 105, fill=accent, width=11)
    d.rounded_rectangle((x - w / 2, y - h, x + w / 2, y), radius=w * 0.18,
                        fill=color, outline=accent, width=3)
    d.ellipse((x - w * 0.46, y - h - 8, x + w * 0.46, y - h + 18), fill=drink)
    d.ellipse((x - w * 0.30, y - h - 2, x + w * 0.30, y - h + 10), fill=_mix(drink, "#FFFFFF", 0.18))
    for k, dx in enumerate((-w * 0.18, 0, w * 0.18)):
        pts = [(x + dx + math.sin(i * 0.9 + k) * 6, y - h - 24 - i * 9) for i in range(7)]
        d.line(pts, fill=steam, width=3, joint="curve")


def _cinnamon(d, x, y, length, angle, color, dark):
    _capsule(d, x, y, length, 13, angle, color, dark)
    ux, uy = math.cos(angle), math.sin(angle)
    d.line([(x - ux * length * 0.34, y - uy * length * 0.34),
            (x + ux * length * 0.34, y + uy * length * 0.34)], fill=dark, width=3)


def _cookie(d, x, y, r, color, dark):
    d.ellipse((x - r, y - r, x + r, y + r), fill=color, outline=dark, width=2)
    for dx, dy in ((-0.35, -0.25), (0.22, -0.38), (0.38, 0.20), (-0.18, 0.34), (-0.45, 0.12)):
        d.ellipse((x + dx * r - 4, y + dy * r - 4, x + dx * r + 4, y + dy * r + 4), fill=dark)


def _lemon(d, x, y, r, color):
    d.ellipse((x - r, y - r, x + r, y + r), fill=color, outline=_mix(color, "#000000", 0.18), width=2)
    d.ellipse((x - r * 0.78, y - r * 0.78, x + r * 0.78, y + r * 0.78), fill="#FFF6DA")
    for ang in range(0, 360, 45):
        a = math.radians(ang)
        d.line([(x, y), (x + math.cos(a) * r * 0.72, y + math.sin(a) * r * 0.72)], fill=color, width=2)


def _apple(d, x, y, r, color, dark, green):
    d.ellipse((x - r, y - r * 0.95, x + r, y + r), fill=color, outline=dark, width=2)
    d.ellipse((x - r * 0.62, y - r * 0.55, x - r * 0.10, y + r * 0.05), fill=_mix(color, "#FFFFFF", 0.45))
    d.line([(x, y - r * 0.88), (x + r * 0.06, y - r * 1.28)], fill="#6B4A2A", width=4)
    _leaf(d, x + r * 0.06, y - r * 1.18, r * 0.48, r * 0.14, math.radians(-30), green)


def _egg(d, x, y, rx, ry, color, light, dark):
    d.ellipse((x - rx, y - ry, x + rx, y + ry), fill=color, outline=dark, width=2)
    for dy in (-0.35, 0.0, 0.35):
        d.arc((x - rx * 0.9, y + dy * ry - ry * 0.20, x + rx * 0.9, y + dy * ry + ry * 0.20),
              200, 340, fill=light, width=3)
    d.ellipse((x - rx * 0.36, y - ry * 0.42, x - rx * 0.12, y - ry * 0.18), fill=light)


def _willow(d, x, y, length, angle, branch, bud):
    ux, uy = math.cos(angle), math.sin(angle)
    d.line([(x, y), (x + ux * length, y + uy * length)], fill=branch, width=4)
    for t in (0.25, 0.42, 0.60, 0.78, 0.92):
        px, py = x + ux * length * t, y + uy * length * t
        for side in (-1, 1):
            bx, by = px + side * 10, py - 10
            d.ellipse((bx - 8, by - 8, bx + 8, by + 8), fill=bud)
            d.ellipse((bx - 4, by - 6, bx + 4, by + 2), fill=_mix(bud, "#FFFFFF", 0.45))


def _gift(d, x, y, w, h, color, ribbon):
    d.rounded_rectangle((x - w / 2, y - h, x + w / 2, y), radius=w * 0.08, fill=color, outline=ribbon, width=3)
    d.rectangle((x - w * 0.08, y - h, x + w * 0.08, y), fill=ribbon)
    d.rectangle((x - w / 2, y - h * 0.58, x + w / 2, y - h * 0.44), fill=ribbon)
    d.ellipse((x - w * 0.30, y - h - h * 0.18, x - w * 0.02, y - h + h * 0.08), fill=ribbon)
    d.ellipse((x + w * 0.02, y - h - h * 0.18, x + w * 0.30, y - h + h * 0.08), fill=ribbon)
    d.ellipse((x - w * 0.06, y - h - h * 0.04, x + w * 0.06, y - h + h * 0.08), fill=_mix(ribbon, "#FFFFFF", 0.25))


def _vase(d, x, y, w, h, color, accent):
    """Ваза с плечиками и узким горлом — силуэт вместо трапеции."""
    body = [(x - w * 0.30, y - h * 0.96), (x - w * 0.46, y - h * 0.58),
            (x - w * 0.50, y - h * 0.16), (x - w * 0.30, y),
            (x + w * 0.30, y), (x + w * 0.50, y - h * 0.16),
            (x + w * 0.46, y - h * 0.58), (x + w * 0.30, y - h * 0.96)]
    d.polygon(body, fill=color)
    d.line(body + [body[0]], fill=accent, width=3, joint="curve")
    d.ellipse((x - w * 0.34, y - h - 9, x + w * 0.34, y - h + 11), fill=color, outline=accent, width=3)
    d.arc((x - w * 0.36, y - h * 0.55, x + w * 0.36, y - h * 0.05), 200, 340,
          fill=_mix(color, "#FFFFFF", 0.55), width=5)
    d.line([(x + w * 0.22, y - h * 0.30), (x + w * 0.30, y - h * 0.06)],
           fill=_mix(color, "#000000", 0.08), width=4)


def _glass(d, x, y, w, h, juice, accent, light):
    d.rounded_rectangle((x - w / 2, y - h, x + w / 2, y), radius=w * 0.12,
                        fill=_mix("#FFFFFF", light, 0.35), outline=accent, width=3)
    d.rectangle((x - w / 2 + 5, y - h * 0.52, x + w / 2 - 5, y - 5), fill=juice)
    d.ellipse((x - w / 2 + 5, y - h * 0.52 - 8, x + w / 2 - 5, y - h * 0.52 + 8), fill=_mix(juice, "#FFFFFF", 0.22))
    for dx, dy, r in ((-w * 0.2, -h * 0.22, 4), (w * 0.14, -h * 0.36, 3), (w * 0.05, -h * 0.12, 5)):
        d.ellipse((x + dx - r, y + dy - r, x + dx + r, y + dy + r), fill=_mix(juice, "#FFFFFF", 0.55))
    d.line([(x + w * 0.16, y - h - 18), (x + w * 0.30, y - h * 0.35)], fill=accent, width=5)


def _grill(d, x, y, w, h, dark, accent):
    d.rounded_rectangle((x - w / 2, y - h / 2, x + w / 2, y + h / 2), radius=h * 0.35, fill=dark)
    for i in range(4):
        yy = y - h * 0.28 + i * h * 0.18
        d.line([(x - w * 0.40, yy), (x + w * 0.40, yy)], fill=accent, width=3)


def _smoke(d, x, y, length, color):
    for k, dx in enumerate((-18, 0, 18)):
        pts = [(x + dx + math.sin(i * 0.8 + k) * 9, y - i * length / 8) for i in range(9)]
        d.line(pts, fill=color, width=3, joint="curve")


def _flame(d, x, y, h, w, outer, inner):
    d.polygon([(x, y - h), (x + w * 0.48, y - h * 0.42), (x, y), (x - w * 0.48, y - h * 0.42)], fill=outer)
    d.polygon([(x, y - h * 0.72), (x + w * 0.24, y - h * 0.30), (x, y - h * 0.08),
               (x - w * 0.24, y - h * 0.30)], fill=inner)


def _sun(d, x, y, r, color):
    d.ellipse((x - r, y - r, x + r, y + r), fill=color)
    for ang in range(0, 360, 45):
        a = math.radians(ang)
        d.line([(x + math.cos(a) * r * 1.28, y + math.sin(a) * r * 1.28),
                (x + math.cos(a) * r * 1.55, y + math.sin(a) * r * 1.55)], fill=color, width=4)


# ---------- композиция карточки ----------

def _background(w: int, h: int, pal: dict) -> Image.Image:
    """Тёплый градиент, мягкие пятна и едва заметная бумажная фактура."""
    img = Image.new("RGB", (w, h), BG)
    d = ImageDraw.Draw(img)
    top = _mix(BG, pal["circle"], 0.07)
    bottom = _mix(BG, pal["soft"], 0.10)
    for y in range(h):
        d.line([(0, y), (w, y)], fill=_mix(top, bottom, y / max(1, h - 1)))
    # очень мягкое световое пятно слева снизу, без чёткой границы
    d.ellipse((-360, h - 300, 430, h + 330), fill=_mix(BG, pal["soft"], 0.13))
    rnd = random.Random(17 * len(pal["accent"]) + 3 * w + h)
    for _ in range(80):
        x, y = rnd.randrange(64, w - 64), rnd.randrange(64, h - 64)
        r = rnd.choice((1, 1, 1, 2))
        dot = _mix(BG, pal["accent"], 0.10)
        d.ellipse((x - r, y - r, x + r, y + r), fill=dot)
    return img


def _frame(d, w: int, h: int, pal: dict):
    """Тонкая двойная рамочка с ромбиками в углах — «открытка», а не слайд."""
    outer = _mix(pal["accent"], BG, 0.45)
    inner = _mix(pal["accent"], BG, 0.72)
    d.rounded_rectangle((26, 26, w - 26, h - 26), radius=34, outline=outer, width=3)
    d.rounded_rectangle((36, 36, w - 36, h - 36), radius=28, outline=inner, width=1)
    for x, y in ((26, 26), (w - 26, 26), (26, h - 26), (w - 26, h - 26)):
        _star(d, x, y, 9, outer)


def _board(d, cx, cy, r, pal):
    """Стол-подложка: к нему «прикрепляется» вся сцена."""
    rx, ry = r * 1.02, r * 0.15
    d.ellipse((cx - rx, cy - ry + 12, cx + rx, cy + ry + 12), fill=_mix(BG, pal["accent"], 0.20))
    d.ellipse((cx - rx, cy - ry, cx + rx, cy + ry), fill="#FFFCF7",
              outline=_mix(pal["accent"], BG, 0.42), width=3)
    d.ellipse((cx - rx * 0.86, cy - ry * 0.62, cx + rx * 0.86, cy + ry * 0.62),
              outline=_mix(pal["accent"], BG, 0.72), width=2)


def _bowl(d, cx, rim_y, r, pal):
    w = r * 0.84
    d.rounded_rectangle((cx - w, rim_y, cx + w, rim_y + r * 0.72), radius=r * 0.30,
                        fill=pal["soft"], outline=_readable(pal["accent"]), width=5)
    d.ellipse((cx - w, rim_y - r * 0.22, cx + w, rim_y + r * 0.22),
              fill=_mix(pal["soft"], "#FFFFFF", 0.45), outline=_readable(pal["accent"]), width=5)
    d.ellipse((cx - w * 0.82, rim_y - r * 0.15, cx + w * 0.82, rim_y + r * 0.15), fill="#E7A64C")
    d.arc((cx - r * 0.26, rim_y - r * 0.15, cx + r * 0.10, rim_y + r * 0.10), 250, 60,
          fill="#FFF7EA", width=8)
    for dx, ang in ((-0.32, -0.9), (0.0, -1.25), (0.30, -0.7)):
        _leaf(d, cx + r * dx, rim_y - r * 0.02, r * 0.20, r * 0.055, ang, GREEN_DARK)
    _smoke(d, cx - r * 0.18, rim_y - r * 0.55, r * 0.42, _mix(pal["accent"], BG, 0.45))


def _plate(d, cx, base, r, pal, scale: float = 1.0):
    """Тонкая тарелка на столе — под закуски, рыбу и десерт."""
    rx = r * 0.72 * scale
    d.ellipse((cx - rx, base - r * 0.10 + 12, cx + rx, base + r * 0.20 + 12),
              fill=_mix(BG, pal["accent"], 0.20))
    d.ellipse((cx - rx, base - r * 0.10, cx + rx, base + r * 0.20), fill="#FFFCF7",
              outline=_mix(pal["accent"], BG, 0.42), width=3)
    d.ellipse((cx - rx * 0.80, base - r * 0.04, cx + rx * 0.80, base + r * 0.12),
              outline=_mix(pal["accent"], BG, 0.70), width=2)


def _pot(d, cx, base, r, pal):
    """Кастрюля с крышкой и паром — «горячее»."""
    w = r * 0.66
    top = base - r * 0.60
    edge = "#2F3B35"
    for dx in (-1, 1):
        hx = cx + dx * w
        d.ellipse((hx - r * 0.11, top + r * 0.14, hx + r * 0.11, top + r * 0.28), fill=edge)
    d.rounded_rectangle((cx - w, top, cx + w, base + r * 0.02), radius=r * 0.10,
                        fill="#46564E", outline=edge, width=4)
    d.ellipse((cx - w * 1.04, top - r * 0.14, cx + w * 1.04, top + r * 0.08),
              fill="#5C6E64", outline=edge, width=4)
    d.ellipse((cx - r * 0.09, top - r * 0.28, cx + r * 0.09, top - r * 0.12), fill="#3B4942",
              outline=edge, width=2)
    _smoke(d, cx - r * 0.22, top - r * 0.34, r * 0.55, _mix(pal["accent"], BG, 0.35))
    _smoke(d, cx + r * 0.12, top - r * 0.46, r * 0.45, _mix(pal["accent"], BG, 0.45))


def _fish(d, cx, base, r, pal):
    """Рыба на тарелке с лимоном — «рыба»."""
    fx = cx - r * 0.10
    by = base - r * 0.24
    bw, bh = r * 0.44, r * 0.26
    d.ellipse((fx - bw, by - bh, fx + bw, by + bh), fill="#A9C3D3", outline="#6F8E9F", width=3)
    d.polygon([(fx + bw * 0.82, by), (fx + bw * 1.38, by - bh * 0.95),
               (fx + bw * 1.38, by + bh * 0.95)], fill="#8FAFBE", outline="#6F8E9F")
    d.ellipse((fx - bw * 0.68, by - bh * 0.44, fx - bw * 0.48, by - bh * 0.18), fill="#2F3B35")
    d.arc((fx - bw * 0.12, by - bh * 0.52, fx + bw * 0.70, by + bh * 0.52), 250, 290,
          fill="#6F8E9F", width=3)
    _lemon(d, fx - bw * 1.20, base - r * 0.02, r * 0.13, "#F2C14E")
    _herb(d, fx - bw * 0.90, base - r * 0.10, r * 0.26, math.radians(-70), pal["accent"])


def _potato(d, x, y, r, color):
    """Картофелина — для гарнира."""
    d.ellipse((x - r, y - r * 0.78, x + r, y + r * 0.78), fill=color,
              outline=_mix(color, "#000000", 0.18), width=2)
    for dx, dy in ((-0.35, 0.15), (0.20, -0.20), (0.35, 0.25)):
        d.ellipse((x + r * dx - 2, y + r * dy - 2, x + r * dx + 2, y + r * dy + 2),
                  fill=_mix(color, "#000000", 0.25))


def _garnish(d, cx, base, r, pal):
    """Миска с гарниром: картофель, огурец, зелень."""
    _bowl(d, cx, base - r * 0.36, r * 0.60, pal)
    for dx, dy, color in ((-0.34, 0.05, "#D9A05B"), (-0.10, -0.03, "#C98E4C"),
                          (0.16, 0.04, "#D9A05B")):
        _potato(d, cx + r * dx, base - r * 0.30 + r * dy, r * 0.09, color)
    _cucumber(d, cx + r * 0.46, base - r * 0.28, r * 0.24, r * 0.065, math.radians(-18),
              "#6E9A4E", "#4F7A3A")


def _cake(d, cx, base, r, pal):
    """Двухъярусный торт с ягодами — «десерт»."""
    _plate(d, cx, base + r * 0.02, r, pal, 0.82)
    w = r * 0.50
    d.rounded_rectangle((cx - w, base - r * 0.34, cx + w, base - r * 0.02), radius=r * 0.06,
                        fill="#E8C9A8", outline="#B98C63", width=3)
    d.rectangle((cx - w, base - r * 0.20, cx + w, base - r * 0.10), fill="#FFF6E5")
    w2 = w * 0.66
    d.rounded_rectangle((cx - w2, base - r * 0.58, cx + w2, base - r * 0.32), radius=r * 0.05,
                        fill="#E8C9A8", outline="#B98C63", width=3)
    d.rectangle((cx - w2, base - r * 0.46, cx + w2, base - r * 0.38), fill="#FFF6E5")
    for dx, color in ((-0.34, "#B84F72"), (0.0, "#D64545"), (0.34, "#6E9A4E")):
        _berry(d, cx + w2 * dx, base - r * 0.61, r * 0.055, color)


def _appetizer(d, cx, base, r, pal, accent):
    """Тарелка с канапе — «закуска»."""
    _plate(d, cx, base, r, pal, 0.80)
    for dx, dy in ((-0.30, 0.02), (0.0, -0.06), (0.30, 0.04)):
        x, y = cx + r * dx, base - r * 0.02 + r * dy
        d.rounded_rectangle((x - r * 0.12, y - r * 0.10, x + r * 0.12, y + r * 0.06), radius=8,
                            fill="#E0B57A", outline="#B98C63", width=2)
        d.ellipse((x - r * 0.075, y - r * 0.18, x + r * 0.075, y - r * 0.04), fill="#D64545")
        _herb(d, x, y - r * 0.16, r * 0.12, math.radians(-90), accent)


def _drink(d, cx, base, r, pal, accent):
    """Два бокала с напитком — «напиток»."""
    _glass(d, cx - r * 0.26, base + r * 0.02, r * 0.30, r * 0.92, "#E8B04B", accent, "#FFF3C4")
    _glass(d, cx + r * 0.22, base + r * 0.04, r * 0.26, r * 0.78, "#D9822B", accent, "#FFE9C8")
    _berry(d, cx + r * 0.50, base + r * 0.02, r * 0.055, "#B84F72")
    _herb(d, cx + r * 0.50, base - r * 0.02, r * 0.18, math.radians(-80), pal["accent"])


NEWYEAR_VARIANTS = (("салат", "салат"), ("горяч", "горячее"), ("рыб", "рыба"),
                    ("гарнир", "гарнир"), ("десерт", "десерт"), ("сладк", "десерт"),
                    ("напит", "напиток"), ("закус", "закуска"))

_SECTION_DISH_CODES = {
    "zavtrak": "завтрак", "obed": "обед", "uzhin": "ужин", "perekus": "перекус",
    "desert": "десерт", "supy": "суп", "kbzhu": "полезное", "zabeg": "забег",
    "massa": "масса", "balans": "баланс", "ayurveda": "аюрведа", "funkcii": "возможности",
}

# Длинные фразы — раньше коротких слов: «блинный пирог» — пирог, а не блины.
_DISH_RULES = (
    ("ягодный пирог", "ягодный пирог"), ("осенний пирог", "осенний пирог"),
    ("зеленые щи", "щи"), ("сочиво", "сочиво"), ("кутья", "кутья"),
    ("блинный пирог", "пирог"), ("мясное горячее", "мясо"), ("легкое горячее", "горячее"),
    ("овощи на мангале", "овощи"), ("легкий суп", "суп"), ("теплый салат", "салат"),
    ("весенний салат", "салат"), ("творожная пасха", "пасха"), ("фруктовое", "фрукты"),
    ("крупяное", "крупы"), ("овощное", "овощи"), ("набор массы", "масса"),
    ("подготовка к забегу", "забег"), ("сбалансированное", "баланс"),
    ("по кбжу", "полезное"), ("кбжу", "полезное"), ("возможност", "возможности"),
    ("функци", "возможности"),
    # Суп — главное слово в названии вроде «Овощной суп» или «Куриный суп с крупой»,
    # поэтому раньше ингредиентов («овощ», «круп», «мяс», «рыб»).
    ("суп", "суп"),
    ("гриль", "гриль"), ("блин", "блины"), ("оладь", "оладьи"), ("сырник", "сырники"),
    ("начинк", "начинки"), ("выпечк", "выпечка"), ("пирог", "пирог"), ("кулич", "кулич"),
    ("пасх", "пасха"), ("крашенк", "крашенки"), ("закуск", "закуска"), ("салат", "салат"),
    ("горяч", "горячее"), ("рыб", "рыба"), ("гарнир", "гарнир"), ("десерт", "десерт"),
    ("сладк", "десерт"), ("напит", "напиток"), ("овощ", "овощи"), ("круп", "крупы"),
    ("фрукт", "фрукты"), ("мяс", "мясо"), ("завтрак", "завтрак"),
    ("обед", "обед"), ("ужин", "ужин"), ("перекус", "перекус"), ("полезн", "полезное"),
    ("забег", "забег"), ("масс", "масса"), ("баланс", "баланс"), ("аюрвед", "аюрведа"),
)


def dish_code(variant: str) -> str:
    """Код раздела/ярлык блюда -> канонический код сцены; неизвестное — пустая строка."""
    v = (variant or "").strip().lower().replace("ё", "е")
    if not v:
        return ""
    if v in _SECTION_DISH_CODES:
        return _SECTION_DISH_CODES[v]
    for needle, code in _DISH_RULES:
        if needle in v:
            return code
    return ""


def _newyear_variant(variant: str) -> str:
    """Ярлык блюда -> код сцены; неизвестный ярлык — общая праздничная сцена."""
    code = dish_code(variant)
    return code if code in ("закуска", "салат", "горячее", "рыба", "гарнир", "десерт", "напиток") else ""


def _newyear_dish(d, cx, base, r, code, pal, accent, back):
    """Центральное блюдо новогоднего стола: у каждой карточки набора своё."""
    if code == "салат":
        _bowl(d, cx, base - r * 0.34, r * 0.60, pal)
        _tomato(d, cx - r * 0.46, base - r * 0.30, r * 0.12, pal["accent"])
        _cucumber(d, cx + r * 0.46, base - r * 0.28, r * 0.26, r * 0.07, math.radians(-18),
                  "#6E9A4E", "#4F7A3A")
    elif code == "горячее":
        _pot(d, cx - r * 0.06, base, r, pal)
    elif code == "рыба":
        _plate(d, cx - r * 0.14, base, r, pal, 0.90)
        _fish(d, cx - r * 0.10, base, r, pal)
    elif code == "гарнир":
        _garnish(d, cx - r * 0.04, base, r, pal)
    elif code == "десерт":
        _cake(d, cx - r * 0.04, base, r, pal)
    elif code == "напиток":
        _drink(d, cx - r * 0.04, base, r, pal, accent)
    elif code == "закуска":
        _appetizer(d, cx - r * 0.10, base, r, pal, accent)
    else:
        d.ellipse((cx - r * 0.34, base - r * 0.04, cx + r * 0.34, base + r * 0.10),
                  fill=_mix(pal["accent"], BG, 0.12), outline=accent, width=2)
        d.ellipse((cx - r * 0.25, base - r * 0.05, cx + r * 0.25, base + r * 0.05),
                  fill=_mix(pal["accent"], BG, 0.34))
        _candle(d, cx + r * 0.02, base + r * 0.02, r * 1.02, r * 0.19, "#FFF6E5", "#F2C14E",
                "#F7D9A0", back)


def _dish(d, cx, base, r, code, pal, accent):
    """Центральное блюдо/предмет сцены по коду категории (общий декор стиля остаётся снаружи)."""
    if code == "закуска":
        _appetizer(d, cx - r * 0.10, base, r, pal, accent)
    elif code == "салат":
        _bowl(d, cx, base - r * 0.34, r * 0.60, pal)
        _tomato(d, cx - r * 0.46, base - r * 0.30, r * 0.12, pal["accent"])
        _cucumber(d, cx + r * 0.46, base - r * 0.28, r * 0.26, r * 0.07, math.radians(-18),
                  "#6E9A4E", "#4F7A3A")
        _herb(d, cx + r * 0.06, base - r * 0.42, r * 0.32, math.radians(-78), pal["accent"])
    elif code == "горячее":
        _pot(d, cx - r * 0.06, base, r, pal)
    elif code == "рыба":
        _plate(d, cx - r * 0.14, base, r, pal, 0.90)
        _fish(d, cx - r * 0.10, base, r, pal)
    elif code == "гарнир":
        _garnish(d, cx - r * 0.04, base, r, pal)
    elif code == "десерт":
        _cake(d, cx - r * 0.04, base, r, pal)
    elif code == "напиток":
        _drink(d, cx - r * 0.04, base, r, pal, accent)
    elif code == "суп":
        _bowl(d, cx, base - r * 0.36, r * 0.64, pal)
        _spoon(d, cx + r * 0.52, base - r * 0.32, r * 0.58, math.radians(-68), "#C9882A")
        d.rounded_rectangle((cx - r * 1.00, base - r * 0.22, cx - r * 0.50, base + r * 0.02), radius=10,
                            fill="#E0B57A", outline="#B98C63", width=3)
        d.line([(cx - r * 0.94, base - r * 0.10), (cx - r * 0.56, base - r * 0.10)], fill="#C9882A", width=3)
        _herb(d, cx - r * 0.74, base - r * 0.26, r * 0.30, math.radians(-78), pal["accent"])
    elif code == "овощи":
        _plate(d, cx, base, r, pal, 0.94)
        _tomato(d, cx - r * 0.34, base - r * 0.16, r * 0.22, pal["accent"])
        _cucumber(d, cx + r * 0.10, base - r * 0.10, r * 0.66, r * 0.12, math.radians(-12),
                  "#6E9A4E", "#4F7A3A")
        _tomato(d, cx + r * 0.44, base - r * 0.04, r * 0.15, pal["accent"])
        _herb(d, cx - r * 0.08, base - r * 0.24, r * 0.38, math.radians(-74), pal["accent"])
        _leaf(d, cx - r * 0.60, base - r * 0.20, r * 0.32, r * 0.09, math.radians(22), "#6E9A4E")
    elif code == "крупы":
        _bowl(d, cx, base - r * 0.36, r * 0.60, pal)
        _spoon(d, cx - r * 0.48, base - r * 0.34, r * 0.56, math.radians(-112), "#C9882A")
        for dx, dy, color in ((-0.26, -0.44, "#B84F72"), (-0.06, -0.50, "#D64545"), (0.18, -0.44, "#B84F72")):
            _berry(d, cx + r * dx, base + r * dy, r * 0.06, color)
        d.rounded_rectangle((cx - r * 0.10, base - r * 0.54, cx + r * 0.10, base - r * 0.48), radius=4, fill="#FFF3C4")
    elif code == "фрукты":
        _plate(d, cx, base, r, pal, 0.94)
        _apple(d, cx - r * 0.34, base - r * 0.22, r * 0.24, "#C94C4C", "#8E2F2F", pal["accent"])
        _mandarin(d, cx + r * 0.24, base - r * 0.20, r * 0.20, "#E08A3C", pal["accent"])
        _apple(d, cx + r * 0.44, base - r * 0.02, r * 0.14, "#D9822B", "#8E5A2F", pal["accent"])
        for dx in (-0.58, -0.46, 0.02):
            _berry(d, cx + r * dx, base - r * 0.04, r * 0.07, "#B84F72")
        _leaf(d, cx + r * 0.02, base - r * 0.56, r * 0.34, r * 0.085, math.radians(-40), pal["accent"])
    elif code == "мясо":
        _plate(d, cx, base, r, pal, 0.92)
        d.ellipse((cx - r * 0.42, base - r * 0.42, cx + r * 0.38, base - r * 0.02), fill="#8E4B3A",
                  outline="#5E2F24", width=4)
        d.ellipse((cx - r * 0.32, base - r * 0.34, cx + r * 0.26, base - r * 0.10), fill="#A85A46")
        for k in (-0.22, -0.02, 0.18):
            d.line([(cx + r * k - r * 0.10, base - r * 0.38), (cx + r * k + r * 0.14, base - r * 0.08)],
                   fill="#5E2F24", width=4)
        _tomato(d, cx + r * 0.52, base - r * 0.02, r * 0.15, pal["accent"])
        _herb(d, cx - r * 0.32, base - r * 0.44, r * 0.34, math.radians(-58), pal["accent"])
    elif code == "пирог":
        _plate(d, cx, base, r, pal, 0.95)
        d.ellipse((cx - r * 0.44, base - r * 0.46, cx + r * 0.44, base - r * 0.02), fill="#E0B57A",
                  outline="#B98C63", width=4)
        d.ellipse((cx - r * 0.34, base - r * 0.38, cx + r * 0.34, base - r * 0.10), fill="#C98E4C")
        for k in (-0.20, 0.0, 0.20):
            d.line([(cx + r * k, base - r * 0.38), (cx + r * k * 0.35, base - r * 0.10)], fill="#E8B04B", width=5)
            d.line([(cx - r * 0.28, base - r * 0.24 + r * k * 0.30), (cx + r * 0.28, base - r * 0.24 - r * k * 0.30)],
                   fill="#E8B04B", width=5)
        _berry(d, cx, base - r * 0.50, r * 0.08, "#B84F72")
    elif code == "выпечка":
        _plate(d, cx, base, r, pal, 0.95)
        for dx, dy, ang, color in ((-0.34, -0.14, -22, "#E0B57A"), (0.10, -0.22, 8, "#D9A05B"),
                                   (0.38, -0.04, 24, "#E8B04B")):
            x, y = cx + r * dx, base + r * dy
            d.ellipse((x - r * 0.25, y - r * 0.16, x + r * 0.25, y + r * 0.16), fill=color,
                      outline="#B98C63", width=3)
            for t in (-0.12, 0.0, 0.12):
                d.line([(x + r * t, y - r * 0.12), (x + r * t - r * 0.04, y + r * 0.12)], fill="#B98C63", width=2)
        _berry(d, cx - r * 0.12, base - r * 0.36, r * 0.065, "#B84F72")
        _herb(d, cx + r * 0.46, base - r * 0.30, r * 0.24, math.radians(-68), pal["accent"])
    elif code == "блины":
        _plate(d, cx, base, r, pal, 0.96)
        _pancakes(d, cx, base - r * 0.50, r * 0.62, "#E8B04B", "#FFF3C4")
        _berry(d, cx + r * 0.34, base - r * 0.06, r * 0.07, "#B84F72")
        _herb(d, cx - r * 0.40, base - r * 0.22, r * 0.28, math.radians(-70), pal["accent"])
    elif code == "оладьи":
        _plate(d, cx, base, r, pal, 0.95)
        for dx, dy, rr in ((-0.34, -0.12, 0.22), (0.06, -0.18, 0.24), (0.38, -0.02, 0.18)):
            x, y = cx + r * dx, base + r * dy
            d.ellipse((x - r * rr, y - r * rr * 0.62, x + r * rr, y + r * rr * 0.62), fill="#E8B04B",
                      outline="#C9882A", width=3)
            d.ellipse((x - r * rr * 0.45, y - r * rr * 0.34, x + r * rr * 0.10, y + r * rr * 0.02), fill="#F6D58A")
        d.ellipse((cx - r * 0.16, base - r * 0.46, cx + r * 0.04, base - r * 0.28), fill="#FFFDF5",
                  outline="#EADCC8", width=2)
        _berry(d, cx + r * 0.16, base - r * 0.44, r * 0.065, "#B84F72")
    elif code == "сырники":
        _plate(d, cx, base, r, pal, 0.95)
        for dx, dy, rr in ((-0.34, -0.12, 0.22), (0.06, -0.18, 0.24), (0.38, -0.02, 0.20)):
            x, y = cx + r * dx, base + r * dy
            d.ellipse((x - r * rr, y - r * rr * 0.62, x + r * rr, y + r * rr * 0.62), fill="#F2D79A",
                      outline="#D9A05B", width=3)
            d.ellipse((x - r * rr * 0.55, y - r * rr * 0.34, x + r * rr * 0.22, y + r * rr * 0.02), fill="#FFF3D6")
        d.ellipse((cx - r * 0.12, base - r * 0.48, cx + r * 0.10, base - r * 0.32), fill="#FFFDF5",
                  outline="#EADCC8", width=2)
        _berry(d, cx + r * 0.22, base - r * 0.46, r * 0.06, "#B84F72")
    elif code == "начинки":
        _plate(d, cx, base, r, pal, 0.96)
        for dx, dy, fill in ((-0.38, -0.14, "#FFF6E5"), (0.02, -0.26, "#B84F72"), (0.38, -0.10, "#C9882A")):
            x, y = cx + r * dx, base + r * dy
            d.ellipse((x - r * 0.24, y - r * 0.14, x + r * 0.24, y + r * 0.14), fill="#EADCC8",
                      outline="#B98C63", width=3)
            d.ellipse((x - r * 0.18, y - r * 0.10, x + r * 0.18, y + r * 0.06), fill=fill)
        for dx in (-0.14, 0.0, 0.14):
            d.ellipse((cx + r * dx + r * 0.30, base - r * 0.52, cx + r * dx + r * 0.36, base - r * 0.46),
                      fill="#8E5A2F")
        _herb(d, cx - r * 0.48, base - r * 0.38, r * 0.30, math.radians(-62), pal["accent"])
    elif code == "кулич":
        _plate(d, cx, base, r, pal, 0.92)
        _kulich(d, cx, base - r * 0.06, r * 0.66, r * 0.98, "#D9A05B", "#FFF6E5", accent)
        _berry(d, cx + r * 0.44, base - r * 0.06, r * 0.075, "#B84F72")
        _berry(d, cx - r * 0.44, base - r * 0.06, r * 0.065, "#D64545")
    elif code == "пасха":
        _plate(d, cx, base, r, pal, 0.92)
        d.polygon([(cx - r * 0.34, base - r * 0.04), (cx + r * 0.34, base - r * 0.04),
                   (cx + r * 0.20, base - r * 0.84), (cx - r * 0.20, base - r * 0.84)],
                  fill="#FFF6E5", outline="#D9C7A8", width=4)
        d.ellipse((cx - r * 0.22, base - r * 0.96, cx + r * 0.22, base - r * 0.70), fill="#FFFFFF",
                  outline="#EADCC8", width=3)
        for dx in (-0.12, 0.02, 0.15):
            _berry(d, cx + r * dx, base - r * 0.46, r * 0.055, "#B84F72")
        d.line([(cx - r * 0.22, base - r * 0.28), (cx + r * 0.22, base - r * 0.28)], fill="#D9A05B", width=4)
        _herb(d, cx + r * 0.42, base - r * 0.36, r * 0.28, math.radians(-72), pal["accent"])
    elif code == "крашенки":
        _plate(d, cx, base, r, pal, 0.96)
        for dx, color, dark in ((-0.36, "#B84F72", "#8E3A57"), (0.0, "#6E9A4E", "#4F7A3A"),
                                (0.36, "#D9822B", "#8E5A2F"), (-0.17, "#7A5A9A", "#5C4078"),
                                (0.19, "#C94C4C", "#8E2F2F")):
            _egg(d, cx + r * dx, base - r * 0.22, r * 0.16, r * 0.22, color, "#FFF6E5", dark)
        _herb(d, cx - r * 0.52, base - r * 0.34, r * 0.30, math.radians(-74), pal["accent"])
    elif code == "гриль":
        _grill(d, cx, base - r * 0.20, r * 1.04, r * 0.50, "#3B4942", accent)
        _skewer(d, cx, base - r * 0.56, r * 1.20, "#C96B4A", pal["accent"], "#F2C14E")
        _smoke(d, cx - r * 0.24, base - r * 0.74, r * 0.42, _mix(pal["accent"], BG, 0.45))
        _herb(d, cx + r * 0.46, base - r * 0.16, r * 0.26, math.radians(-64), pal["accent"])
    elif code == "завтрак":
        _plate(d, cx, base, r, pal, 0.95)
        d.rounded_rectangle((cx - r * 0.50, base - r * 0.30, cx - r * 0.02, base + r * 0.02), radius=12,
                            fill="#E0B57A", outline="#B98C63", width=3)
        d.rounded_rectangle((cx - r * 0.42, base - r * 0.24, cx - r * 0.10, base - r * 0.04), radius=8,
                            fill="#F6D58A")
        d.ellipse((cx + r * 0.04, base - r * 0.38, cx + r * 0.68, base - r * 0.02), fill="#FFFDF5",
                  outline="#EADCC8", width=3)
        d.ellipse((cx + r * 0.26, base - r * 0.30, cx + r * 0.48, base - r * 0.12), fill="#F2C14E")
        _tomato(d, cx + r * 0.56, base - r * 0.02, r * 0.13, pal["accent"])
        _herb(d, cx - r * 0.10, base - r * 0.40, r * 0.28, math.radians(-68), pal["accent"])
    elif code == "обед":
        _plate(d, cx, base, r, pal, 0.95)
        d.ellipse((cx - r * 0.48, base - r * 0.36, cx - r * 0.02, base - r * 0.02), fill="#E8C98A",
                  outline="#C9882A", width=3)
        d.ellipse((cx + r * 0.02, base - r * 0.42, cx + r * 0.48, base - r * 0.06), fill="#8E4B3A",
                  outline="#5E2F24", width=3)
        d.ellipse((cx + r * 0.10, base - r * 0.34, cx + r * 0.34, base - r * 0.18), fill="#A85A46")
        for k in (-0.16, 0.0, 0.16):
            _berry(d, cx - r * 0.26 + r * k, base - r * 0.18, r * 0.04, "#B84F72")
        _tomato(d, cx + r * 0.52, base - r * 0.02, r * 0.14, pal["accent"])
        _herb(d, cx - r * 0.02, base - r * 0.46, r * 0.30, math.radians(-58), pal["accent"])
    elif code == "ужин":
        _plate(d, cx, base, r, pal, 0.95)
        for dx, dy, rr, color, dark in ((-0.34, -0.18, 0.20, "#E08A3C", "#A8542B"),
                                        (0.04, -0.22, 0.22, "#E8C98A", "#C9882A"),
                                        (0.36, -0.08, 0.18, "#6E9A4E", "#4F7A3A"),
                                        (-0.02, -0.02, 0.17, "#D64545", "#8E2F2F")):
            d.rounded_rectangle((cx + r * dx - r * rr, base + r * dy - r * rr * 0.55,
                                 cx + r * dx + r * rr, base + r * dy + r * rr * 0.55),
                                radius=10, fill=color, outline=dark, width=3)
        _herb(d, cx + r * 0.06, base - r * 0.48, r * 0.32, math.radians(-78), pal["accent"])
    elif code == "перекус":
        _plate(d, cx, base, r, pal, 0.95)
        d.polygon([(cx - r * 0.54, base - r * 0.08), (cx - r * 0.14, base - r * 0.44),
                   (cx - r * 0.04, base - r * 0.04)], fill="#F2C14E", outline="#D79A2B")
        for dx, dy in ((-0.38, -0.22), (-0.22, -0.30), (-0.24, -0.12)):
            d.ellipse((cx + r * dx - r * 0.04, base + r * dy - r * 0.04,
                       cx + r * dx + r * 0.04, base + r * dy + r * 0.04), fill="#D79A2B")
        for dx, dy in ((0.06, -0.10), (0.20, -0.18), (0.28, -0.04), (0.12, -0.02)):
            d.ellipse((cx + r * dx - r * 0.055, base + r * dy - r * 0.045,
                       cx + r * dx + r * 0.055, base + r * dy + r * 0.045), fill="#B07A45",
                      outline="#8A5A2E", width=2)
        _apple(d, cx + r * 0.10, base - r * 0.34, r * 0.15, "#C94C4C", "#8E2F2F", pal["accent"])
        _herb(d, cx + r * 0.48, base - r * 0.22, r * 0.26, math.radians(-70), pal["accent"])
    elif code == "полезное":
        _bowl(d, cx, base - r * 0.36, r * 0.62, pal)
        _egg(d, cx + r * 0.34, base - r * 0.44, r * 0.15, r * 0.18, "#FFFDF5", "#FFF6E5", "#EADCC8")
        d.ellipse((cx + r * 0.30, base - r * 0.44, cx + r * 0.38, base - r * 0.36), fill="#F2C14E")
        _leaf(d, cx - r * 0.28, base - r * 0.50, r * 0.28, r * 0.09, math.radians(30), "#6E9A4E")
        _berry(d, cx - r * 0.06, base - r * 0.50, r * 0.06, "#D64545")
    elif code == "забег":
        _bowl(d, cx + r * 0.24, base - r * 0.44, r * 0.46, pal)
        d.rounded_rectangle((cx - r * 0.56, base - r * 0.80, cx - r * 0.30, base - r * 0.02), radius=12,
                            fill="#BFE3F2", outline="#5C93A8", width=3)
        d.rounded_rectangle((cx - r * 0.52, base - r * 1.00, cx - r * 0.34, base - r * 0.78), radius=6,
                            fill="#5C93A8")
        d.arc((cx - r * 0.24, base - r * 0.48, cx + r * 0.56, base + r * 0.10), 200, 340,
              fill="#F2C14E", width=24)
        _berry(d, cx + r * 0.28, base - r * 0.52, r * 0.06, "#B84F72")
        _leaf(d, cx + r * 0.50, base - r * 0.28, r * 0.28, r * 0.08, math.radians(-30), pal["accent"])
    elif code == "масса":
        _plate(d, cx, base, r, pal, 0.95)
        _egg(d, cx - r * 0.34, base - r * 0.22, r * 0.16, r * 0.21, "#F2D79A", "#FFFFFF", "#C9882A")
        _egg(d, cx - r * 0.02, base - r * 0.26, r * 0.15, r * 0.20, "#F2D79A", "#FFFFFF", "#C9882A")
        d.ellipse((cx + r * 0.14, base - r * 0.38, cx + r * 0.62, base - r * 0.06), fill="#8E4B3A",
                  outline="#5E2F24", width=3)
        d.ellipse((cx + r * 0.24, base - r * 0.30, cx + r * 0.48, base - r * 0.16), fill="#A85A46")
        _tomato(d, cx + r * 0.48, base - r * 0.02, r * 0.15, pal["accent"])
        _herb(d, cx - r * 0.20, base - r * 0.46, r * 0.30, math.radians(-64), pal["accent"])
    elif code == "баланс":
        _plate(d, cx, base, r, pal, 0.95)
        box = (cx - r * 0.46, base - r * 0.50, cx + r * 0.46, base + r * 0.02)
        d.pieslice(box, 180, 300, fill="#E8C98A", outline="#C9882A", width=2)
        d.pieslice(box, 300, 60, fill="#6E9A4E", outline="#4F7A3A", width=2)
        d.pieslice(box, 60, 180, fill="#C96B4A", outline="#8E4B3A", width=2)
        d.ellipse((cx - r * 0.10, base - r * 0.34, cx + r * 0.10, base - r * 0.16), fill="#FFFCF7",
                  outline="#EADCC8", width=2)
        _herb(d, cx + r * 0.46, base - r * 0.40, r * 0.26, math.radians(-70), pal["accent"])
    elif code == "аюрведа":
        _plate(d, cx, base, r, pal, 0.95)
        for dx, dy, color in ((-0.36, -0.12, "#E8A33A"), (0.02, -0.24, "#C94C4C"), (0.36, -0.06, "#8E4B3A")):
            x, y = cx + r * dx, base + r * dy
            d.ellipse((x - r * 0.22, y - r * 0.13, x + r * 0.22, y + r * 0.13), fill="#EADCC8",
                      outline="#B98C63", width=3)
            d.ellipse((x - r * 0.15, y - r * 0.08, x + r * 0.15, y + r * 0.05), fill=color)
        _candle(d, cx + r * 0.72, base - r * 0.02, r * 0.54, r * 0.15, "#FFF6E5", "#F2C14E", "#F7D9A0",
                _mix(pal["circle"], BG, 0.78))
        _herb(d, cx - r * 0.48, base - r * 0.34, r * 0.26, math.radians(-70), pal["accent"])
    elif code == "возможности":
        _plate(d, cx, base, r, pal, 0.92)
        _capsule(d, cx, base - r * 0.58, r * 0.96, r * 0.17, 0, "#D9A05B", "#B98C63")
        for dx in (-0.57, 0.57):
            _capsule(d, cx + r * dx, base - r * 0.58, r * 0.18, r * 0.10, 0, "#B98C63", "#8A5A2E")
        d.rounded_rectangle((cx - r * 0.42, base - r * 0.30, cx - r * 0.12, base - r * 0.02), radius=8,
                            fill="#EADCC8", outline="#B98C63", width=3)
        d.rounded_rectangle((cx - r * 0.42, base - r * 0.44, cx - r * 0.12, base - r * 0.30), radius=5,
                            fill="#C96B4A")
        _spoon(d, cx + r * 0.36, base - r * 0.32, r * 0.52, math.radians(-62), "#C9882A")
        _herb(d, cx + r * 0.06, base - r * 0.30, r * 0.28, math.radians(-72), pal["accent"])
    elif code == "сочиво":
        _bowl(d, cx, base - r * 0.36, r * 0.62, pal)
        _spoon(d, cx + r * 0.50, base - r * 0.34, r * 0.54, math.radians(-64), "#B9824F")
        for dx, dy, col in ((-0.26, -0.46, "#E7C88C"), (-0.06, -0.52, "#C99A5E"),
                            (0.18, -0.46, "#D98A3C"), (0.34, -0.38, "#E0BD7A")):
            d.ellipse((cx + r * dx - r * 0.07, base + r * dy - r * 0.05,
                       cx + r * dx + r * 0.07, base + r * dy + r * 0.05), fill=col, outline="#A95F22", width=2)
    elif code == "кутья":
        _bowl(d, cx, base - r * 0.36, r * 0.62, pal)
        for dx, dy, col in ((-0.24, -0.46, "#D9B36F"), (0.0, -0.52, "#B98B4E"),
                            (0.22, -0.44, "#E7C88C"), (0.08, -0.36, "#5D3A57")):
            d.ellipse((cx + r * dx - r * 0.07, base + r * dy - r * 0.05,
                       cx + r * dx + r * 0.07, base + r * dy + r * 0.05), fill=col, outline="#6B4A2A", width=2)
    elif code == "щи":
        _bowl(d, cx, base - r * 0.36, r * 0.62, pal)
        _spoon(d, cx - r * 0.52, base - r * 0.34, r * 0.56, math.radians(-112), "#C9882A")
        _egg(d, cx + r * 0.28, base - r * 0.48, r * 0.15, r * 0.18, "#FFFDF5", "#FFF6E5", "#EADCC8")
        d.ellipse((cx + r * 0.24, base - r * 0.48, cx + r * 0.32, base - r * 0.40), fill="#F2C14E")
        _herb(d, cx - r * 0.16, base - r * 0.50, r * 0.28, math.radians(-72), "#4F7A3A")
    elif code == "ягодный пирог":
        _plate(d, cx, base, r, pal, 0.94)
        d.ellipse((cx - r * 0.46, base - r * 0.48, cx + r * 0.46, base - r * 0.02), fill="#E0B57A",
                  outline="#B98C63", width=4)
        d.ellipse((cx - r * 0.36, base - r * 0.40, cx + r * 0.36, base - r * 0.10), fill="#B84F72")
        for dx in (-0.20, 0.0, 0.20):
            _berry(d, cx + r * dx, base - r * 0.26, r * 0.07, "#D64545")
        _leaf(d, cx, base - r * 0.48, r * 0.30, r * 0.08, math.radians(-30), "#4F7A3A")
    elif code == "осенний пирог":
        _plate(d, cx, base, r, pal, 0.94)
        d.ellipse((cx - r * 0.46, base - r * 0.48, cx + r * 0.46, base - r * 0.02), fill="#D9A05B",
                  outline="#9B6B34", width=4)
        d.ellipse((cx - r * 0.36, base - r * 0.40, cx + r * 0.36, base - r * 0.10), fill="#E8B04B")
        for k in (-0.22, 0.0, 0.22):
            d.line([(cx + r * k, base - r * 0.40), (cx + r * k * 0.35, base - r * 0.10)], fill="#C98E4C", width=5)
        _apple(d, cx - r * 0.54, base - r * 0.12, r * 0.13, "#C94C4C", "#8E2F2F", pal["accent"])
        _leaf(d, cx + r * 0.36, base - r * 0.52, r * 0.28, r * 0.08, math.radians(-40), "#C96B4A")
    else:
        _bowl(d, cx, base - r * 0.36, r * 0.62, pal)


def _accents(d, cx, cy, r, style, pal, accent_ink):
    """Мелкий сезонный декор вокруг сцены: снежинки, лепестки, искры."""
    faint = _mix(pal["accent"], BG, 0.18)
    if style in ("winter", "newyear"):
        for dx, dy, sz in ((-1.10, -0.62, 0.075), (0.94, -0.92, 0.060),
                           (1.16, 0.18, 0.055), (-0.82, 0.82, 0.050)):
            _snowflake(d, cx + r * dx, cy + r * dy, r * sz, faint, width=3)
        if style == "newyear":
            for dx, dy, sz in ((-0.95, 0.12, 0.045), (0.72, -0.55, 0.034)):
                _star(d, cx + r * dx, cy + r * dy, r * sz, accent_ink)
    elif style in ("spring", "mar8"):
        for dx, dy, sz in ((-1.05, -0.55, 0.05), (1.05, -0.35, 0.045), (-0.72, 0.78, 0.04)):
            _leaf(d, cx + r * dx, cy + r * dy, r * 0.24, r * 0.06,
                  math.radians(-40 if dx < 0 else -140), faint)
        if style == "mar8":
            for dx, dy, sz in ((0.92, 0.55, 0.07), (-0.92, -0.18, 0.055)):
                _heart(d, cx + r * dx, cy + r * dy, r * sz, _mix("#D06A92", BG, 0.25))
    elif style == "summer":
        for dx, dy, sz in ((-1.02, 0.62, 0.055), (1.05, -0.62, 0.045), (0.78, 0.78, 0.035)):
            _leaf(d, cx + r * dx, cy + r * dy, r * 0.24, r * 0.06,
                  math.radians(-40 if dx < 0 else -140), faint)
        for dx, dy, sz in ((-0.85, -0.72, 0.035), (1.14, 0.12, 0.03)):
            d.ellipse((cx + r * dx - r * sz, cy + r * dy - r * sz,
                       cx + r * dx + r * sz, cy + r * dy + r * sz), fill=faint)
    elif style == "autumn":
        for dx, dy, ang in ((-1.05, -0.52, 35), (1.08, -0.25, 145), (0.86, 0.72, -25), (-0.78, 0.62, 215)):
            _leaf(d, cx + r * dx, cy + r * dy, r * 0.30, r * 0.085, math.radians(ang), faint)
    elif style == "maslenitsa":
        for dx, dy, sz in ((-1.02, -0.42, 0.04), (1.10, -0.30, 0.035), (0.92, 0.68, 0.03)):
            d.ellipse((cx + r * dx - r * sz, cy + r * dy - r * sz,
                       cx + r * dx + r * sz, cy + r * dy + r * sz), fill=faint)
    elif style == "easter":
        for dx, dy, sz in ((-1.04, 0.42, 0.03), (1.08, -0.42, 0.03), (0.72, 0.78, 0.025)):
            d.ellipse((cx + r * dx - r * sz, cy + r * dy - r * sz,
                       cx + r * dx + r * sz, cy + r * dy + r * sz), fill=accent_ink)
    elif style == "may":
        _smoke(d, cx - r * 0.35, cy - r * 0.30, r * 0.50, _mix(pal["accent"], BG, 0.50))
        for dx, dy, ang in ((-1.02, 0.50, -40), (1.08, -0.42, -140)):
            _leaf(d, cx + r * dx, cy + r * dy, r * 0.30, r * 0.075, math.radians(ang), faint)


def _wash(d, w, h, pal, fill):
    """Свободная цветная «заливка» справа с волнистой кромкой — не круг и не рамка."""
    x0, pts = w * 0.585, []
    for y in range(-24, h + 25, 14):
        pts.append((x0 + math.sin(y / 92.0) * 15 + math.sin(y / 41.0) * 5, y))
    d.polygon(pts + [(w + 4, h + 30), (w + 4, -30)], fill=fill)
    d.line(pts, fill=_mix(pal["accent"], BG, 0.55), width=2, joint="curve")


def _scene(d, w, h, cx, cy, r, style, pal, variant: str = ""):
    """Открытая сезонная сцена: предметы стоят на столе и выходят за цветную заливку.

    variant — код раздела или ярлык блюда (салат, суп, завтрак…): у каждого стиля
    своя сезонная/праздничная основа, а центральный герой меняется по категории.
    """
    back = _mix(pal["circle"], BG, 0.78)
    _wash(d, w, h, pal, back)

    accent = _readable(pal["accent"])
    board_y = cy + r * 0.62
    _board(d, cx, board_y, r, pal)
    base = board_y - r * 0.04
    code = dish_code(variant)

    if style == "default":
        if code:
            _dish(d, cx, base, r, code, pal, accent)
        else:
            _bowl(d, cx, cy - r * 0.04, r, pal)
            _tomato(d, cx - r * 0.86, base - r * 0.02, r * 0.17, pal["accent"])
            _tomato(d, cx + r * 0.92, base - r * 0.06, r * 0.12, pal["accent"])
            _herb(d, cx - r * 0.54, base + r * 0.02, r * 0.24, math.radians(-72), pal["accent"])
    elif style == "winter":
        _pine(d, cx - r * 1.02, cy - r * 0.72, r * 0.82, math.radians(38), accent)
        _pine(d, cx + r * 1.02, cy - r * 0.58, r * 0.66, math.radians(142), accent)
        if code:
            _dish(d, cx, base, r, code, pal, accent)
        else:
            _mug(d, cx, cy + r * 0.58, r * 0.90, r * 0.82, "#FFFDF9", "#7A4B2A", accent,
                 _mix(pal["accent"], BG, 0.45))
            for dx in (-0.17, 0.01, 0.19):
                d.rounded_rectangle((cx + r * dx - r * 0.060, cy - r * 0.30,
                                     cx + r * dx + r * 0.060, cy - r * 0.23), radius=6,
                                    fill="#FFF9EF", outline="#EADCC8", width=1)
            _cinnamon(d, cx - r * 0.62, base - r * 0.02, r * 0.40, math.radians(-10), "#B07A45", "#8A5A2E")
            _cookie(d, cx + r * 0.58, base - r * 0.08, r * 0.13, "#D9A05B", "#8A5A2E")
    elif style == "newyear":
        _pine(d, cx - r * 1.04, cy - r * 0.86, r * 0.94, math.radians(36), accent)
        _pine(d, cx + r * 1.02, cy - r * 0.80, r * 0.86, math.radians(144), accent)
        _gift(d, cx + r * 0.76, base, r * 0.42, r * 0.40, "#B84F5C", "#F2C14E")
        old = _newyear_variant(variant)
        if old or code:
            _mandarin(d, cx - r * 0.98, base - r * 0.02, r * 0.15, "#E08A3C", pal["accent"])
        else:
            _mandarin(d, cx - r * 0.82, base - r * 0.10, r * 0.17, "#E08A3C", pal["accent"])
            _mandarin(d, cx - r * 0.55, base + r * 0.02, r * 0.13, "#E8963F", pal["accent"])
        if old:
            _newyear_dish(d, cx, base, r, old, pal, accent, back)
        elif code:
            _dish(d, cx, base, r, code, pal, accent)
        else:
            _newyear_dish(d, cx, base, r, "", pal, accent, back)
    elif style in ("spring", "mar8"):
        flowers = (("#E08AA6", -0.20, 0.92), ("#D9822B", 0.16, 1.04), ("#B84F72", -0.02, 0.74))
        if style == "mar8":
            flowers = (("#D06A92", -0.24, 1.00), ("#E08AA6", 0.0, 1.08), ("#F2C14E", 0.24, 0.94))
        if code:
            vx = cx - r * 1.02
            _vase(d, vx, base + r * 0.02, r * 0.40, r * 0.48, "#F5EFE4", accent)
            for color, dx, h in flowers:
                _tulip(d, vx + r * dx * 0.62, base - r * 0.42, r * h * 0.76, color, pal["accent"])
            _herb(d, vx - r * 0.24, base - r * 0.44, r * 0.34, math.radians(-108), pal["accent"])
            _herb(d, vx + r * 0.24, base - r * 0.44, r * 0.30, math.radians(-72), pal["accent"])
            _dish(d, cx + r * 0.12, base, r * 0.94, code, pal, accent)
        else:
            _vase(d, cx, base + r * 0.02, r * 0.56, r * 0.60, "#F5EFE4", accent)
            for color, dx, h in flowers:
                _tulip(d, cx + r * dx, base - r * 0.50, r * h, color, pal["accent"])
            _herb(d, cx - r * 0.38, base - r * 0.54, r * 0.44, math.radians(-108), pal["accent"])
            _herb(d, cx + r * 0.38, base - r * 0.54, r * 0.40, math.radians(-72), pal["accent"])
    elif style == "summer":
        _sun(d, cx + r * 0.76, cy - r * 0.78, r * 0.20, "#F2C14E")
        if code:
            _dish(d, cx, base, r, code, pal, accent)
            _lemon(d, cx - r * 0.86, base - r * 0.08, r * 0.19, "#F2C14E")
            _herb(d, cx + r * 0.66, base - r * 0.10, r * 0.28, math.radians(-105), pal["accent"])
        else:
            _glass(d, cx - r * 0.10, base + r * 0.02, r * 0.54, r * 1.02, "#F0B94B", accent, "#D9EDF5")
            _lemon(d, cx - r * 0.82, base - r * 0.08, r * 0.24, "#F2C14E")
            for dx, dy in ((0.62, -0.02), (0.78, 0.02), (0.70, 0.10)):
                _berry(d, cx + r * dx, base + r * dy, r * 0.075, "#B84F72")
            _herb(d, cx + r * 0.58, base - r * 0.12, r * 0.30, math.radians(-105), pal["accent"])
    elif style == "autumn":
        if code:
            _dish(d, cx, base, r, code, pal, accent)
        else:
            _pumpkin(d, cx, cy + r * 0.10, r * 0.50, "#E08A3C", "#A8542B", pal["accent"])
        _apple(d, cx - r * 0.76, base - r * 0.14, r * 0.20, "#C94C4C", "#8E2F2F", pal["accent"])
        _apple(d, cx + r * 0.64, base - r * 0.10, r * 0.17, "#D9822B", "#8E5A2F", pal["accent"])
        _leaf(d, cx - r * 0.92, cy - r * 0.58, r * 0.34, r * 0.09, math.radians(35), "#C96B4A")
        _leaf(d, cx + r * 0.92, cy - r * 0.46, r * 0.30, r * 0.08, math.radians(150), "#D9822B")
    elif style == "maslenitsa":
        _sun(d, cx, cy - r * 0.68, r * 0.27, "#F2C14E")
        if code:
            _dish(d, cx, base, r, code, pal, accent)
        else:
            _pancakes(d, cx, cy + r * 0.10, r * 0.70, "#E8B04B", "#FFF3C4")
    elif style == "easter":
        _willow(d, cx + r * 0.90, cy - r * 0.66, r * 0.82, math.radians(118), "#8A6A4A", "#D9C7A8")
        if code:
            _dish(d, cx, base, r, code, pal, accent)
        else:
            _kulich(d, cx - r * 0.10, base + r * 0.02, r * 0.58, r * 0.90, "#D9A05B", "#FFF6E5", accent)
            _egg(d, cx - r * 0.76, base - r * 0.10, r * 0.18, r * 0.24, "#B84F72", "#F7D9E3", "#8E3A57")
            _egg(d, cx + r * 0.58, base - r * 0.06, r * 0.17, r * 0.23, "#6E9A4E", "#E3F0DC", "#4F7A3A")
    elif style == "may":
        _sun(d, cx + r * 0.74, cy - r * 0.70, r * 0.18, "#F2C14E")
        if code:
            _dish(d, cx, base, r, code, pal, accent)
        else:
            _skewer(d, cx, base - r * 0.17, r * 1.12, "#C96B4A", pal["accent"])
        _lemon(d, cx - r * 0.84, base - r * 0.10, r * 0.17, "#F2C14E")
        for dx, dy in ((0.55, -0.02), (0.70, 0.04)):
            _berry(d, cx + r * dx, base + r * dy, r * 0.06, "#B84F72")
        _herb(d, cx + r * 0.78, base - r * 0.18, r * 0.26, math.radians(-110), pal["accent"])
        _leaf(d, cx - r * 0.92, cy - r * 0.50, r * 0.32, r * 0.085, math.radians(35), pal["accent"])
        _leaf(d, cx + r * 0.92, cy - r * 0.38, r * 0.28, r * 0.075, math.radians(150), pal["accent"])
    else:
        if code:
            _dish(d, cx, base, r, code, pal, accent)
        else:
            _bowl(d, cx, cy - r * 0.04, r, pal)

    _accents(d, cx, cy, r, style, pal, accent)


def _header(draw, title, subtitle, badge, w, h, pal, valign="center"):
    """Значок, заголовок и подзаголовок слева. -> нижняя граница текста."""
    left, max_w = 84, 496
    if badge and badge.strip().casefold() == (title or "").strip().casefold():
        badge = ""  # ярлык не должен повторять заголовок
    badge_size = 23 if h >= 680 else 21
    badge_h = 0
    if badge:
        badge_h = badge_size + 20 + 26

    sizes = (68, 62, 56, 50, 46) if h >= 840 else (64, 58, 52, 46, 42) if h >= 700 else (58, 52, 46, 42)
    fsize, lines = _fit(draw, title, max_w, sizes, 3)
    title_h = len(lines) * int(fsize * 1.14)
    sub_font = _font(29 if h >= 700 else 26)
    sub_line = 38 if h >= 700 else 33
    sub_lines = _wrap(draw, subtitle, sub_font, max_w)[:3] if subtitle else []
    sub_h = (12 + len(sub_lines) * sub_line) if sub_lines else 0
    total = badge_h + title_h + sub_h + 34

    if valign == "center":
        y = max(46, (h - total) // 2 + 6)
    else:
        y = 42 if h >= 700 else 38

    if badge:
        _badge_at(draw, left, y, badge, badge_size, max_w, pal)
        y += badge_h

    font = _font(fsize, True, serif=True)
    for ln in lines:
        draw.text((left, y), ln, font=font, fill=INK)
        y += int(fsize * 1.14)

    if sub_lines:
        y += 8
        for ln in sub_lines:
            draw.text((left, y), ln, font=sub_font, fill=MUTED)
            y += sub_line

    y += 14
    rule_w = 132
    rule_color = _mix(pal["accent"], BG, 0.38)
    draw.line([(left, y), (left + rule_w, y)], fill=rule_color, width=3)
    _leaf(draw, left + int(rule_w * 0.48), y, 24, 7, math.radians(-58), _readable(pal["accent"]))
    _leaf(draw, left + int(rule_w * 0.56), y, 22, 6, math.radians(122), _readable(pal["accent"]))
    return y + 16


def _badge_at(draw, x, y, text, size, max_w, pal):
    f = _font(size, True)
    original = text
    while text and draw.textlength(text, font=f) > max_w - 56:
        text = text[:-1].rstrip()
    if text != original:
        text += "…"
    tw = int(draw.textlength(text, font=f))
    bh = f.size + 20
    fill = _mix(pal["circle"], BG, 0.45)
    line = _mix(pal["accent"], BG, 0.30)
    color = _readable(pal["accent"])
    draw.rounded_rectangle((x, y, x + tw + 52, y + bh), radius=bh // 2, fill=fill, outline=line, width=2)
    draw.ellipse((x + 20, y + bh // 2 - 4, x + 28, y + bh // 2 + 4), fill=color)
    draw.text((x + 38, y + 9), text, font=f, fill=color)


def _footer(draw, w, h, pal):
    y = (h - 58) if h >= 700 else (h - 50)
    color = _readable(pal["accent"])
    draw.ellipse((84, y - 15, 116, y + 17), fill=color)
    _leaf(draw, 100, y + 12, 22, 7, math.radians(-90), BG)
    draw.text((130, y - 13), "Кухонный помощник", font=_font(25, True), fill=INK)
    x = 130 + int(draw.textlength("Кухонный помощник", font=_font(25, True))) + 18
    draw.ellipse((x, y - 2, x + 6, y + 4), fill=_mix(pal["accent"], BG, 0.35))
    draw.text((x + 16, y - 11), "menu.ymayaka.ru", font=_font(22), fill=MUTED)


def post_card(title: str, subtitle: str = "", *, style: str = "default", size: tuple[int, int] = (1200, 630),
              badge: str = "Кухонный помощник", variant: str = "") -> bytes:
    """Универсальная рисованная карточка: заголовок, подзаголовок, сезонная сцена, подпись.

    variant — код раздела или ярлык блюда (салат, горячее, рыба, суп…); пустой — общая сцена стиля.
    """
    w, h = size
    pal = _palette(style)
    img = _background(w, h, pal)
    draw = ImageDraw.Draw(img)
    r = 255 if h >= 840 else 205 if h >= 700 else 185
    _scene(draw, w, h, w - 325, h // 2 + (24 if h >= 700 else 0), r, style, pal, variant)
    _frame(draw, w, h, pal)
    _header(draw, title, subtitle, badge, w, h, pal, valign="center")
    _footer(draw, w, h, pal)
    out = BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


def make_card(title: str, recipe_text: str, size: tuple[int, int] = (1200, 630),
              style: str = "default", subtitle: str = "", badge: str = "Рецепт дня",
              variant: str = "") -> bytes:
    """PNG с карточкой рецепта. По умолчанию 1200×630: такой размер ВКонтакте и мессенджеры показывают под ссылкой без обрезки.
    variant — категория блюда/раздела для сцены; пустой — прежняя общая сцена стиля."""
    w, h = size
    pal = _palette(style)
    d = parse(title, recipe_text)
    img = _background(w, h, pal)
    draw = ImageDraw.Draw(img)
    r = 255 if h >= 840 else 205 if h >= 700 else 185
    _scene(draw, w, h, w - 325, h // 2 + (24 if h >= 700 else 0), r, style, pal, variant)
    _frame(draw, w, h, pal)
    y = _header(draw, d["title"], subtitle, badge, w, h, pal, valign="top")

    x, small = 84, _font(27)
    chips_end = y + 4
    if d["time"]:
        x = _pill(draw, x, y + 6, d["time"], small, fill=pal["circle"], color=_readable(pal["accent"]), pad_y=8)
    if d["servings"]:
        word = "порция" if d["servings"] == "1" else "порции" if d["servings"] in ("2", "3", "4") else "порций"
        x = _pill(draw, x, y + 6, f"{d['servings']} {word}", small,
                  fill=pal["circle"], color=_readable(pal["accent"]), pad_y=8)
    if d["time"] or d["servings"]:
        chips_end += small.size + 16 + 6

    if d["kcal"]:
        ky = max(chips_end + 18, h - 205)
        big = _font(56, True, serif=True)
        draw.text((84, ky), f"{d['kcal']} ккал", font=big, fill=_readable(pal["accent"]))
        draw.text((84 + int(draw.textlength(f"{d['kcal']} ккал", font=big)) + 16, ky + 22),
                  "на порцию", font=_font(28), fill=MUTED)
        parts = [f"{n} {d[k]} г" for n, k in (("Белки", "protein"), ("Жиры", "fat"), ("Углеводы", "carb")) if d[k]]
        if parts:
            draw.text((84, ky + 76), "   ".join(parts), font=_font(30), fill=INK)

    _footer(draw, w, h, pal)
    out = BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


def feature_card(title: str, size: tuple[int, int] = (1200, 630), style: str = "default") -> bytes:
    """Карточка поста о функции: тот же фирменный стиль и иллюстрация."""
    return post_card(title, "", badge="Возможности помощника", style=style, size=size)


# ---------- промо-сет «Что умеет Кухонный помощник» ----------

PROMO = (
    ("01_cover", "Кухонный помощник", "Рецепты, меню и покупки — без лишних хлопот", "default", "Знакомьтесь"),
    ("02_recipes", "Рецепт под любой вкус, время и технику", "Кухня, продукты, время и техника — в пару нажатий", "spring", "Рецепты"),
    ("03_photo", "Рецепт по фото холодильника", "Сфотографируйте продукты — получите блюдо из того, что есть", "summer", "По фото"),
    ("04_menus", "Меню на день и план на несколько дней", "Завтрак, обед и ужин с калориями и списком покупок", "autumn", "Меню и план"),
    ("05_shopping", "Умный список покупок по отделам", "Продукты сгруппированы так, как удобно в магазине", "winter", "Покупки"),
    ("06_cart", "Корзина ВкусВилла в один клик", "Цены, состав и ссылки — собирайте корзину прямо из рецепта", "newyear", "ВкусВилл"),
    ("07_label", "Проверка и сравнение состава A–E", "Сфотографируйте этикетку — увидите оценку и что лучше", "mar8", "Состав"),
    ("08_cooking", "Удобная готовка: меры и таймеры", "Бытовые меры в шагах и таймер на каждый шаг", "may", "Готовка"),
    ("09_support", "Дневник калорий, КБЖУ и поддержка проекта", "Считайте калории и поддерживайте проект — от 99 ₽ в месяц", "easter", "Дневник"),
)


def promo_cards(size: tuple[int, int] = (1200, 900)) -> list[dict]:
    """9 карточек для альбома ВК: обложка и восемь возможностей проекта."""
    out = []
    for name, title, subtitle, style, badge in PROMO:
        out.append({"filename": f"{name}.png", "title": title, "subtitle": subtitle,
                    "style": style, "badge": badge,
                    "png": post_card(title, subtitle, style=style, size=size, badge=badge)})
    return out
