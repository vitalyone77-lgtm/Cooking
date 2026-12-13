"""
Фирменные рисованные карточки (Pillow): кремовый фон, крупный заголовок и подзаголовок слева,
цветной круг с векторной иллюстрацией справа, подпись «● Кухонный помощник» внизу.
Без нейросети: бесплатно, быстро, всегда получается. Сезонные и праздничные наборы декора
делают карточки разными круглый год.
"""
import math
import os
import re
from io import BytesIO

from PIL import Image, ImageDraw, ImageFont

W, H = 1200, 800
BG, GREEN, SOFT, PEACH = "#FBF7F2", "#2F6B4F", "#E6F0EA", "#FBE3C4"
INK, MUTED, GREEN_DARK = "#2B2622", "#6B625A", "#24593F"

# Палитры круга и акцентов. Ключи совпадают со style из calendar_themes.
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
}

_FONTS = [
    ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    (r"C:\Windows\Fonts\segoeui.ttf", r"C:\Windows\Fonts\segoeuib.ttf"),
    (r"C:\Windows\Fonts\arial.ttf", r"C:\Windows\Fonts\arialbd.ttf"),
    (os.getenv("CARD_FONT", ""), os.getenv("CARD_FONT_BOLD", "")),
]


def _font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    for regular, heavy in _FONTS:
        path = heavy if bold else regular
        if path and os.path.exists(path):
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def _palette(style: str) -> dict:
    return PALETTES.get((style or "default").lower(), PALETTES["default"])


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


def _fit(draw, text: str, max_width: int, sizes, max_lines: int):
    """Подобрать размер шрифта так, чтобы строк было не больше max_lines."""
    fsize, lines = sizes[-1], []
    for fsize in sizes:
        lines = _wrap(draw, text, _font(fsize, True), max_width)
        if len(lines) <= max_lines:
            break
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        last = lines[-1]
        while last and draw.textlength(last + "…", font=_font(fsize, True)) > max_width:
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
    ux, uy = math.cos(angle), math.sin(angle)
    vx, vy = -uy, ux
    tip = (x + ux * length, y + uy * length)
    a = (x + ux * length * 0.45 + vx * width, y + uy * length * 0.45 + vy * width)
    b = (x + ux * length * 0.45 - vx * width, y + uy * length * 0.45 - vy * width)
    d.polygon([(x, y), a, tip, b], fill=fill)
    d.line([(x, y), tip], fill=fill, width=3)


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


def _tulip(d, x, y, height, color, green):
    top = y - height
    d.line([(x, y), (x, top + height * 0.25)], fill=green, width=5)
    _leaf(d, x, y - height * 0.08, height * 0.30, height * 0.07, math.radians(-155), green)
    _leaf(d, x, y - height * 0.03, height * 0.26, height * 0.06, math.radians(-25), green)
    r = height * 0.10
    d.ellipse((x - r, top - r * 0.6, x + r, top + r * 1.4), fill=color)
    d.ellipse((x - r * 1.55, top + r * 0.15, x + r * 0.05, top + r * 1.55), fill=color)
    d.ellipse((x - r * 0.05, top + r * 0.15, x + r * 1.55, top + r * 1.55), fill=color)


def _berry(d, x, y, r, color):
    d.ellipse((x - r, y - r, x + r, y + r), fill=color)
    d.ellipse((x - r * 0.45, y - r * 0.55, x - r * 0.05, y - r * 0.15), fill="#FFFFFF")


def _mandarin(d, x, y, r, color, green):
    d.ellipse((x - r, y - r, x + r, y + r), fill=color)
    d.arc((x - r * 0.7, y - r * 0.8, x + r * 0.2, y + r * 0.1), 190, 300, fill="#FFFFFF", width=4)
    _leaf(d, x, y - r * 0.9, r * 0.9, r * 0.28, math.radians(-55), green)


def _candle(d, x, y, h, width, color, flame, glow):
    d.ellipse((x - width * 1.6, y - width * 2.2, x + width * 1.6, y + width * 0.6), fill=glow)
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
        yy = y + r * 0.35 - i * r * 0.16
        d.ellipse((x - r, yy - r * 0.24, x + r, yy + r * 0.24), fill=color, outline="#E0A33A", width=2)
    d.rounded_rectangle((x - r * 0.2, y - r * 0.62, x + r * 0.2, y - r * 0.48), radius=4, fill=butter)


def _kulich(d, x, y, w, h, cake, icing, sprinkle):
    d.rounded_rectangle((x - w / 2, y - h, x + w / 2, y), radius=w * 0.12, fill=cake)
    d.rounded_rectangle((x - w * 0.58, y - h - h * 0.18, x + w * 0.58, y - h + h * 0.12), radius=w * 0.14, fill=icing)
    for i, dx in enumerate((-w * 0.38, -w * 0.1, w * 0.18, w * 0.4)):
        d.ellipse((x + dx - 8, y - h + h * 0.05, x + dx + 8, y - h + h * 0.21), fill=icing)
        d.line([(x + dx, y - h - h * 0.05), (x + dx + 8, y - h + h * 0.05)], fill=sprinkle, width=3)
        d.line([(x + dx, y - h - h * 0.02), (x + dx - 7, y - h + h * 0.08)], fill=sprinkle, width=3)


def _skewer(d, x, y, length, meat, veg, flame):
    d.line([(x - length / 2, y + length * 0.18), (x + length / 2, y - length * 0.18)], fill="#8A6A4A", width=5)
    for i in range(3):
        t = i / 3
        cx = x - length * 0.28 + length * 0.28 * i
        cy = y + length * 0.10 - length * 0.10 * i
        d.rounded_rectangle((cx - 22, cy - 22, cx + 22, cy + 22), radius=8, fill=meat if i % 2 else veg)
    d.polygon([(x + length * 0.38, y + length * 0.02), (x + length * 0.50, y + length * 0.16),
               (x + length * 0.40, y + length * 0.28)], fill=flame)
    d.polygon([(x + length * 0.45, y + length * 0.06), (x + length * 0.56, y + length * 0.18),
               (x + length * 0.46, y + length * 0.28)], fill="#F2C14E")


def _plate(d, cx, cy, k, pal):
    r1, r2, r3 = int(150 * k), int(112 * k), int(74 * k)
    d.ellipse((cx - r1, cy - r1, cx + r1, cy + r1), fill=pal["soft"])
    d.ellipse((cx - r2, cy - r2, cx + r2, cy + r2), fill=BG, outline=pal["accent"], width=8)
    d.ellipse((cx - r3, cy - r3, cx + r3, cy + r3), fill="#FBE3C4")
    for dx in (-38, 0, 38):
        pts = [(cx + int(dx * k) + 10 * math.sin(i / 20 * math.pi * 2.4), cy - r1 - 12 - i * 2.6 * k) for i in range(21)]
        d.line(pts, fill=pal["accent"], width=8, joint="curve")


def _illustration(draw, cx, cy, r, style, pal):
    """Цветной круг с векторной сценой и мелкими акцентами вокруг."""
    d, s = draw, r / 175.0
    draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=pal["circle"])
    draw.ellipse((cx - r, cy - r, cx + r, cy + r), outline=pal["accent"], width=3)

    if style == "default":
        _plate(d, cx, cy + 10 * s, 0.86, pal)
    elif style in ("winter", "newyear"):
        _pine(d, cx - r * 0.55, cy + r * 0.55, r * 0.95, math.radians(-30), pal["accent"])
        _candle(d, cx + r * 0.18, cy + r * 0.62, r * 0.55, r * 0.16, pal["extra"], pal["accent"], pal["soft"])
        _mandarin(d, cx + r * 0.55, cy - r * 0.15, r * 0.20, "#E08A3C", pal["accent"])
        for x, y, size in ((-0.45, -0.45, 0.10), (0.05, -0.60, 0.08), (0.62, 0.38, 0.09), (-0.10, 0.18, 0.07)):
            _snowflake(d, cx + r * x, cy + r * y, r * size, "#FFFFFF" if style == "newyear" else pal["accent"], width=3)
    elif style in ("spring", "mar8"):
        for i, dx in enumerate((-0.40, 0.02, 0.44)):
            _tulip(d, cx + r * dx, cy + r * 0.55, r * (0.95 - abs(dx) * 0.25), pal["extra"], pal["accent"])
        for x, y in ((-0.55, -0.30), (0.48, -0.42)):
            _leaf(d, cx + r * x, cy + r * y, r * 0.30, r * 0.07, math.radians(-60 if x < 0 else -120), pal["accent"])
    elif style == "summer":
        d.ellipse((cx - r * 0.24, cy - r * 0.62, cx + r * 0.24, cy - r * 0.14), fill="#F2C14E")
        for ang in range(0, 360, 45):
            a = math.radians(ang)
            d.line([(cx + math.cos(a) * r * 0.30, cy - r * 0.38 + math.sin(a) * r * 0.30),
                    (cx + math.cos(a) * r * 0.40, cy - r * 0.38 + math.sin(a) * r * 0.40)],
                   fill="#F2C14E", width=5)
        d.ellipse((cx - r * 0.55, cy + r * 0.02, cx + r * 0.02, cy + r * 0.52), fill="#D64545")
        _leaf(d, cx - r * 0.26, cy + r * 0.02, r * 0.24, r * 0.07, math.radians(-95), pal["accent"])
        for x, y in ((0.34, 0.28), (0.50, 0.10), (0.44, 0.48)):
            _berry(d, cx + r * x, cy + r * y, r * 0.10, "#B84F72")
        _leaf(d, cx + r * 0.34, cy + r * 0.04, r * 0.28, r * 0.08, math.radians(-30), pal["accent"])
    elif style == "autumn":
        _pumpkin(d, cx, cy + r * 0.30, r * 0.38, "#E08A3C", "#A8542B", pal["accent"])
        _leaf(d, cx - r * 0.55, cy - r * 0.25, r * 0.34, r * 0.10, math.radians(35), "#C96B4A")
        _leaf(d, cx + r * 0.55, cy - r * 0.35, r * 0.30, r * 0.09, math.radians(145), "#D9822B")
        _leaf(d, cx + r * 0.58, cy + r * 0.02, r * 0.28, r * 0.08, math.radians(-30), pal["accent"])
    elif style == "maslenitsa":
        _pancakes(d, cx, cy + r * 0.34, r * 0.52, "#E8B04B", "#FFF3C4")
        for ang in range(0, 360, 45):
            a = math.radians(ang)
            d.line([(cx + math.cos(a) * r * 0.70, cy - r * 0.42 + math.sin(a) * r * 0.70),
                    (cx + math.cos(a) * r * 0.84, cy - r * 0.42 + math.sin(a) * r * 0.84)],
                   fill=pal["accent"], width=5)
    elif style == "easter":
        _kulich(d, cx - r * 0.12, cy + r * 0.58, r * 0.52, r * 0.82, "#D9A05B", "#FFF6E5", pal["accent"])
        d.ellipse((cx + r * 0.18, cy + r * 0.20, cx + r * 0.62, cy + r * 0.62), fill="#B84F72")
        d.arc((cx + r * 0.24, cy + r * 0.28, cx + r * 0.56, cy + r * 0.54), 200, 340, fill="#FFF6E5", width=4)
        _leaf(d, cx + r * 0.52, cy + r * 0.02, r * 0.28, r * 0.08, math.radians(-40), pal["accent"])
    elif style == "may":
        _skewer(d, cx, cy + r * 0.18, r * 1.05, "#C96B4A", pal["accent"], "#F2C14E")
        _leaf(d, cx - r * 0.50, cy + r * 0.58, r * 0.30, r * 0.08, math.radians(-50), pal["accent"])
    else:
        _plate(d, cx, cy + 10 * s, 0.86, pal)


def _header(draw, title, subtitle, badge, w, h, pal):
    """Значок, заголовок и подзаголовок слева. -> нижняя граница текста."""
    left = 80
    top = 40 if h < 700 else 62
    max_w = min(640, w - 470)
    badge_font = _font(26, True)
    _pill(draw, left, top, badge, badge_font, fill=pal["circle"], color=pal["accent"], pad_y=8)
    y = top + 84
    sizes = (72, 64, 56, 50, 44) if h >= 700 else (68, 60, 54, 48)
    fsize, lines = _fit(draw, title, max_w, sizes, 3)
    f = _font(fsize, True)
    for ln in lines:
        draw.text((left, y), ln, font=f, fill=INK)
        y += int(fsize * 1.16)
    if subtitle:
        sub_font = _font(31)
        for ln in _wrap(draw, subtitle, sub_font, max_w)[:3]:
            draw.text((left, y + 6), ln, font=sub_font, fill=MUTED)
            y += 40
    return y


def _footer(draw, w, h, pal):
    draw.ellipse((80, h - 52, 96, h - 36), fill=pal["accent"])
    draw.text((110, h - 62), "Кухонный помощник", font=_font(26), fill=MUTED)


def post_card(title: str, subtitle: str = "", *, style: str = "default", size: tuple[int, int] = (1200, 630),
              badge: str = "Кухонный помощник") -> bytes:
    """Универсальная рисованная карточка: заголовок, подзаголовок, сезонная иллюстрация, подпись."""
    w, h = size
    pal = _palette(style)
    img = Image.new("RGB", (w, h), BG)
    draw = ImageDraw.Draw(img)
    r = 175 if h < 700 else 205
    _illustration(draw, w - 260, h // 2 + 10, r, style, pal)
    _header(draw, title, subtitle, badge, w, h, pal)
    _footer(draw, w, h, pal)
    out = BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


def make_card(title: str, recipe_text: str, size: tuple[int, int] = (1200, 630),
              style: str = "default", subtitle: str = "", badge: str = "Рецепт дня") -> bytes:
    """PNG с карточкой рецепта. По умолчанию 1200×630: такой размер ВКонтакте и мессенджеры показывают под ссылкой без обрезки."""
    w, h = size
    pal = _palette(style)
    d = parse(title, recipe_text)
    img = Image.new("RGB", (w, h), BG)
    draw = ImageDraw.Draw(img)
    r = 175 if h < 700 else 205
    _illustration(draw, w - 260, h // 2 + 10, r, style, pal)
    y = _header(draw, d["title"], subtitle, badge, w, h, pal)

    x, small = 80, _font(28)
    chips_end = y + 8
    if d["time"]:
        x = _pill(draw, x, y + 8, d["time"], small, fill=pal["circle"], color=pal["accent"], pad_y=8)
    if d["servings"]:
        word = "порция" if d["servings"] == "1" else "порции" if d["servings"] in ("2", "3", "4") else "порций"
        x = _pill(draw, x, y + 8, f"{d['servings']} {word}", small, fill=pal["circle"], color=pal["accent"], pad_y=8)
    if d["time"] or d["servings"]:
        chips_end += small.size + 16 + 8

    if d["kcal"]:
        ky = max(chips_end + 18, h - 205)
        big = _font(56, True)
        draw.text((80, ky), f"{d['kcal']} ккал", font=big, fill=GREEN)
        draw.text((80 + int(draw.textlength(f"{d['kcal']} ккал", font=big)) + 16, ky + 22), "на порцию", font=_font(28), fill=MUTED)
        parts = [f"{n} {d[k]} г" for n, k in (("Белки", "protein"), ("Жиры", "fat"), ("Углеводы", "carb")) if d[k]]
        if parts:
            draw.text((80, ky + 76), "   ".join(parts), font=_font(30), fill=INK)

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
