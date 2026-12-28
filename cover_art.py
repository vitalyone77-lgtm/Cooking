"""Улучшенные карточки-обложки ВК «период × тип блюда» (Pillow, 2× антиалиасинг).

Отдельный рендер для очереди /covers: не трогает cards.post_card / cards.make_card.
Карточка 1200×630: слева бейдж «РЕЦЕПТ ДНЯ», крупный тип блюда, период и подвал;
справа скруглённая плитка с градиентом, орнаментом периода и многослойным героем типа.
Всё детерминировано, без numpy и внешних сервисов.
"""
import io
import math
import random

from PIL import Image, ImageChops, ImageDraw, ImageFilter

import cards

S = 2
W1, H1 = 1200, 630
W, H = W1 * S, H1 * S
TILE_X, TILE_Y, TILE_X1, TILE_Y1 = 586, 38, 1150, 562
TW1, TH1 = TILE_X1 - TILE_X, TILE_Y1 - TILE_Y
TW, TH = TW1 * S, TH1 * S
TILE_RADIUS = 36

INK = cards.INK
BG = cards.BG

BG_TOP, BG_BOT = "#FDFAF6", "#F4ECE2"
BADGE_TEXT = "РЕЦЕПТ ДНЯ"

# Плитка: верх/низ градиента по коду периода.
TILE_GRADIENTS = {
    "maslenitsa": ("#FFF7E8", "#F8E0BC"),
    "rozhestvo": ("#F5F7FD", "#D9E3F5"),
    "newyear": ("#F3F8F4", "#D6E6DC"),
    "post_ny": ("#F1F7F8", "#D6E6EA"),
    "winter": ("#F4F8FC", "#DCE9F4"),
    "spring": ("#F8FBF2", "#E1EED5"),
    "summer": ("#FFF8E9", "#FBE3BC"),
    "autumn": ("#FCF3E7", "#F2DCC2"),
    "easter": ("#FBF7FD", "#E9DEF2"),
    "feb23": ("#F5F7FA", "#DBE3ED"),
    "mar8": ("#FDF5F8", "#F6DCE6"),
    "may": ("#F8FBF1", "#E1EED3"),
    "kreschenie": ("#F3F9FC", "#D4E8F2"),
    "troitsa": ("#F7FBF3", "#DCEDD3"),
    "kupala": ("#FBF7EE", "#E6ECDA"),
    "pokrov": ("#FBF8F4", "#E9DED0"),
    "default": ("#FAF8F4", "#EEE6DA"),
}
# Месяц → сезонный орнамент.
MONTH_SEASON = {
    "m01": "winter", "m02": "winter", "m03": "spring", "m04": "spring",
    "m05": "spring", "m06": "summer", "m07": "summer", "m08": "summer",
    "m09": "autumn", "m10": "autumn", "m11": "autumn", "m12": "winter",
}
# Утверждённые акценты прототипов (перекрывают палитру cards).
COVER_ACCENTS = {
    "maslenitsa": ("#B8522F", "#FBEFE2"),
    "rozhestvo": ("#3E4E8A", "#ECEFF9"),
}


def _q(v):
    """1× координата/размер → пиксели 2× холста."""
    return int(round(v * S))


def _rgb(c):
    if isinstance(c, tuple):
        return c[:3]
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def _rgba(c, a):
    r, g, b = _rgb(c)
    return (r, g, b, int(round(a)))


def _mix(c1, c2, t):
    return cards._mix(c1, c2, t)


def _font(size, bold=False):
    return cards._font(_q(size), bold)


# ---------- градиенты и мягкие свечения ----------

def _vgradient(w, h, top, bottom):
    t, b = _rgb(top), _rgb(bottom)
    strip = Image.new("RGB", (1, h))
    px = strip.load()
    denom = max(1, h - 1)
    for y in range(h):
        f = y / denom
        px[0, y] = tuple(int(round(t[i] + (b[i] - t[i]) * f)) for i in range(3))
    return strip.resize((w, h), Image.NEAREST)


def _glow_px(target, cx, cy, rx, ry, color, alpha=0.5, power=2.0):
    """Мягкое радиальное пятно (координаты в пикселях холста target)."""
    x0 = max(0, int(cx - rx))
    y0 = max(0, int(cy - ry))
    x1 = min(target.width, int(math.ceil(cx + rx)))
    y1 = min(target.height, int(math.ceil(cy + ry)))
    if x1 <= x0 or y1 <= y0:
        return
    w, h = x1 - x0, y1 - y0
    lw, lh = max(2, w // 12), max(2, h // 12)
    r, g, b = _rgb(color)
    small = Image.new("RGBA", (lw, lh), (0, 0, 0, 0))
    px = small.load()
    sx, sy = w / lw, h / lh
    for j in range(lh):
        py = y0 + (j + 0.5) * sy
        dy = (py - cy) / max(1.0, ry)
        if dy * dy >= 1.0:
            continue
        for i in range(lw):
            pxx = x0 + (i + 0.5) * sx
            dx = (pxx - cx) / max(1.0, rx)
            d2 = dx * dx + dy * dy
            if d2 < 1.0:
                a = (1.0 - math.sqrt(d2)) ** power * alpha
                if a > 0.004:
                    px[i, j] = (r, g, b, int(round(a * 255)))
    patch = small.resize((w, h), Image.BICUBIC)
    target.alpha_composite(patch, (x0, y0))


def _glow(tile, cx, cy, rx, ry, color, alpha=0.5, power=2.0):
    """То же пятно, но в 1× координатах локальной плитки."""
    _glow_px(tile, cx * S, cy * S, rx * S, ry * S, color, alpha, power)


def _make_base(accent):
    """Фон карточки: тёплый кремовый градиент, акцентное свечение и бумажное зерно."""
    base = _vgradient(W, H, BG_TOP, BG_BOT).convert("RGBA")
    _glow_px(base, W * 0.10, H * 0.95, W * 0.46, H * 0.56,
             _mix(accent, "#FFFFFF", 0.62), alpha=0.55, power=2.0)
    rgb = base.convert("RGB")
    rng = random.Random(7)
    lw, lh = W // 2, H // 2
    raw = rng.randbytes(lw * lh)
    table = [max(121, min(135, 128 + int(round((v - 128) / 74.0 * 1.3)))) for v in range(256)]
    noise = Image.frombytes("L", (lw, lh), raw).point(table).resize((W, H), Image.BILINEAR)
    grain = Image.merge("RGB", (noise, noise, noise))
    rgb = ImageChops.add(rgb, grain, 1.0, -128)
    return rgb.convert("RGBA")


def _tile_shadow(base):
    """Мягкая тень под плиткой: считаем в половинном размере и растягиваем."""
    sw, sh = W1 // 2, H1 // 2
    layer = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    x0, y0, x1, y1 = (int(round(v * 0.5)) for v in (TILE_X, TILE_Y, TILE_X1, TILE_Y1))
    d.rounded_rectangle((x0, y0 + 7, x1, y1 + 14), radius=int(round(TILE_RADIUS * 0.5)),
                        fill=(70, 52, 35, 46))
    layer = layer.filter(ImageFilter.GaussianBlur(10)).resize((W, H), Image.BICUBIC)
    base.alpha_composite(layer)


# ---------- плитка: маска, слои, рисовалка в 1× координатах ----------

def _tile_mask():
    m = Image.new("L", (TW, TH), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, TW - 1, TH - 1), radius=_q(TILE_RADIUS), fill=255)
    return m


def _finish_tile(base, tile):
    mask = _tile_mask()
    tile.putalpha(ImageChops.multiply(tile.getchannel("A"), mask))
    base.alpha_composite(tile, (TILE_X * S, TILE_Y * S))


def _layer():
    return Image.new("RGBA", (TW, TH), (0, 0, 0, 0))


def _soft_ellipse(tile, cx, cy, rx, ry, color, blur=10):
    """Размытый эллипс-тень (1× локальные координаты)."""
    pad = blur * 3
    x0 = max(0, _q(cx - rx - pad))
    y0 = max(0, _q(cy - ry - pad))
    x1 = min(TW, _q(cx + rx + pad))
    y1 = min(TH, _q(cy + ry + pad))
    if x1 <= x0 or y1 <= y0:
        return
    layer = Image.new("RGBA", (x1 - x0, y1 - y0), (0, 0, 0, 0))
    ImageDraw.Draw(layer).ellipse((_q(cx - rx) - x0, _q(cy - ry) - y0,
                                   _q(cx + rx) - x0, _q(cy + ry) - y0), fill=color)
    layer = layer.filter(ImageFilter.GaussianBlur(_q(blur)))
    tile.alpha_composite(layer, (x0, y0))


class _Pen:
    """Рисование на RGBA-слое в 1× координатах локального холста плитки."""

    def __init__(self, layer):
        self.im = layer
        self.d = ImageDraw.Draw(layer)

    @staticmethod
    def _w(w):
        return max(1, _q(w)) if w else 0

    def ell(self, cx, cy, rx, ry, fill=None, outline=None, width=0):
        self.d.ellipse((_q(cx - rx), _q(cy - ry), _q(cx + rx), _q(cy + ry)),
                       fill=fill, outline=outline, width=self._w(width))

    def rect(self, x0, y0, x1, y1, fill=None, outline=None, width=0, r=0):
        box = (_q(x0), _q(y0), _q(x1), _q(y1))
        if r:
            self.d.rounded_rectangle(box, radius=_q(r), fill=fill, outline=outline, width=self._w(width))
        else:
            self.d.rectangle(box, fill=fill, outline=outline, width=self._w(width))

    def poly(self, pts, fill=None, outline=None, width=0):
        p = [(_q(x), _q(y)) for x, y in pts]
        if fill is not None:
            self.d.polygon(p, fill=fill)
        if outline is not None:
            self.d.line(p + [p[0]], fill=outline, width=self._w(width or 1), joint="curve")

    def line(self, pts, fill, width=2):
        self.d.line([(_q(x), _q(y)) for x, y in pts], fill=fill, width=self._w(width), joint="curve")

    def arc(self, cx, cy, rx, ry, start, end, fill, width=2):
        self.d.arc((_q(cx - rx), _q(cy - ry), _q(cx + rx), _q(cy + ry)),
                   start, end, fill=fill, width=self._w(width))

    def pie(self, cx, cy, rx, ry, start, end, fill=None, outline=None, width=0):
        self.d.pieslice((_q(cx - rx), _q(cy - ry), _q(cx + rx), _q(cy + ry)),
                        start, end, fill=fill, outline=outline, width=self._w(width))

    def chord(self, cx, cy, rx, ry, start, end, fill=None, outline=None, width=0):
        self.d.chord((_q(cx - rx), _q(cy - ry), _q(cx + rx), _q(cy + ry)),
                     start, end, fill=fill, outline=outline, width=self._w(width))


# ---------- тема периода ----------

def _theme(style, period_code):
    """(ключ орнамента, палитра, акцент текста, заливка бейджа)."""
    code = (period_code or "").strip().lower()
    style = (style or "").strip().lower() or "default"
    if code in TILE_GRADIENTS:
        key = code
    elif code in MONTH_SEASON:
        key = MONTH_SEASON[code]
    elif style in TILE_GRADIENTS:
        key = style
    else:
        key = "default"
    pal_key = style if style in cards.PALETTES else (key if key in cards.PALETTES else "default")
    pal = dict(cards._palette(pal_key))
    if key in COVER_ACCENTS:
        accent, tint = COVER_ACCENTS[key]
    else:
        accent = cards._readable(pal["accent"])
        tint = _mix(pal["circle"], BG, 0.42)
    return key, pal, accent, tint


# ---------- орнамент плитки по периоду ----------

def _leaf_p(p, x, y, length, width, angle, fill, vein=True):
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
    p.poly(pts, fill=fill)
    if vein:
        p.line([(x, y), (x + ux * length * 0.82, y + uy * length * 0.82)],
               fill=_mix(fill, "#FFFFFF", 0.28), width=max(1.2, length * 0.012))


def _snowflake(p, x, y, r, color, width=3):
    for k in range(6):
        a = k * math.pi / 3
        ex, ey = x + math.cos(a) * r, y + math.sin(a) * r
        p.line([(x, y), (ex, ey)], fill=color, width=width)
        for t in (0.55, 0.8):
            bx, by = x + math.cos(a) * r * t, y + math.sin(a) * r * t
            bl = r * (0.28 if t < 0.7 else 0.2)
            for side in (-1, 1):
                ba = a + side * math.pi / 2.7
                p.line([(bx, by), (bx + math.cos(ba) * bl, by + math.sin(ba) * bl)],
                       fill=color, width=max(1.4, width * 0.7))


def _star5(p, x, y, r, fill, outline=None, width=2, inner=0.42):
    pts = []
    for i in range(10):
        a = -math.pi / 2 + i * math.pi / 5
        rr = r if i % 2 == 0 else r * inner
        pts.append((x + math.cos(a) * rr, y + math.sin(a) * rr))
    p.poly(pts, fill=fill, outline=outline, width=width)


def _tulip_p(p, x, base, h, color, green):
    top = base - h
    p.line([(x, base), (x, top + h * 0.18)], fill=green, width=max(2.5, h * 0.035))
    for side in (-1, 1):
        _leaf_p(p, x, base - h * 0.28, h * 0.48, h * 0.085, math.radians(-90 + side * 34), green)
    w = h * 0.24
    p.pie(x, top + h * 0.22, w, h * 0.24, 180, 360, fill=_mix(color, "#000000", 0.10))
    p.poly([(x - w, top + h * 0.22), (x - w * 0.92, top + h * 0.05), (x - w * 0.38, top + h * 0.13),
            (x, top - h * 0.02), (x + w * 0.38, top + h * 0.13), (x + w * 0.92, top + h * 0.05),
            (x + w, top + h * 0.22)], fill=color, outline=_mix(color, INK, 0.25), width=1.5)
    p.line([(x - w * 0.36, top + h * 0.12), (x - w * 0.30, top + h * 0.20)], fill=_mix(color, "#FFFFFF", 0.45), width=2)
    p.line([(x + w * 0.36, top + h * 0.12), (x + w * 0.30, top + h * 0.20)], fill=_mix(color, "#FFFFFF", 0.35), width=2)


def _berry_p(p, x, y, r, color):
    p.ell(cx=x, cy=y, rx=r, ry=r, fill=color, outline=_mix(color, "#000000", 0.25), width=1.2)
    p.ell(cx=x - r * 0.32, cy=y - r * 0.36, rx=r * 0.26, ry=r * 0.20, fill=_mix(color, "#FFFFFF", 0.55))


def _sun_p(p, x, y, r, color):
    for k in range(12):
        a = k * math.pi / 6
        r1, r2 = r * 1.32, r * (1.62 if k % 2 == 0 else 1.48)
        p.line([(x + math.cos(a) * r1, y + math.sin(a) * r1),
                (x + math.cos(a) * r2, y + math.sin(a) * r2)],
               fill=_mix(color, "#C98A2A", 0.3), width=max(2.5, r * 0.11))
    p.ell(cx=x, cy=y, rx=r, ry=r, fill=color, outline=_mix(color, "#B87A22", 0.3), width=2)
    p.ell(cx=x - r * 0.16, cy=y - r * 0.16, rx=r * 0.62, ry=r * 0.62, fill=_mix(color, "#FFFFFF", 0.22))


def _pine_branch(p, x, y, length, angle, color, needles=14):
    ex, ey = x + math.cos(angle) * length, y + math.sin(angle) * length
    p.line([(x, y), (ex, ey)], fill=color, width=3)
    for i in range(1, needles + 1):
        t = i / (needles + 1)
        px, py = x + (ex - x) * t, y + (ey - y) * t
        ln = length * 0.18 * (1 - t * 0.35)
        for side in (-1, 1):
            ba = angle + side * 1.02
            p.line([(px, py), (px + math.cos(ba) * ln, py + math.sin(ba) * ln)], fill=color, width=2)


def _birch_branch(p, x, y, length, angle, green, dark):
    ux, uy = math.cos(angle), math.sin(angle)
    ex, ey = x + ux * length, y + uy * length
    p.line([(x, y), (ex, ey)], fill="#EDE7DC", width=4)
    for t in (0.18, 0.36, 0.54, 0.72, 0.88):
        px, py = x + ux * length * t, y + uy * length * t
        p.line([(px - uy * 2.4, py + ux * 2.4), (px + uy * 2.4, py - ux * 2.4)], fill="#3B3B35", width=1.6)
    for i, t in enumerate((0.2, 0.38, 0.56, 0.74, 0.92)):
        px, py = x + ux * length * t, y + uy * length * t
        for side in (-1, 1):
            _leaf_p(p, px, py, length * 0.17, length * 0.055, angle + side * 1.05,
                    green if i % 2 else dark)


def _wreath_p(p, cx, cy, r, green, dark, flowers):
    p.ell(cx=cx, cy=cy, rx=r, ry=r, fill=None, outline=green, width=max(5, r * 0.22))
    for i in range(12):
        a = 2 * math.pi * i / 12
        _leaf_p(p, cx + math.cos(a) * r, cy + math.sin(a) * r, r * 0.34, r * 0.11,
                a + 1.1, green if i % 2 else dark)
    for i, col in enumerate(flowers):
        a = 2 * math.pi * (i + 0.5) / max(1, len(flowers))
        px, py = cx + math.cos(a) * r * 0.82, cy + math.sin(a) * r * 0.82
        for k in range(5):
            ba = 2 * math.pi * k / 5
            p.ell(cx=px + math.cos(ba) * r * 0.13, cy=py + math.sin(ba) * r * 0.13,
                  rx=r * 0.09, ry=r * 0.09, fill=col)
        p.ell(cx=px, cy=py, rx=r * 0.07, ry=r * 0.07, fill="#F2C14E")


def _tree_p(p, x, base, h, green, dark, trunk, star, ornaments):
    p.rect(x - h * 0.045, base - h * 0.32, x + h * 0.045, base, fill=trunk)
    for i in range(3):
        top = base - h + i * h * 0.20
        w = h * (0.19 + i * 0.085)
        p.poly([(x, top), (x - w, top + h * 0.30), (x - w * 0.62, top + h * 0.25),
                (x - w * 0.84, top + h * 0.36), (x + w * 0.84, top + h * 0.36),
                (x + w * 0.62, top + h * 0.25), (x + w, top + h * 0.30)],
               fill=green, outline=dark, width=1.6)
    for dx, dy, col in ((-0.10, -0.72, ornaments[0]), (0.11, -0.63, ornaments[1]),
                        (-0.13, -0.46, ornaments[2]), (0.15, -0.34, ornaments[0]),
                        (-0.03, -0.29, ornaments[1]), (0.04, -0.50, ornaments[2])):
        rr = max(4.5, h * 0.036)
        p.ell(cx=x + dx * h, cy=base + dy * h, rx=rr, ry=rr, fill=col,
              outline=_mix(col, "#FFFFFF", 0.35), width=1)
    _star5(p, x, base - h, max(8, h * 0.075), star, outline=_mix(star, "#A8701C", 0.35), width=1.5)
    for t in (-0.10, 0.0, 0.10):
        p.ell(cx=x + t * h, cy=base - h * 0.60, rx=3.2, ry=5.2, fill=star)


def _gift_p(p, x, y, w, h, color, ribbon):
    p.rect(x - w / 2, y - h, x + w / 2, y, fill=color, outline=ribbon, width=2.5, r=w * 0.08)
    p.rect(x - w * 0.08, y - h, x + w * 0.08, y, fill=ribbon)
    p.rect(x - w / 2, y - h * 0.60, x + w / 2, y - h * 0.46, fill=ribbon)
    p.ell(cx=x - w * 0.16, cy=y - h * 1.06, rx=w * 0.16, ry=h * 0.12, fill=ribbon)
    p.ell(cx=x + w * 0.16, cy=y - h * 1.06, rx=w * 0.16, ry=h * 0.12, fill=ribbon)


def _pattern_newyear(p, pal, accent):
    _tree_p(p, 96, 474, 270, "#2F6B4F", "#1F4A3A", "#8A5A2E", "#F2C14E", ("#C94C4C", "#F2C14E", "#7FA8C9"))
    _gift_p(p, 458, 500, 62, 74, "#B84F5C", "#F2C14E")
    _gift_p(p, 516, 506, 44, 56, "#2F6B4F", "#F2C14E")
    _berry_p(p, 54, 496, 13, "#E08A3C")
    _berry_p(p, 33, 512, 10, "#E8963F")
    for sx, sy, sr in ((350, 68, 15), (520, 152, 20), (468, 282, 12), (52, 140, 11)):
        _snowflake(p, sx, sy, sr, _mix("#2F6B4F", "#FFFFFF", 0.55), width=2.2)
    for dx, dy in ((210, 46), (300, 180), (416, 56), (540, 342), (150, 200)):
        p.ell(cx=dx, cy=dy, rx=3.5, ry=3.5, fill="#F2C14E")


def _pattern_post_ny(p, pal, accent):
    # телевизор
    tvx, tvy, w, h = 400, 132, 168, 86
    dark = _mix(pal["accent"], INK, 0.5)
    case = _mix("#F4EFE7", pal["circle"], 0.35)
    p.line([(tvx - 12, tvy - 40), (tvx - 52, tvy - 76)], fill=dark, width=3)
    p.line([(tvx + 12, tvy - 40), (tvx + 54, tvy - 76)], fill=dark, width=3)
    p.line([(tvx - 50, tvy + 40), (tvx - 64, tvy + 64)], fill=dark, width=4)
    p.line([(tvx + 50, tvy + 40), (tvx + 64, tvy + 64)], fill=dark, width=4)
    p.rect(tvx - w / 2, tvy - h / 2, tvx + w / 2, tvy + h / 2, fill=case, outline=dark, width=2.5, r=14)
    p.rect(tvx - 70, tvy - 30, tvx + 32, tvy + 30, fill="#DCE8F3", outline=dark, width=2, r=8)
    cols = ("#FFFFFF", pal["extra"], pal["accent"], "#F2C14E")
    for i in range(10):
        px = tvx - 62 + (i * 23) % 84
        py = tvy - 23 + (i * 17) % 46
        p.ell(cx=px, cy=py, rx=3.4, ry=3.4, fill=cols[i % 4])
    for k in (-18, 0, 18):
        p.ell(cx=tvx + 58, cy=tvy + k, rx=4.5, ry=4.5, fill=dark)
    # часы 00:00
    cx, cy, cr = 92, 104, 44
    p.ell(cx=cx, cy=cy, rx=cr, ry=cr, fill="#FFFDF9", outline=accent, width=3)
    p.line([(cx, cy), (cx, cy - cr * 0.62)], fill=INK, width=3)
    p.line([(cx, cy), (cx + cr * 0.45, cy)], fill=INK, width=3)
    p.ell(cx=cx, cy=cy, rx=3.5, ry=3.5, fill=INK)
    # конфетти и серпантин
    for i in range(12):
        px = 44 + (i * 67) % 470
        py = 44 + (i * 53) % 400
        if p_inside_ellipse(px, py, 282, 300, 170, 190):
            continue
        p.ell(cx=px, cy=py, rx=3.6, ry=3.6, fill=(pal["extra"], pal["accent"], "#F2C14E")[i % 3])
    pts = [(34 + i * 22, 494 + math.sin(i * 1.1) * 7) for i in range(9)]
    p.line(pts, fill=accent, width=3)


def p_inside_ellipse(x, y, cx, cy, rx, ry):
    return ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 < 1.0


def _pattern_winter(p, pal, accent):
    flake_col = _mix(accent, "#FFFFFF", 0.35)
    for sx, sy, sr in ((86, 96, 46), (486, 86, 38),  (516, 300, 28), (52, 310, 24), (176, 212, 20)):
        _snowflake(p, sx, sy, sr, flake_col, width=max(2.2, sr * 0.075))
    # сугробы у нижнего края
    p.ell(cx=120, cy=516, rx=190, ry=46, fill=_mix("#FFFFFF", pal["circle"], 0.35))
    p.ell(cx=452, cy=524, rx=200, ry=40, fill=_mix("#FFFFFF", pal["circle"], 0.55))
    for px, py in ((232, 64), (332, 112), (428, 200), (92, 196), (540, 178)):
        p.ell(cx=px, cy=py, rx=3.4, ry=3.4, fill="#FFFFFF")


def _pattern_spring(p, pal, accent):
    _tulip_p(p, 58, 512, 152, "#E08AA6", accent)
    _tulip_p(p, 102, 516, 118, "#D9822B", accent)
    _tulip_p(p, 508, 516, 132, "#B84F72", accent)
    _tulip_p(p, 462, 520, 96, "#E8A0B4", accent)
    for x, y, ang in ((44, 92, -35), (512, 84, -145), (528, 226, -110)):
        _leaf_p(p, x, y, 62, 18, math.radians(ang), _mix(accent, "#FFFFFF", 0.42))
    for x, y in ((208, 54), (350, 74), (268, 150), (410, 122)):
        p.ell(cx=x, cy=y, rx=5, ry=5, fill=_mix("#E08AA6", "#FFFFFF", 0.30))


def _pattern_summer(p, pal, accent):
    _sun_p(p, 480, 82, 38, "#F2C14E")
    # долька арбуза
    wx, wy, wr = 92, 106, 46
    p.pie(wx, wy, wr, wr, 200, 340, fill="#D64545", outline="#2F6B4F", width=5)
    p.pie(wx, wy - 2, wr * 0.82, wr * 0.82, 200, 340, fill="#F06A6A")
    for k in range(4):
        a = math.radians(232 + k * 26)
        p.ell(cx=wx + math.cos(a) * wr * 0.52, cy=wy + math.sin(a) * wr * 0.52, rx=2.6, ry=3.6, fill="#2B2622")
    # лимон и ягоды
    lx, ly, lr = 62, 438, 30
    p.ell(cx=lx, cy=ly, rx=lr, ry=lr, fill="#F2C14E", outline="#C99A2E", width=2)
    p.ell(cx=lx, cy=ly, rx=lr * 0.8, ry=lr * 0.8, fill="#FFF3C4")
    for k in range(8):
        a = k * math.pi / 4
        p.line([(lx, ly), (lx + math.cos(a) * lr * 0.72, ly + math.sin(a) * lr * 0.72)], fill="#E8B04B", width=2)
    for bx, by, br, col in ((520, 430, 13, "#D64545"), (492, 458, 10, "#B84F72"), (532, 466, 9, "#D64545")):
        _berry_p(p, bx, by, br, col)
    for x, y, ang in ((150, 72, -38), (526, 200, -120), (512, 360, -70)):
        _leaf_p(p, x, y, 66, 19, math.radians(ang), accent)


def _pattern_autumn(p, pal, accent):
    for x, y, ang, col in ((66, 88, 35, "#C96B4A"), (486, 78, 145, "#D9822B"),
                           (524, 232, 205, "#A8542B"), (54, 262, -25, "#E0A33A"),
                           (428, 448, -40, "#C96B4A"), (332, 68, 165, "#E0A33A")):
        _leaf_p(p, x, y, 70, 21, math.radians(ang), col)
    # тыква
    px, py, pr = 68, 462, 42
    for dx, col in ((-22, "#D9822B"), (22, "#D9822B"), (0, "#E89545")):
        p.ell(cx=px + dx, cy=py, rx=pr * 0.62, ry=pr, fill=col, outline="#A8542B", width=2)
    p.rect(px - 4, py - pr - 12, px + 4, py - pr + 6, fill="#5F7A3A")
    _leaf_p(p, px + 4, py - pr - 6, 26, 8, math.radians(-20), "#6E7A3A")
    # яблоки
    for ax, ay, ar, col in ((506, 440, 28, "#C94C4C"), (466, 478, 19, "#D9822B")):
        p.ell(cx=ax, cy=ay, rx=ar, ry=ar * 0.94, fill=col, outline=_mix(col, "#000000", 0.2), width=2)
        p.ell(cx=ax - ar * 0.3, cy=ay - ar * 0.32, rx=ar * 0.28, ry=ar * 0.20, fill=_mix(col, "#FFFFFF", 0.45))
        p.line([(ax, ay - ar * 0.86), (ax + 2, ay - ar * 1.22)], fill="#6B4A2A", width=3)
        _leaf_p(p, ax + 2, ay - ar * 1.12, ar * 0.5, ar * 0.15, math.radians(-28), "#6E7A3A")


def _pattern_easter(p, pal, accent):
    # вербные веточки
    for x, y, ln, ang, bud in ((536, 60, 200, 150, "#D9C7A8"), (506, 44, 160, 132, "#CFC0D9")):
        a = math.radians(ang)
        ex, ey = x + math.cos(a) * ln, y + math.sin(a) * ln
        p.line([(x, y), (ex, ey)], fill="#8A6A4A", width=3)
        for t in (0.3, 0.5, 0.68, 0.84, 0.96):
            bx, by = x + (ex - x) * t, y + (ey - y) * t
            p.ell(cx=bx, cy=by - 4, rx=7, ry=7, fill=bud, outline=_mix(bud, "#000000", 0.18), width=1.2)
    # крашенки внизу
    for ex, ey, col, light in ((70, 456, "#B84F72", "#F7D9E3"), (120, 480, "#6E9A4E", "#E3F0DC"),
                               (506, 474, "#D9822B", "#FBE3C4")):
        p.ell(cx=ex, cy=ey, rx=21, ry=27, fill=col, outline=_mix(col, "#000000", 0.22), width=2)
        for dy in (-10, 0, 10):
            p.arc(ex, ey + dy, 15, 6, 200, 340, fill=light, width=2.4)
        p.ell(cx=ex - 8, cy=ey - 12, rx=4, ry=5, fill=_mix(col, "#FFFFFF", 0.55))
    for x, y in ((220, 66), (306, 104), (388, 60), (452, 176)):
        p.ell(cx=x, cy=y, rx=3.8, ry=3.8, fill=pal["extra"])


def _pattern_feb23(p, pal, accent):
    _star5(p, 474, 96, 44, "#C94C4C", outline="#F2C14E", width=3)
    _star5(p, 520, 166, 20, "#F2C14E", outline="#B98C3A", width=2)
    p.line([(38, 74), (212, 94)], fill="#B84F5C", width=7)
    p.line([(38, 74), (128, 84)], fill="#F2C14E", width=3)
    for x, y, r in ((90, 226, 26), (520, 334, 24), (424, 60, 16), (42, 356, 16)):
        _snowflake(p, x, y, r, _mix(accent, "#FFFFFF", 0.35), width=2.4)
    for x, y in ((176, 48), (284, 66), (350, 130)):
        p.ell(cx=x, cy=y, rx=3.4, ry=3.4, fill="#C94C4C")


def _pattern_mar8(p, pal, accent):
    _tulip_p(p, 444, 238, 112, "#D06A92", accent)
    _tulip_p(p, 486, 224, 140, "#E08AA6", accent)
    _tulip_p(p, 524, 246, 106, "#F2C14E", accent)
    for x, y, r in ((70, 92, 28), (116, 446, 20), (518, 404, 19)):
        p.ell(cx=x, cy=y, rx=r, ry=r, fill=_mix("#D06A92", BG, 0.25))
        p.ell(cx=x - r * 0.45, cy=y - r * 0.35, rx=r * 0.32, ry=r * 0.32, fill=_mix("#D06A92", BG, 0.25))
        p.ell(cx=x + r * 0.45, cy=y - r * 0.35, rx=r * 0.32, ry=r * 0.32, fill=_mix("#D06A92", BG, 0.25))
        p.poly([(x - r * 0.74, y), (x + r * 0.74, y), (x, y + r * 0.86)], fill=_mix("#D06A92", BG, 0.25))
    for x, y in ((396, 66), (430, 52), (492, 68), (70, 188), (540, 118)):
        p.ell(cx=x, cy=y, rx=4.6, ry=4.6, fill="#F2C14E")


def _pattern_may(p, pal, accent):
    _sun_p(p, 484, 80, 34, "#F2C14E")
    # шампур
    p.line([(34, 146), (206, 62)], fill="#8A6A4A", width=3)
    for i in range(4):
        t = 0.2 + i * 0.2
        x, y = 34 + (206 - 34) * t, 146 + (62 - 146) * t
        col = ("#C96B4A", "#6E9A4E", "#D9822B", "#C94C4C")[i % 4]
        p.ell(cx=x, cy=y, rx=16, ry=12, fill=col, outline=_mix(col, "#000000", 0.22), width=1.6)
    lx, ly, lr = 64, 442, 27
    p.ell(cx=lx, cy=ly, rx=lr, ry=lr, fill="#F2C14E", outline="#C99A2E", width=2)
    p.ell(cx=lx, cy=ly, rx=lr * 0.78, ry=lr * 0.78, fill="#FFF3C4")
    for x, y, ang in ((484, 402, -70), (518, 322, -120), (228, 66, -35)):
        _leaf_p(p, x, y, 64, 18, math.radians(ang), accent)
    for x, y in ((442, 452), (476, 478), (330, 72)):
        _berry_p(p, x, y, 10, "#B84F72")


def _pattern_kreschenie(p, pal, accent):
    # прорубь
    p.ell(cx=142, cy=472, rx=128, ry=42, fill="#FFFFFF", outline=accent, width=2.5)
    p.ell(cx=142, cy=474, rx=106, ry=31, fill=_mix(pal["extra"], "#DCE8F3", 0.35))
    for i in range(3):
        p.arc(142, 472 + i * 4, 86, 24, 200, 340, fill="#FFFFFF", width=2.4)
    # крест над купелью (правый верх, чтобы герой его не перекрывал)
    cx, top, h = 476, 122, 156
    w = h * 0.055
    p.rect(cx - w, top, cx + w, top + h, fill="#FFF3D0", outline="#B9893E", width=2.4)
    p.rect(cx - h * 0.23, top + h * 0.27, cx + h * 0.23, top + h * 0.27 + w * 1.9,
           fill="#FFF3D0", outline="#B9893E", width=2.4)
    p.rect(cx - h * 0.13, top + h * 0.57, cx + h * 0.13, top + h * 0.57 + w * 1.5,
           fill="#FFF3D0", outline="#B9893E", width=2.4)
    p.line([(cx, top + h * 0.06), (cx, top + h * 0.22)], fill="#FFFFFF", width=2)
    for x, y, r in ((88, 86, 34), (500, 78, 24), (520, 190, 17)):
        _snowflake(p, x, y, r, _mix(accent, "#FFFFFF", 0.35), width=2.4)
    for x, y in ((260, 60), (348, 84), (380, 420)):
        p.ell(cx=x, cy=y, rx=3.6, ry=3.6, fill="#DCE8F3")


def _pattern_troitsa(p, pal, accent):
    _birch_branch(p, 16, 46, 250, math.radians(28), "#6E9A4E", "#3F7A3A")
    _birch_branch(p, 548, 70, 230, math.radians(150), "#6E9A4E", "#3F7A3A")
    _birch_branch(p, 470, 24, 170, math.radians(68), "#7AA85C", "#4F7A3A")
    _wreath_p(p, 82, 420, 44, "#6E9A4E", "#3F7A3A",
              ("#FFFFFF", "#F7EFD9", "#E08AA6", "#FFFFFF", "#F2C14E"))
    for x, y in ((268, 64), (344, 42), (220, 116), (510, 306)):
        p.ell(cx=x, cy=y, rx=4.2, ry=4.2, fill="#FFFFFF", outline=_mix(accent, "#FFFFFF", 0.3), width=1)


def _pattern_kupala(p, pal, accent):
    # костёр
    fx, fy = 456, 478
    p.line([(fx - 54, fy), (fx + 46, fy - 22)], fill="#6B4A2A", width=7)
    p.line([(fx - 46, fy - 22), (fx + 54, fy)], fill="#8A5A2E", width=7)
    p.poly([(fx, fy - 98), (fx + 24, fy - 52), (fx + 15, fy - 34), (fx, fy - 24),
            (fx - 15, fy - 34), (fx - 24, fy - 52)], fill="#D9822B")
    p.poly([(fx, fy - 76), (fx + 12, fy - 48), (fx, fy - 32), (fx - 12, fy - 48)], fill="#F2C14E")
    for x, y in ((392, 352), (500, 360), (424, 322), (540, 328)):
        p.ell(cx=x, cy=y, rx=3.8, ry=3.8, fill="#F2C14E")
    # венок
    _wreath_p(p, 434, 86, 40, "#4F7A3A", "#2F6B4F", ("#D64545", "#F2C14E", "#E08AA6", "#FFFFFF", "#D9822B"))
    # папоротник и волны
    for side in (-1, 1):
        _leaf_p(p, 56, 472, 112, 26, math.radians(-70 + side * 32), "#4F7A3A")
    for i in range(2):
        p.arc(76, 486 + i * 12, 70, 17, 200, 340, fill=_mix(accent, "#FFFFFF", 0.35), width=2.4)


def _pattern_pokrov(p, pal, accent):
    # платок-покров
    x, y, w, h = 430, 62, 168, 108
    fill = _mix(pal["soft"], pal["circle"], 0.35)
    pts = [(x - w * 0.50, y), (x, y - h * 0.18), (x + w * 0.50, y),
           (x + w * 0.36, y + h), (x, y + h * 1.12), (x - w * 0.36, y + h)]
    p.poly(pts, fill=fill, outline=accent, width=2.4)
    for i in range(4):
        t = -0.30 + i * 0.20
        cx, cy = x + w * t, y + h * 0.38 + (i % 2) * h * 0.16
        p.ell(cx=cx, cy=cy, rx=6, ry=6, fill=_mix(accent, fill, 0.35))
        _star5(p, cx + 16, cy + 22, 4.5, accent)
    for i in range(7):
        fx = x - w * 0.36 + i * (w * 0.72 / 6)
        fy = y + h * (1.12 - 0.10 * abs(i - 3) / 3)
        p.line([(fx, fy), (fx, fy + h * 0.12)], fill=accent, width=2)
    for x, y, r in ((82, 82, 32), (140, 132, 19), (264, 58, 15)):
        _snowflake(p, x, y, r, _mix("#9FB6C9", "#FFFFFF", 0.2), width=2.4)
    for x, y, ang, col in ((66, 448, -30, "#C96B4A"), (120, 488, 35, "#D9822B"), (504, 460, 150, "#A8542B")):
        _leaf_p(p, x, y, 62, 17, math.radians(ang), col)
    for x, y in ((320, 54), (528, 300), (220, 470)):
        p.ell(cx=x, cy=y, rx=3.6, ry=3.6, fill="#FFFFFF")


def _pattern_default(p, pal, accent):
    soft = _mix(accent, BG, 0.45)
    # ложка
    p.line([(40, 118), (104, 62)], fill=soft, width=5)
    p.ell(cx=118, cy=52, rx=20, ry=13, fill=soft)
    # травы и точки
    for x, y, ang in ((58, 466, -60), (516, 452, -110), (296, 52, -40)):
        _leaf_p(p, x, y, 66, 17, math.radians(ang), soft)
        _leaf_p(p, x, y, 52, 14, math.radians(ang + 42), _mix(accent, BG, 0.58))
    for i in range(6):
        x, y = 40 + (i * 103) % 490, 40 + (i * 97) % 420
        p.ell(cx=x, cy=y, rx=3.4, ry=3.4, fill=_mix(accent, BG, 0.52))


_PATTERNS = {
    "newyear": _pattern_newyear, "post_ny": _pattern_post_ny, "winter": _pattern_winter,
    "spring": _pattern_spring, "summer": _pattern_summer, "autumn": _pattern_autumn,
    "easter": _pattern_easter, "feb23": _pattern_feb23, "mar8": _pattern_mar8,
    "may": _pattern_may, "kreschenie": _pattern_kreschenie, "troitsa": _pattern_troitsa,
    "kupala": _pattern_kupala, "pokrov": _pattern_pokrov, "default": _pattern_default,
}


def _draw_pattern(tile, key, pal, accent):
    fn = _PATTERNS.get(key)
    if fn is None:
        return
    layer = _layer()
    fn(_Pen(layer), pal, accent)
    alpha = layer.getchannel("A").point(lambda v: v * 3 // 5)
    layer.putalpha(alpha)
    tile.alpha_composite(layer)


# ---------- общие детали блюд ----------

def _steam(tile, cx, top_y, height=126, spread=28, width=3.6, count=3, blur=1.8, color=(255, 253, 246, 175)):
    layer = _layer()
    p = _Pen(layer)
    for k in range(count):
        sx = cx + (k - (count - 1) / 2) * spread
        pts = []
        for t in range(9):
            yy = top_y + height * (1 - t / 8.0)
            pts.append((sx + math.sin(t * 0.82 + k * 1.3) * (10 + k * 2), yy))
        p.line(pts, fill=color, width=width)
    layer = layer.filter(ImageFilter.GaussianBlur(_q(blur)))
    tile.alpha_composite(layer)


def _berry(p, x, y, r, col="#C9484B", dark="#9E2F35", seeds=True):
    p.ell(cx=x, cy=y, rx=r, ry=r, fill=col, outline=dark, width=1.6)
    p.ell(cx=x - r * 0.30, cy=y - r * 0.35, rx=r * 0.30, ry=r * 0.24, fill=_mix(col, "#FFFFFF", 0.55))
    if seeds:
        for k in range(5):
            a = k * math.tau / 5 + 0.3
            p.ell(cx=x + math.cos(a) * r * 0.52, cy=y + math.sin(a) * r * 0.52,
                  rx=r * 0.14, ry=r * 0.11, fill=_mix(col, "#FFFFFF", 0.22))


def _mint(p, x, y, angle, size=34, color="#6F9A52"):
    _leaf_p(p, x, y, size, size * 0.30, angle, color, vein=False)
    p.line([(x, y), (x + math.cos(angle) * size * 0.74, y + math.sin(angle) * size * 0.74)],
           fill=_mix(color, "#FFFFFF", 0.35), width=max(1.4, size * 0.06))


def _sprig(p, x, y, length, angle, color="#5E8A48"):
    p.line([(x, y), (x + math.cos(angle) * length, y + math.sin(angle) * length)], fill=color, width=2.4)
    for t in (0.22, 0.40, 0.58, 0.76, 0.92):
        px, py = x + math.cos(angle) * length * t, y + math.sin(angle) * length * t
        for side in (-1, 1):
            _leaf_p(p, px, py, length * 0.24, length * 0.07, angle + side * 0.95, color, vein=False)


def _plate(p, cx, cy, rx=228, ry=58, base="#FBF3E4", rim="#E2C99F", inner="#FFF9EF", accent="#D6A858"):
    p.ell(cx=cx, cy=cy + 10, rx=rx, ry=ry, fill="#D9C3A2")
    p.ell(cx=cx, cy=cy, rx=rx, ry=ry, fill=base, outline=rim, width=2)
    p.ell(cx=cx, cy=cy - 2, rx=rx * 0.84, ry=ry * 0.76, fill=inner)
    p.ell(cx=cx, cy=cy - 2, rx=rx * 0.84, ry=ry * 0.76, fill=None, outline="#EAD9BE", width=1.6)
    p.arc(cx, cy, rx * 0.94, ry * 0.9, 200, 340, fill=accent, width=2.4)


def _wood_board(p, cx, cy, rx, ry, col="#D8B183", dark="#A9764A", light="#EAD0A8"):
    p.ell(cx=cx, cy=cy + 8, rx=rx * 1.01, ry=ry * 1.06, fill="#B58A5C")
    p.ell(cx=cx, cy=cy, rx=rx, ry=ry, fill=col, outline=dark, width=2.4)
    p.ell(cx=cx, cy=cy, rx=rx * 0.90, ry=ry * 0.86, fill=light)
    for k in (-0.5, -0.18, 0.16, 0.48):
        p.arc(cx, cy + k * ry * 0.6, rx * 0.72, ry * 0.5, 195, 345, fill=dark, width=1.4)


def _egg(p, x, y, rx, ry, col, light, dark, stripes=True):
    p.ell(cx=x, cy=y, rx=rx, ry=ry, fill=col, outline=dark, width=2)
    if stripes:
        for dy in (-ry * 0.42, 0.0, ry * 0.42):
            p.arc(x, y + dy, rx * 0.82, ry * 0.20, 200, 340, fill=light, width=2.2)
    else:
        for k in range(4):
            px = x + (-0.42 + 0.28 * k) * rx
            p.line([(px, y - ry * 0.5), (px, y + ry * 0.5)], fill=light, width=2)
    p.ell(cx=x - rx * 0.38, cy=y - ry * 0.42, rx=rx * 0.20, ry=ry * 0.14, fill=_mix(col, "#FFFFFF", 0.55))


def _bowl(p, cx, rim_y, rx, ry, fill="#F6EEE0", outline="#D9C5A8", depth=82, inner_fill="#E4D0AF",
          accent=None):
    """Чаша полусферой: тело, борт, внутренняя поверхность."""
    body = []
    for i in range(25):
        t = math.pi * i / 24
        body.append((cx + rx * math.cos(t), rim_y + depth * math.sin(t) ** 0.85))
    body += [(cx - rx, rim_y - 6), (cx + rx, rim_y - 6)]
    p.poly(body, fill=fill)
    shadow = []
    for i in range(13):
        t = math.pi * i / 12
        shadow.append((cx + rx * 0.98 * math.cos(t), rim_y + depth * math.sin(t) ** 0.85))
    shadow += [(cx + rx, rim_y - 6), (cx + rx * 0.15, rim_y - 6)]
    p.poly(shadow, fill=_mix(fill, "#8A6A48", 0.22))
    p.ell(cx=cx, cy=rim_y, rx=rx, ry=ry, fill="#F6EEE0", outline=outline, width=2.4)
    p.ell(cx=cx, cy=rim_y, rx=rx - 15, ry=ry - 8, fill=inner_fill)
    if accent:
        p.arc(cx, rim_y, rx - 3, ry - 2, 10, 170, fill=accent, width=2.6)


# ---------- текст и сборка карточки ----------

def _tile_canvas(key, pal):
    top, bottom = TILE_GRADIENTS.get(key, TILE_GRADIENTS["default"])
    tile = _vgradient(TW, TH, top, bottom).convert("RGBA")
    glow_base = "#F2C14E" if key == "newyear" else pal.get("soft", "#FFFFFF")
    _glow(tile, 330, 178, 330, 278, _mix(glow_base, "#FFFFFF", 0.45), alpha=0.38, power=2.0)
    return tile


def _draw_badge(d, x, y, text, accent, tint):
    f = _font(17, True)
    tw = d.textlength(text, font=f)
    x0, y0 = _q(x), _q(y)
    bw = int(round(tw + _q(42)))
    bh = _q(46)
    d.rounded_rectangle((x0, y0, x0 + bw, y0 + bh), radius=bh // 2, fill=tint,
                        outline=_mix(accent, "#FFFFFF", 0.55), width=max(1, _q(1.5)))
    r = _q(5)
    cx, cy = x0 + _q(20), y0 + bh // 2
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=accent)
    tb = d.textbbox((0, 0), text, font=f)
    th = tb[3] - tb[1]
    d.text((x0 + _q(32), y0 + (bh - th) // 2 - tb[1]), text, font=f, fill=accent)


def _draw_footer(d, accent, muted):
    y = _q(584)
    x = _q(70)
    r = _q(11)
    d.ellipse((x, y - r, x + 2 * r, y + r), fill=accent)
    d.ellipse((x + _q(5), y - _q(5), x + _q(15), y + _q(5)), fill="#FBF7F2")
    f1 = _font(21, True)
    t1 = "Кухонный помощник"
    b1 = d.textbbox((0, 0), t1, font=f1)
    d.text((x + _q(34), y - (b1[1] + b1[3]) // 2), t1, font=f1, fill=INK)
    tw = d.textlength(t1, font=f1)
    dx = x + _q(34) + tw + _q(16)
    d.ellipse((dx, y - _q(3), dx + _q(6), y + _q(3)), fill=accent)
    f2 = _font(18)
    t2 = "menu.ymayaka.ru"
    b2 = d.textbbox((0, 0), t2, font=f2)
    d.text((dx + _q(16), y - (b2[1] + b2[3]) // 2), t2, font=f2, fill=muted)


def _fit_title(d, title, max_w, sizes=(112, 100, 90, 80, 72, 64, 56, 48, 42), max_lines=2):
    """Подобрать размер так, чтобы каждая строка (даже одно длинное слово) влезала в max_w."""
    text = title or ""
    for s in sizes:
        f = cards._font(_q(s), True)
        lines = cards._wrap(d, text, f, max_w)
        if len(lines) <= max_lines and all(d.textlength(ln, font=f) <= max_w for ln in lines):
            return _q(s), lines
    for s in range(sizes[-1] - 2, 17, -2):
        f = cards._font(_q(s), True)
        lines = cards._wrap(d, text, f, max_w)
        if len(lines) <= max_lines and all(d.textlength(ln, font=f) <= max_w for ln in lines):
            return _q(s), lines
    f = cards._font(_q(18), True)
    wrapped = cards._wrap(d, text, f, max_w)
    lines = wrapped[:max_lines]
    if not lines:
        lines = [""]
    if len(wrapped) > max_lines or any(d.textlength(ln, font=f) > max_w for ln in lines):
        last = lines[-1].rstrip()
        while last and d.textlength(last + "…", font=f) > max_w:
            last = last[:-1].rstrip()
        lines[-1] = last + "…"
    return _q(18), lines


def _draw_text_block(im, title, period, accent, tint, badge=BADGE_TEXT):
    d = ImageDraw.Draw(im)
    x = 72
    _draw_badge(d, x, 64, badge or BADGE_TEXT, accent, tint)
    max_w = _q(TILE_X - x - 36)
    fsize, lines = _fit_title(d, title, max_w)
    tf = cards._font(fsize, True)
    y = _q(150)
    for ln in lines:
        d.text((_q(x - 2), y), ln, font=tf, fill=INK)
        y += int(fsize * 1.04)
    y += _q(12)
    d.rounded_rectangle((_q(x), y, _q(x + 74), y + _q(8)), radius=_q(4), fill=accent)
    py = y + _q(24)
    pf = _font(34, True)
    max_pw = _q(TILE_X - x - 24)
    if d.textlength(period, font=pf) > max_pw:
        for s in (34, 30, 26, 23, 20):
            pf = _font(s, True)
            if d.textlength(period, font=pf) <= max_pw:
                break
    d.text((_q(x), py), period, font=pf, fill=accent)
    _draw_footer(d, accent, _mix(accent, "#2B2622", 0.35))


def group_card(type_title, period, *, style="default", period_code="", variant="",
               size=(1200, 630), badge=BADGE_TEXT):
    """PNG-обложка 1200×630 для группы «период × тип блюда» (детерминированно)."""
    key, pal, accent, tint = _theme(style, period_code)
    base = _make_base(accent)
    _tile_shadow(base)
    tile = _tile_canvas(key, pal)
    if key == "maslenitsa":
        _decor_maslenitsa(tile)
    elif key == "rozhestvo":
        _decor_rozhestvo(tile)
    else:
        _draw_pattern(tile, key, pal, accent)
    code = cards.dish_code(type_title) or cards.dish_code(variant) or ""
    hero = _HEROES.get(code) or _HEROES["горячее"]
    hero(tile, pal, accent)
    _finish_tile(base, tile)
    im = base.convert("RGB")
    _draw_text_block(im, type_title or "Рецепт дня", period or "", accent, tint, badge)
    if im.size != tuple(size):
        im = im.resize(tuple(size), Image.LANCZOS)
    out = io.BytesIO()
    im.save(out, "PNG")
    return out.getvalue()


# ---------- утверждённые прототипы: Масленица и Рождество ----------

def _decor_maslenitsa(tile):
    """Солнце, рушник-ромбы и искры плитки Масленицы (локальные координаты)."""
    orn = _layer()
    p = _Pen(orn)
    for i in range(12):
        cx = 34 + i * 44
        cy = 488 - (i % 2) * 9
        rr = 6
        col = (196, 90, 56, 115) if i % 2 == 0 else (122, 154, 78, 115)
        p.poly([(cx, cy - rr), (cx + rr, cy), (cx, cy + rr), (cx - rr, cy)], fill=col)
        p.ell(cx=cx, cy=cy, rx=2, ry=2, fill=(255, 247, 232, 190))
    for cx, cy, rr in ((59, 67, 7), (104, 100, 5), (54, 124, 4), (149, 54, 4)):
        col = (196, 90, 56, 120) if rr > 4 else (217, 154, 59, 135)
        p.poly([(cx, cy - rr), (cx + rr, cy), (cx, cy + rr), (cx - rr, cy)], fill=col)
    tile.alpha_composite(orn)
    # солнце за блинами
    sx, sy = 414, 130
    _glow(tile, sx, sy, 150, 150, "#F4C35C", alpha=0.50)
    sun = _layer()
    sp = _Pen(sun)
    for k in range(12):
        a = k * math.pi / 6 + 0.12
        r1, r2 = 64, (84 if k % 2 == 0 else 76)
        sp.line([(sx + math.cos(a) * r1, sy + math.sin(a) * r1),
                 (sx + math.cos(a) * r2, sy + math.sin(a) * r2)],
                fill=(217, 146, 43, 190), width=5)
    sp.ell(cx=sx, cy=sy, rx=46, ry=46, fill=(242, 193, 78, 235))
    sp.ell(cx=sx, cy=sy, rx=34, ry=34, fill=(248, 210, 108, 255))
    tile.alpha_composite(sun)


def _tile_bliny(tile, pal, accent):
    cx, plate_y = 280, 438
    _soft_ellipse(tile, cx, plate_y + 20, 248, 42, (101, 65, 28, 70), 16)
    art = _layer()
    p = _Pen(art)
    # тарелка
    p.ell(cx=cx, cy=plate_y + 10, rx=242, ry=62, fill="#D9C3A2")
    p.ell(cx=cx, cy=plate_y, rx=242, ry=62, fill="#FBF3E4", outline="#E2C99F", width=2)
    p.ell(cx=cx, cy=plate_y - 2, rx=205, ry=48, fill="#FFF9EF", outline="#EAD9BE", width=2)
    p.arc(cx, plate_y, 232, 55, 200, 340, fill="#D6A858", width=3)
    # стопка блинов
    layers = 8
    base_y = 400
    for i in range(layers):
        yy = base_y - i * 21
        rx = 152 - i * 2.2
        ry = 32
        jitter = 4 if i % 2 == 0 else -4
        p.rect(cx - rx + jitter, yy - 4, cx + rx + jitter, yy + 24, r=14,
               fill=_mix("#D9983E", "#B97828", 0.10))
        p.ell(cx=cx + jitter, cy=yy + 14, rx=rx, ry=ry - 6, fill="#CC8A34")
        p.ell(cx=cx + jitter, cy=yy, rx=rx, ry=ry, fill="#E7AE52", outline="#D4953C", width=2)
        p.ell(cx=cx - rx * 0.05 + jitter, cy=yy - 3, rx=rx * 0.92, ry=ry * 0.86, fill="#F3C56C")
        p.ell(cx=cx - rx * 0.18 + jitter, cy=yy - 8, rx=rx * 0.62, ry=ry * 0.42, fill="#F9DC98")
        for k in range(3):
            rr = 10
            px = cx + jitter + (k - 1) * 56 + (i % 3) * 7
            py = yy + 6 + (k % 2) * 4
            p.ell(cx=px, cy=py, rx=rr, ry=rr * 0.5, fill=_mix("#F3C56C", "#D4953C", 0.30))
    top_y = base_y - (layers - 1) * 21
    # сироп
    syrup = "#C97A26"
    p.line([(cx - 108, top_y + 6), (cx - 76, top_y - 8), (cx - 34, top_y),
            (cx + 8, top_y - 12), (cx + 52, top_y - 2), (cx + 96, top_y - 14)], fill=syrup, width=13)
    for dx, ln in ((-78, 34), (-16, 52), (54, 28), (100, 20)):
        x = cx + dx
        p.line([(x, top_y + 2), (x + 3, top_y + ln)], fill=syrup, width=8)
        p.ell(cx=x + 3, cy=top_y + ln, rx=5, ry=5, fill=syrup)
    p.line([(cx - 62, top_y - 4), (cx - 38, top_y - 6)], fill="#F2C57A", width=4)
    p.line([(cx + 22, top_y - 8), (cx + 48, top_y - 7)], fill="#F2C57A", width=4)
    # масло
    bx, by = cx - 18, top_y - 32
    p.rect(bx - 28, by - 16, bx + 28, by + 14, r=7, fill="#FFE08A", outline="#E9BE5A", width=2)
    p.rect(bx - 22, by - 12, bx + 18, by + 4, r=5, fill="#FFEFA9")
    p.line([(bx - 12, by - 8), (bx + 6, by - 8)], fill="#FFF9DD", width=3)
    # ягоды
    for bx_, by_, br, col, dk in ((cx - 88, top_y - 8, 24, "#C9484B", "#9E2F35"),
                                  (cx - 52, top_y - 22, 19, "#D4565A", "#A8353A"),
                                  (cx + 62, top_y - 10, 22, "#C9484B", "#9E2F35")):
        p.ell(cx=bx_, cy=by_, rx=br, ry=br, fill=col, outline=dk, width=2)
        p.ell(cx=bx_ - br * 0.30, cy=by_ - br * 0.35, rx=br * 0.30, ry=br * 0.24,
              fill=_mix(col, "#FFFFFF", 0.55))
        p.ell(cx=bx_, cy=by_, rx=br * 0.55, ry=br * 0.55, fill=_mix(col, dk, 0.10))
        for k in range(6):
            a = k * math.pi / 3
            p.ell(cx=bx_ + math.cos(a) * br * 0.55, cy=by_ + math.sin(a) * br * 0.55,
                  rx=4, ry=4, fill=_mix(col, "#FFFFFF", 0.22))
    # мята
    p.poly([(cx + 44, top_y - 27), (cx + 70, top_y - 49), (cx + 92, top_y - 33),
            (cx + 72, top_y - 19)], fill="#6F9A52")
    p.line([(cx + 48, top_y - 28), (cx + 86, top_y - 36)], fill="#8FB56E", width=3)
    tile.alpha_composite(art)
    # пар
    steam = _layer()
    sp = _Pen(steam)
    for k, (sx_, amp, top) in enumerate(((cx - 58, 16, 262), (cx - 2, 14, 244), (cx + 54, 16, 262))):
        pts = []
        for t in range(9):
            yy = top + 10 - t * 19
            pts.append((sx_ + math.sin(t * 0.82 + k) * amp, yy))
        sp.line(pts, fill=(255, 253, 246, 160), width=7)
    steam = steam.filter(ImageFilter.GaussianBlur(_q(3.5)))
    tile.alpha_composite(steam)


def _decor_rozhestvo(tile):
    """Звёзды, Вифлеемская звезда и еловые ветви плитки Рождества."""
    rng = random.Random(11)
    stars = _layer()
    sp = _Pen(stars)
    for _ in range(46):
        x = rng.randint(34, 534)
        y = rng.randint(32, 502)
        r = rng.choice((1.6, 2.0, 2.6, 3.0))
        a = rng.randint(70, 170)
        sp.ell(cx=x, cy=y, rx=r, ry=r, fill=(255, 255, 255, a))
    for _ in range(5):
        x, y = rng.randint(54, 494), rng.randint(52, 462)
        r = 7
        sp.line([(x - r, y), (x + r, y)], fill=(255, 255, 255, 170), width=1.6)
        sp.line([(x, y - r), (x, y + r)], fill=(255, 255, 255, 170), width=1.6)
    tile.alpha_composite(stars)
    sx, sy = 429, 132
    _glow(tile, sx, sy, 180, 180, "#F4D071", alpha=0.45)
    glow = _layer()
    ImageDraw.Draw(glow).ellipse((_q(sx - 52), _q(sy - 52), _q(sx + 52), _q(sy + 52)),
                                 fill=(246, 204, 104, 110))
    glow = glow.filter(ImageFilter.GaussianBlur(_q(22)))
    tile.alpha_composite(glow)
    star = _layer()
    sp = _Pen(star)
    for k in range(8):
        a = k * math.pi / 4 - math.pi / 2
        long_ray = (k % 2 == 0)
        r = 64 if long_ray else 42
        r0 = 13
        perp = a + math.pi / 2
        w1 = 10 if long_ray else 7
        p0 = (sx + math.cos(a) * r, sy + math.sin(a) * r)
        p1 = (sx + math.cos(a) * r0 + math.cos(perp) * w1, sy + math.sin(a) * r0 + math.sin(perp) * w1)
        p2 = (sx + math.cos(a) * r0 - math.cos(perp) * w1, sy + math.sin(a) * r0 - math.sin(perp) * w1)
        sp.poly([p0, p1, (sx, sy), p2], fill=(242, 190, 80, 235) if long_ray else (250, 222, 140, 235))
    sp.ell(cx=sx, cy=sy, rx=8, ry=8, fill=(255, 244, 200, 255))
    tile.alpha_composite(star)
    pines = _layer()
    pp = _Pen(pines)
    _pine_branch(pp, 12, 50, 190, math.radians(26), (56, 92, 80, 180), needles=15)
    _pine_branch(pp, 554, 492, 180, math.radians(206), (56, 92, 80, 170), needles=14)
    tile.alpha_composite(pines)


def _tile_sochivo(tile, pal, accent):
    bx, by = 256, 364
    rx, ry = 196, 52
    _soft_ellipse(tile, 269, 472, 235, 40, (56, 68, 112, 70), 18)
    # свеча слева
    cx_, cy_ = 82, 300
    _glow(tile, cx_, cy_ - 38, 120, 120, "#F5C868", alpha=0.45)
    art = _layer()
    p = _Pen(art)
    p.ell(cx=cx_, cy=cy_ + 101, rx=50, ry=13, fill="#B9863A")
    p.ell(cx=cx_, cy=cy_ + 93, rx=42, ry=11, fill="#E0B45A")
    p.rect(cx_ - 30, cy_ + 70, cx_ + 30, cy_ + 96, r=6, fill="#C79746")
    p.rect(cx_ - 20, cy_ - 10, cx_ + 20, cy_ + 80, r=8, fill="#FFF5DF")
    p.rect(cx_ - 20, cy_ - 10, cx_ - 4, cy_ + 80, r=8, fill="#FFFBF2")
    p.ell(cx=cx_, cy=cy_ - 10, rx=20, ry=8, fill="#F3E2C4")
    p.line([(cx_, cy_ - 16), (cx_, cy_ - 26)], fill="#4B3A2C", width=3)
    p.poly([(cx_, cy_ - 64), (cx_ + 13, cy_ - 38), (cx_, cy_ - 24), (cx_ - 13, cy_ - 38)], fill="#E8912B")
    p.poly([(cx_, cy_ - 54), (cx_ + 8, cy_ - 36), (cx_, cy_ - 26), (cx_ - 8, cy_ - 36)], fill="#F6C85A")
    p.ell(cx=cx_, cy=cy_ - 34, rx=4, ry=6, fill="#FFF4C8")
    # чаша с сочивом
    _bowl(p, bx, by, rx, ry, fill="#EFE4D2", outline="#D9C5A8", depth=96,
          inner_fill="#E4D0AF", accent="#3E4E8A")
    p.ell(cx=bx, cy=by - 4, rx=rx - 22, ry=ry - 13, fill="#D8B476")
    rng2 = random.Random(5)
    colors = ("#E7C88C", "#D5AC6A", "#F0D7A4", "#C79A58", "#E0BD7A", "#B98B4E")
    for _ in range(430):
        ang = rng2.uniform(0, math.tau)
        rad = rng2.random() ** 0.5
        gx = bx + math.cos(ang) * rad * (rx - 32)
        gy = by - 4 + math.sin(ang) * rad * (ry - 20)
        gw, gh = rng2.uniform(6, 10), rng2.uniform(5, 8)
        col = rng2.choice(colors)
        p.ell(cx=gx, cy=gy, rx=gw, ry=gh, fill=col, outline=_mix(col, "#6B4A2A", 0.12), width=0.6)
        if rng2.random() < 0.25:
            p.ell(cx=gx - gw * 0.25, cy=gy - gh * 0.2, rx=gw * 0.5, ry=gh * 0.4,
                  fill=_mix(col, "#FFFFFF", 0.25))
    tile.alpha_composite(art)
    # блик-мёд
    sheen = _layer()
    sph = _Pen(sheen)
    sph.arc(bx - 10, by + 4, rx - 65, ry - 8, 205, 320, fill=(255, 238, 178, 190), width=7)
    sheen = sheen.filter(ImageFilter.GaussianBlur(_q(2)))
    tile.alpha_composite(sheen)
    # орехи, курага, изюм, мак
    top = _layer()
    p = _Pen(top)
    for x, y, r in ((bx - 72, by - 22, 20), (bx + 72, by - 16, 22), (bx + 18, by - 34, 18)):
        p.ell(cx=x, cy=y, rx=r, ry=r * 0.82, fill="#C99A5E", outline="#9B6B34", width=2)
        p.arc(x - r * 0.20, y, r * 0.35, r * 0.70, 80, 280, fill="#8A5C2A", width=2.6)
        p.arc(x + r * 0.30, y, r * 0.35, r * 0.70, 260, 100, fill="#8A5C2A", width=2.6)
        p.ell(cx=x - r * 0.30, cy=y - r * 0.35, rx=r * 0.25, ry=r * 0.20, fill="#E3BE8A")
    for x, y, r in ((bx - 102, by + 2, 15), (bx + 110, by - 26, 13), (bx - 18, by - 18, 14)):
        p.ell(cx=x, cy=y, rx=r, ry=r * 0.62, fill="#D98A3C", outline="#A95F22", width=2)
        p.ell(cx=x - r * 0.28, cy=y - r * 0.24, rx=r * 0.24, ry=r * 0.15, fill="#F1C58F")
    for x, y, r in ((bx - 132, by - 16, 9), (bx + 40, by + 6, 8), (bx + 128, by + 4, 9)):
        p.ell(cx=x, cy=y, rx=r, ry=r * 0.8, fill="#5D3A57", outline="#3E2439", width=1.5)
        p.ell(cx=x - r * 0.25, cy=y - r * 0.2, rx=r * 0.25, ry=r * 0.2, fill="#8A6A84")
    for _ in range(40):
        ang = rng2.uniform(0, math.tau)
        rad = rng2.random() ** 0.5
        px = bx + math.cos(ang) * rad * (rx - 48)
        py = by - 2 + math.sin(ang) * rad * (ry - 28)
        p.ell(cx=px, cy=py, rx=2.2, ry=2.2, fill="#3C3028")
    tile.alpha_composite(top)
    # деревянная ложка
    spoon = _layer()
    sp = _Pen(spoon)
    x0, y0 = bx + 72, by - 6
    x1, y1 = bx + 235, by - 92
    sp.line([(x0, y0), (x1, y1)], fill="#8B5E37", width=16)
    sp.line([(x0 + 3, y0 - 1), (x1 - 2, y1 + 1)], fill="#B9824F", width=8)
    sp.ell(cx=x0, cy=y0, rx=24, ry=14, fill="#9B6A3E", outline="#7A5030", width=2)
    tile.alpha_composite(spoon)
    _steam(tile, bx, by - 138, height=96, spread=44, width=3.4, blur=2.0, color=(255, 253, 246, 110))


# ---------- герои: выпечка, блины, праздничные блюда ----------

def _cylinder(p, x, y, rx, ry, h, side, top, outline=None, hi=None, shade=None):
    """Толстая «шайба»/стопка: нижний эллипс, боковина, верхний эллипс."""
    p.ell(cx=x, cy=y + h, rx=rx, ry=ry, fill=shade or _mix(side, "#000000", 0.12))
    p.rect(x - rx, y, x + rx, y + h, fill=side)
    if shade:
        p.ell(cx=x + rx * 0.52, cy=y + h * 0.55, rx=rx * 0.44, ry=ry * 0.9, fill=shade)
    p.ell(cx=x, cy=y, rx=rx, ry=ry, fill=top, outline=outline, width=2 if outline else 0)
    if hi:
        p.ell(cx=x - rx * 0.08, cy=y - ry * 0.12, rx=rx * 0.80, ry=ry * 0.74, fill=hi)


def _tile_oladyi(tile, pal, accent):
    cx, cy = 282, 438
    _soft_ellipse(tile, cx, cy + 16, 230, 42, (101, 65, 28, 68), 14)
    art = _layer()
    p = _Pen(art)
    _plate(p, cx, cy, 228, 58)
    for ox, oy, rx, ry, h in ((238, 346, 68, 34, 26), (332, 350, 64, 32, 24),
                              (276, 396, 76, 38, 30), (358, 404, 56, 28, 22)):
        _cylinder(p, ox, oy, rx, ry, h, "#C9862F", "#F2BE62", outline="#D99A3C",
                  hi="#FAD68C", shade="#B87828")
        for k in range(4):
            bx = ox - rx * 0.52 + k * rx * 0.34
            by = oy + 2 + (k % 2) * 6
            p.ell(cx=bx, cy=by, rx=rx * 0.12, ry=ry * 0.18, fill="#DCA24A")
        p.arc(ox, oy + 2, rx * 0.7, ry * 0.72, 200, 340, fill="#FBE2AC", width=2.4)
    # сметана и ягоды на переднем оладье
    for sx, sy, srx, sry in ((270, 382, 44, 16), (300, 390, 36, 13), (286, 372, 26, 11)):
        p.ell(cx=sx, cy=sy, rx=srx, ry=sry, fill="#FFFDF6", outline="#E8D9C4", width=1.6)
    p.ell(cx=278, cy=374, rx=16, ry=6, fill="#FFFFFF")
    for bx_, by_, br, col, dk in ((318, 380, 15, "#C9484B", "#9E2F35"), (342, 388, 12, "#D4565A", "#A8353A"),
                                  (246, 386, 13, "#B84F72", "#8E3A57")):
        _berry(p, bx_, by_, br, col, dk)
    _mint(p, 300, 362, math.radians(-42), 32)
    p.poly([(292, 364), (310, 344), (328, 358), (312, 368)], fill="#6F9A52")
    p.line([(296, 362), (322, 355)], fill="#8FB56E", width=2.4)
    # сиропные потёки
    p.line([(250, 398), (254, 420), (262, 428)], fill="#C97A26", width=6)
    p.line([(322, 412), (328, 438), (338, 444)], fill="#C97A26", width=6)
    tile.alpha_composite(art)
    _steam(tile, cx, 198, height=112, spread=36, width=3.8, blur=2.0, color=(255, 253, 246, 150))


def _tile_syrniki(tile, pal, accent):
    cx, cy = 282, 438
    _soft_ellipse(tile, cx, cy + 16, 226, 42, (101, 65, 28, 68), 14)
    art = _layer()
    p = _Pen(art)
    _plate(p, cx, cy, 224, 56)
    for ox, oy, rx, ry, h in ((232, 356, 74, 36, 32), (332, 366, 68, 34, 28),
                              (282, 402, 82, 38, 34)):
        _cylinder(p, ox, oy, rx, ry, h, "#C68B42", "#F4D28A", outline="#C78A3A",
                  hi="#F9E3B0", shade="#B47A34")
        p.ell(cx=ox - rx * 0.10, cy=oy - ry * 0.05, rx=rx * 0.56, ry=ry * 0.54, fill="#E2AA52")
        p.ell(cx=ox - rx * 0.16, cy=oy - ry * 0.10, rx=rx * 0.34, ry=ry * 0.30, fill="#F8DDA2")
    # сметана на переднем сырнике
    for sx, sy, srx, sry in ((272, 388, 44, 16), (302, 396, 34, 13), (286, 378, 24, 10)):
        p.ell(cx=sx, cy=sy, rx=srx, ry=sry, fill="#FFFEF8", outline="#E7DAC6", width=1.6)
    p.arc(288, 398, 42, 40, 40, 300, fill="#C97A26", width=5)
    for bx_, by_, br, col, dk in ((238, 396, 13, "#4A3E70", "#2D2448"), (256, 410, 11, "#5A4C84", "#2D2448"),
                                  (346, 402, 14, "#C9484B", "#9E2F35"), (366, 388, 11, "#D4565A", "#A8353A")):
        _berry(p, bx_, by_, br, col, dk)
    _mint(p, 322, 372, math.radians(-38), 30)
    for dx, dy in ((210, 360), (382, 352), (250, 330), (316, 336)):
        p.ell(cx=dx, cy=dy, rx=2.4, ry=2.4, fill="#FFFFFF")
    tile.alpha_composite(art)
    _steam(tile, cx, 204, height=110, spread=34, width=3.6, blur=2.0, color=(255, 253, 246, 145))


def _tile_nachinki(tile, pal, accent):
    cx, cy = 282, 438
    _soft_ellipse(tile, cx, cy + 14, 226, 42, (101, 65, 28, 62), 14)
    art = _layer()
    p = _Pen(art)
    _plate(p, cx, cy, 226, 56)
    bowls = ((186, 350, "#FFFDF6", "#E3D6C0", "curd"),
             (378, 352, "#A83246", "#7A2034", "jam"),
             (282, 404, "#E3B24E", "#B9822E", "apple"))
    for bx, by, fill_c, inner_c, kind in bowls:
        _soft_ellipse(tile, bx, by + 40, 80, 18, (90, 62, 34, 60), 8)
        _bowl(p, bx, by, 76, 24, fill="#F7F1E6", outline="#CFC0AA", depth=42,
              inner_fill=inner_c, accent=accent)
        if kind == "curd":
            for dx, dy, r in ((-26, -2, 15), (2, -7, 17), (28, -2, 14), (-8, 4, 13), (16, 5, 12)):
                p.ell(cx=bx + dx, cy=by + dy, rx=r, ry=r * 0.62, fill=fill_c, outline="#E3D6C0", width=1.2)
            for _ in range(14):
                rng = random.Random(31 + _)
                p.ell(cx=bx + rng.randint(-34, 34), cy=by - rng.randint(0, 12), rx=2.4, ry=1.8,
                      fill="#5E8A48")
        elif kind == "jam":
            p.ell(cx=bx, cy=by - 2, rx=58, ry=15, fill=fill_c)
            p.ell(cx=bx - 14, cy=by - 7, rx=24, ry=6, fill="#C4485C")
            for dx, dy, br, col in ((-28, -4, 9, "#C9484B"), (4, -9, 10, "#B6374B"), (30, -3, 8, "#D4565A")):
                _berry(p, bx + dx, by + dy, br, col, "#7A2034", seeds=False)
        else:
            for dx, dy, r, col in ((-30, -2, 14, "#D9953E"), (0, -8, 16, "#E7AE52"), (30, -2, 14, "#D08A38"),
                                   (-12, 4, 12, "#E0A344"), (16, 5, 12, "#E7AE52")):
                p.ell(cx=bx + dx, cy=by + dy, rx=r, ry=r * 0.66, fill=col, outline="#B9822E", width=1.4)
                p.ell(cx=bx + dx - 4, cy=by + dy - 3, rx=r * 0.36, ry=r * 0.22, fill="#F8DDA2")
            p.line([(bx - 20, by - 12), (bx - 8, by - 20), (bx + 8, by - 16)], fill="#7A5030", width=2.4)
    # ложка и зелень
    p.line([(398, 356), (472, 286)], fill="#B9824F", width=9)
    p.ell(cx=392, cy=362, rx=20, ry=12, fill="#C99A5E", outline="#9B6B34", width=2)
    _mint(p, 150, 292, math.radians(-46), 34)
    for dx, dy in ((154, 402), (410, 406), (286, 298)):
        p.ell(cx=dx, cy=dy, rx=3.2, ry=3.2, fill=accent)
    tile.alpha_composite(art)


def _tile_vypechka(tile, pal, accent):
    cx, cy = 282, 438
    _soft_ellipse(tile, cx, cy + 16, 224, 42, (101, 65, 28, 68), 14)
    art = _layer()
    p = _Pen(art)
    _plate(p, cx, cy, 224, 56)
    # круассан слева
    for i in range(5):
        t = i / 4.0
        bx = 172 + t * 96
        by = 388 - math.sin(t * math.pi) * 74
        rr = 20 + math.sin(t * math.pi) * 16
        p.ell(cx=bx, cy=by + 14, rx=rr, ry=rr * 0.62, fill="#C68838")
        p.ell(cx=bx, cy=by, rx=rr, ry=rr * 0.72, fill="#E8B25A", outline="#C68838", width=1.6)
        p.ell(cx=bx - rr * 0.15, cy=by - rr * 0.12, rx=rr * 0.55, ry=rr * 0.38, fill="#F6D28C")
    # две плюшки-завитушки
    for bx, by, r in ((312, 366, 60), (272, 408, 64)):
        p.ell(cx=bx, cy=by + 24, rx=r, ry=r * 0.42, fill="#B97828")
        p.ell(cx=bx, cy=by + 10, rx=r, ry=r * 0.62, fill="#D99844")
        p.ell(cx=bx, cy=by, rx=r, ry=r * 0.60, fill="#EAB862", outline="#C68838", width=2)
        p.ell(cx=bx - r * 0.10, cy=by - r * 0.08, rx=r * 0.78, ry=r * 0.44, fill="#F6D28C")
        for rr, col in ((0.62, "#C98A3E"), (0.42, "#FFFFFF"), (0.22, "#C98A3E")):
            p.arc(bx, by - 2, r * rr, r * 0.52 * rr, 170, 430, fill=col, width=3.2)
        for k in range(7):
            a = k * math.tau / 7 + bx
            p.ell(cx=bx + math.cos(a) * r * 0.45, cy=by + math.sin(a) * r * 0.26,
                  rx=2.6, ry=2.6, fill="#FFFDF6")
    _mint(p, 356, 336, math.radians(-40), 28)
    for dx, dy in ((208, 316), (238, 300), (392, 390), (170, 394)):
        p.ell(cx=dx, cy=dy, rx=2.2, ry=2.2, fill="#FFFFFF")
    tile.alpha_composite(art)
    _steam(tile, 300, 186, height=108, spread=36, width=3.6, blur=2.0, color=(255, 253, 246, 145))


def _lattice_pie(p, cx, cy, rx, ry, side="#C58A3E", top="#E7B45E", filling="#B85A3A",
                 rim="#F0C57A", outline="#C98A3E", strips=6):
    """Закрытый пирог с решёткой (перспективный эллипс сверху)."""
    h = 56
    p.ell(cx=cx, cy=cy + h, rx=rx, ry=ry, fill=side)
    p.rect(cx - rx, cy, cx + rx, cy + h, fill=side)
    p.ell(cx=cx, cy=cy + h, rx=rx * 0.98, ry=ry, fill=side)
    p.ell(cx=cx, cy=cy, rx=rx, ry=ry, fill=top, outline=outline, width=2)
    irx, iry = rx * 0.80, ry * 0.70
    p.ell(cx=cx, cy=cy, rx=irx, ry=iry, fill=filling, outline=_mix(filling, "#000000", 0.25), width=2)
    for i in range(strips):
        t = (i + 0.5) / strips * 2 - 1
        x = cx + t * irx * 0.92
        p.line([(x - irx * 0.55, cy - iry), (x + irx * 0.55, cy + iry)], fill="#EFC172", width=9)
    for i in range(strips):
        t = (i + 0.5) / strips * 2 - 1
        x = cx + t * irx * 0.92
        p.line([(x + irx * 0.55, cy - iry), (x - irx * 0.55, cy + iry)], fill="#F3CE86", width=8)
    p.ell(cx=cx, cy=cy, rx=rx, ry=ry, fill=None, outline=top, width=16)
    p.ell(cx=cx, cy=cy, rx=rx, ry=ry, fill=None, outline=outline, width=2.4)
    # косичка по борту
    for k in range(26):
        a = k * math.tau / 26
        px, py = cx + math.cos(a) * rx * 1.01, cy + math.sin(a) * ry * 1.01
        p.ell(cx=px, cy=py, rx=8.5, ry=6.2, fill=rim, outline=outline, width=1.2)
        p.ell(cx=px - 2, cy=py - 1.6, rx=4, ry=2.4, fill="#FBE2AC")
    p.arc(cx, cy + h, rx * 0.92, ry * 0.72, 20, 160, fill=_mix(side, "#000000", 0.2), width=2.4)


def _tile_pirog(tile, pal, accent):
    cx, cy = 282, 438
    _soft_ellipse(tile, cx, cy + 12, 232, 40, (101, 65, 28, 68), 14)
    art = _layer()
    p = _Pen(art)
    _plate(p, cx, cy, 230, 56)
    _lattice_pie(p, cx, 352, 178, 56)
    # пар и украшения
    p.ell(cx=206, cy=436, rx=16, ry=8, fill="#F7E3B8", outline="#D9B36A", width=1.4)
    p.ell(cx=64, cy=404, rx=12, ry=12, fill="#FFFDF6", outline="#E7DAC6", width=1.4)
    _mint(p, 386, 410, math.radians(-32), 32)
    for dx, dy, br, col, dk in ((330, 428, 12, "#C9484B", "#9E2F35"), (356, 424, 10, "#D4565A", "#A8353A")):
        _berry(p, dx, dy, br, col, dk)
    tile.alpha_composite(art)
    _steam(tile, cx, 230, height=104, spread=38, width=3.6, blur=2.0, color=(255, 253, 246, 140))


def _tile_yagodny_pirog(tile, pal, accent):
    cx, cy = 282, 438
    _soft_ellipse(tile, cx, cy + 12, 232, 40, (101, 65, 28, 68), 14)
    art = _layer()
    p = _Pen(art)
    _plate(p, cx, cy, 230, 56)
    # открытый ягодный тарт: корж, бортик, горка ягод
    h = 50
    p.ell(cx=cx, cy=392 + h, rx=182, ry=52, fill="#C0863C")
    p.rect(cx - 182, 392, cx + 182, 392 + h, fill="#C0863C")
    p.ell(cx=cx, cy=392, rx=182, ry=52, fill="#E9B45E", outline="#C98A3E", width=2)
    p.ell(cx=cx, cy=392, rx=152, ry=41, fill="#A83246", outline="#7A2034", width=2)
    p.ell(cx=cx, cy=392, rx=182, ry=52, fill=None, outline="#E9B45E", width=16)
    p.ell(cx=cx, cy=392, rx=182, ry=52, fill=None, outline="#C98A3E", width=2.4)
    for k in range(24):
        a = k * math.tau / 24
        px, py = cx + math.cos(a) * 182, 392 + math.sin(a) * 52
        p.ell(cx=px, cy=py, rx=9, ry=6.4, fill="#F2C87C", outline="#C98A3E", width=1.2)
    rng = random.Random(23)
    # ягодная горка
    rows = 5
    for r in range(rows):
        n = 8 - r
        for i in range(n):
            ang = (i - (n - 1) / 2) * 0.32
            bx = cx + math.sin(ang) * (120 - r * 12)
            by = 402 - r * 17 - math.cos(ang) * 8
            kind = rng.choice(("rasp", "blue", "currant", "rasp"))
            if kind == "blue":
                _berry(p, bx, by, 15, "#4A3E70", "#2D2448", seeds=False)
                p.ell(cx=bx + 1, cy=by - 2, rx=3, ry=2, fill="#7A6AA8")
            elif kind == "rasp":
                rr = 15
                for k in range(5):
                    a = k * math.tau / 5 + r
                    p.ell(cx=bx + math.cos(a) * rr * 0.42, cy=by + math.sin(a) * rr * 0.42,
                          rx=rr * 0.48, ry=rr * 0.48, fill="#C9485A", outline="#8E2F3E", width=1.2)
                p.ell(cx=bx, cy=by, rx=rr * 0.5, ry=rr * 0.5, fill="#D4565A")
                p.ell(cx=bx - rr * 0.2, cy=by - rr * 0.22, rx=rr * 0.18, ry=rr * 0.14, fill="#F4B0B6")
            else:
                _berry(p, bx, by, 10, "#C9484B", "#9E2F35", seeds=False)
    # сахарная пудра, мята, ягоды рядом
    for _ in range(26):
        px = rng.randint(cx - 150, cx + 150)
        py = rng.randint(310, 398)
        if ((px - cx) / 160) ** 2 + ((py - 392) / 46) ** 2 <= 1:
            p.ell(cx=px, cy=py, rx=1.7, ry=1.7, fill="#FFFFFF")
    _mint(p, 322, 318, math.radians(-34), 34)
    p.poly([(310, 322), (334, 300), (354, 312), (338, 326)], fill="#5E8A48")
    p.line([(314, 319), (346, 308)], fill="#8FB56E", width=2.4)
    for bx_, by_, br, col, dk in ((98, 440, 13, "#C9484B", "#9E2F35"), (122, 452, 11, "#B84F72", "#8E3A57"),
                                  (456, 446, 12, "#D4565A", "#A8353A"), (480, 434, 10, "#4A3E70", "#2D2448")):
        _berry(p, bx_, by_, br, col, dk)
    tile.alpha_composite(art)


def _tile_osenny_pirog(tile, pal, accent):
    cx, cy = 282, 438
    _soft_ellipse(tile, cx, cy + 12, 232, 40, (101, 65, 28, 68), 14)
    art = _layer()
    p = _Pen(art)
    _plate(p, cx, cy, 230, 56)
    h = 52
    p.ell(cx=cx, cy=388 + h, rx=178, ry=52, fill="#B67A34")
    p.rect(cx - 178, 388, cx + 178, 388 + h, fill="#B67A34")
    p.ell(cx=cx, cy=388, rx=178, ry=52, fill="#E3A957", outline="#B67A34", width=2)
    p.ell(cx=cx, cy=388, rx=148, ry=42, fill="#D9922E", outline="#A8621E", width=2)
    p.ell(cx=cx, cy=388, rx=178, ry=52, fill=None, outline="#E3A957", width=15)
    p.ell(cx=cx, cy=388, rx=178, ry=52, fill=None, outline="#B67A34", width=2.4)
    for k in range(24):
        a = k * math.tau / 24
        px, py = cx + math.cos(a) * 178, 388 + math.sin(a) * 52
        p.ell(cx=px, cy=py, rx=9, ry=6.2, fill="#F0C57A", outline="#B67A34", width=1.2)
    # веер долек яблок/груш в центре
    for layer_i, (n, y0, rx0, ry0) in enumerate(((7, 386, 120, 34), (5, 372, 86, 24), (3, 360, 44, 13))):
        for i in range(n):
            ang = math.radians(-90 + (i - (n - 1) / 2) * 32)
            sx = cx + math.cos(ang) * rx0 * 0.55
            sy = y0 + math.sin(ang) * ry0 * 0.55
            p.poly([(sx - 20, sy + 12), (sx, sy - 22), (sx + 20, sy + 12), (sx, sy + 20)],
                   fill="#FBE3B0", outline="#D9A153", width=1.6)
            p.line([(sx, sy - 12), (sx, sy + 12)], fill="#D9922E", width=2)
    p.ell(cx=cx, cy=366, rx=16, ry=8, fill="#C97A26")
    # корица и осенние листья
    for x, y, ang in ((412, 398, -28), (152, 400, 24)):
        p.line([(x, y), (x + math.cos(ang) * 36, y + math.sin(ang) * 36)], fill="#7A4A24", width=5)
        _leaf_p(p, x + 6, y + 6, 46, 12, math.radians(-60 if x > cx else -120), "#C96B4A", vein=False)
        p.line([(x + 6, y + 6), (x + 6 + math.cos(math.radians(-60 if x > cx else -120)) * 34,
                                y + 6 + math.sin(math.radians(-60 if x > cx else -120)) * 34)],
               fill="#F0B07A", width=2)
    for dx, dy in ((212, 330), (352, 326), (264, 306)):
        p.ell(cx=dx, cy=dy, rx=2.2, ry=2.2, fill="#FFF6DE")
    tile.alpha_composite(art)
    _steam(tile, cx, 226, height=100, spread=36, width=3.4, blur=2.0, color=(255, 250, 236, 140))


def _tile_kulich(tile, pal, accent):
    cx, cy = 282, 438
    _soft_ellipse(tile, cx, cy + 16, 212, 40, (101, 65, 28, 68), 14)
    art = _layer()
    p = _Pen(art)
    _plate(p, cx, cy, 214, 54)
    # тело кулича: высокий цилиндр с боками
    bx, top_y, bot_y, rx = cx, 236, 416, 104
    p.ell(cx=bx, cy=bot_y, rx=rx, ry=32, fill="#A66A2C")
    p.rect(bx - rx, top_y, bx + rx, bot_y, fill="#C9883C")
    p.rect(bx - rx, top_y, bx - rx + 34, bot_y, fill="#D99A48")
    p.rect(bx + rx - 30, top_y, bx + rx, bot_y, fill="#B4762E")
    p.ell(cx=bx, cy=bot_y, rx=rx, ry=32, fill="#C9883C")
    p.ell(cx=bx, cy=top_y, rx=rx, ry=32, fill="#DB9E4C")
    # вертикальные бороздки
    for k in range(7):
        t = -0.72 + k * 0.24
        p.line([(bx + t * rx, top_y + 16), (bx + t * rx * 1.02, bot_y - 4)],
               fill=_mix("#C9883C", "#A66A2C", 0.35), width=2)
    # белая глазурь с потёками
    p.ell(cx=bx, cy=top_y - 4, rx=rx + 8, ry=34, fill="#FAF6EE", outline="#E5DCCB", width=1.8)
    for dx, ln, r in ((-88, 34, 13), (-58, 50, 15), (-22, 26, 11), (16, 46, 14), (52, 30, 12), (84, 42, 14)):
        x = bx + dx
        p.rect(x - r, top_y - 6, x + r, top_y + ln, r=r, fill="#FAF6EE")
        p.ell(cx=x, cy=top_y + ln, rx=r, ry=r * 0.8, fill="#FFFDF8")
    p.ell(cx=bx - 30, cy=top_y - 14, rx=52, ry=16, fill="#FFFFFF")
    # посыпка
    sp_cols = ("#D9822B", "#6E9A4E", "#B84F6A", "#F2C14E", "#3B7FA8", "#C94C4C")
    rng = random.Random(17)
    for i in range(44):
        ang = rng.uniform(0, math.tau)
        rad = rng.random() ** 0.6
        px = bx + math.cos(ang) * rad * (rx - 12)
        py = top_y - 8 + math.sin(ang) * rad * 22
        col = sp_cols[i % len(sp_cols)]
        p.line([(px, py), (px + rng.choice((-7, 8)), py + rng.choice((-5, 6)))], fill=col, width=4)
    # крашеные яйца и веточка на тарелке
    _egg(p, 148, 420, 24, 31, "#B84F72", "#F7D9E3", "#8E3A57")
    _egg(p, 196, 436, 20, 26, "#6E9A4E", "#E3F0DC", "#4F7A3A")
    _egg(p, 386, 432, 22, 28, "#D9822B", "#FBE3C4", "#A8542B")
    _leaf_p(p, 408, 406, 52, 13, math.radians(-58), "#6E9A4E")
    _leaf_p(p, 408, 406, 44, 11, math.radians(-20), "#4F7A3A")
    tile.alpha_composite(art)


def _tile_pascha(tile, pal, accent):
    cx, cy = 282, 438
    _soft_ellipse(tile, cx, cy + 16, 198, 38, (101, 65, 28, 68), 14)
    art = _layer()
    p = _Pen(art)
    _wood_board(p, cx, cy + 4, 204, 48, col="#D8B183", dark="#A9764A", light="#EAD0A8")
    # усечённая пирамида творожной пасхи
    top_y, bot_y = 288, 420
    top_hw, bot_hw = 88, 120
    p.poly([(cx - bot_hw, bot_y), (cx - top_hw, top_y), (cx + top_hw, top_y), (cx + bot_hw, bot_y)],
           fill="#FBF6E8", outline="#D8CAB0", width=2)
    # тень справа
    p.poly([(cx + 36, bot_y), (cx + 28, top_y), (cx + top_hw, top_y), (cx + bot_hw, bot_y)],
           fill="#EFE6D2")
    p.poly([(cx - bot_hw, bot_y), (cx - top_hw, top_y), (cx + top_hw, top_y), (cx + bot_hw, bot_y)],
           fill=None, outline="#D8CAB0", width=2)
    # верх с глазурью
    p.ell(cx=cx, cy=top_y, rx=top_hw, ry=24, fill="#FFFDF6", outline="#D8CAB0", width=2)
    for dx, ln, r in ((-66, 26, 11), (-34, 42, 13), (4, 24, 10), (38, 38, 12), (68, 24, 11)):
        p.rect(cx + dx - r, top_y - 2, cx + dx + r, top_y + ln, r=r, fill="#FFFDF6")
        p.ell(cx=cx + dx, cy=top_y + ln, rx=r, ry=r * 0.8, fill="#FFFFFF")
    # цукаты, орешки, шоколадная крошка
    rng = random.Random(41)
    cols = ("#E08A3C", "#C9484B", "#6E9A4E", "#F2C14E", "#7A4A24")
    for i in range(26):
        px = cx + rng.randint(-96, 96)
        py = rng.randint(top_y + 12, bot_y - 12)
        if abs(px - cx) < (bot_hw - (py - top_y) / (bot_y - top_y) * (bot_hw - top_hw) - 10):
            col = cols[i % len(cols)]
            p.ell(cx=px, cy=py, rx=rng.randint(4, 7), ry=rng.randint(3, 5), fill=col,
                  outline=_mix(col, "#000000", 0.22), width=1.2)
            p.ell(cx=px - 1.4, cy=py - 1.2, rx=2, ry=1.4, fill=_mix(col, "#FFFFFF", 0.4))
    # ягоды и мята у подножия
    _mint(p, 150, 398, math.radians(-46), 34)
    for bx_, by_, br, col, dk in ((402, 418, 13, "#C9484B", "#9E2F35"), (428, 408, 11, "#D4565A", "#A8353A"),
                                  (158, 432, 11, "#4A3E70", "#2D2448")):
        _berry(p, bx_, by_, br, col, dk)
    p.line([(126, 440), (128, 402)], fill="#D9B56A", width=2.4)
    for k in range(5):
        p.ell(cx=122 + (k % 2) * 8, cy=408 + k * 7, rx=5, ry=3.4, fill="#E8C46A")
    tile.alpha_composite(art)


def _tile_krashenki(tile, pal, accent):
    cx, cy = 282, 438
    _soft_ellipse(tile, cx, cy + 16, 220, 40, (101, 65, 28, 68), 14)
    art = _layer()
    p = _Pen(art)
    _plate(p, cx, cy, 220, 54)
    # соломенное гнёздышко
    for i in range(18):
        a = i * math.tau / 18
        x0 = cx + math.cos(a) * 138
        y0 = 408 + math.sin(a) * 40
        p.line([(x0 - 24, y0 + 12), (x0 + 22, y0 - 10)], fill="#D9B56A", width=4)
        p.line([(x0 - 5, y0 - 4), (x0 + 8, y0 + 14)], fill="#C49A4E", width=3)
    eggs = ((226, 372, 40, 50, "#B84F72", "#F7D9E3", "#8E3A57", True),
            (332, 372, 40, 50, "#2F6B9A", "#DCE8F3", "#1F4A6E", False),
            (280, 348, 38, 48, "#D9822B", "#FBE3C4", "#A8542B", True),
            (186, 406, 36, 45, "#6E9A4E", "#E3F0DC", "#4F7A3A", True),
            (376, 404, 36, 45, "#C94C4C", "#F7D9D9", "#8E2F2F", False),
            (282, 402, 42, 52, "#7A5A9A", "#EDE4F4", "#4F3A6A", True))
    for ex, ey, rx, ry, col, light, dark, stripes in eggs:
        _egg(p, ex, ey, rx, ry, col, light, dark, stripes)
        if not stripes:
            for k in range(3):
                p.ell(cx=ex, cy=ey - 14 + k * 14, rx=10, ry=3.4, fill=light)
        else:
            for k in range(4):
                px = ex - rx * 0.5 + k * rx * 0.32
                p.ell(cx=px, cy=ey + 4, rx=4, ry=4, fill=light)
    _mint(p, 336, 310, math.radians(-36), 34)
    p.line([(340, 396), (372, 328)], fill="#4F7A3A", width=3)
    for k in range(4):
        _leaf_p(p, 346 + k * 6, 380 - k * 17, 26, 7, math.radians(-140 + k * 20), "#6E9A4E", vein=False)
    tile.alpha_composite(art)


# ---------- герои: закуски, салаты, супы, горячее, рыба, овощи ----------

def _tomato_p(p, x, y, r, green="#4F7A3A"):
    p.ell(cx=x, cy=y, rx=r, ry=r * 0.92, fill="#D64545", outline="#A83238", width=1.8)
    p.arc(x - r * 0.16, y - r * 0.12, r * 0.56, r * 0.54, 190, 300, fill="#F08A7A", width=max(2.4, r * 0.12))
    for k in range(5):
        a = k * math.tau / 5 - math.pi / 2
        p.ell(cx=x + math.cos(a) * r * 0.22, cy=y - r * 0.74 + math.sin(a) * r * 0.10,
              rx=r * 0.20, ry=r * 0.10, fill=green)
    p.ell(cx=x, cy=y - r * 0.78, rx=r * 0.10, ry=r * 0.14, fill="#3F7A3A")


def _cucumber_slice(p, x, y, rx, ry, angle="flat"):
    p.ell(cx=x, cy=y, rx=rx, ry=ry, fill="#3F7A3A", outline="#2F5D2A", width=2)
    p.ell(cx=x, cy=y, rx=rx * 0.84, ry=ry * 0.82, fill="#B9D98A")
    p.ell(cx=x, cy=y, rx=rx * 0.62, ry=ry * 0.58, fill="#D8ECB8")
    for k in range(5):
        a = k * math.tau / 5
        p.ell(cx=x + math.cos(a) * rx * 0.34, cy=y + math.sin(a) * ry * 0.34,
              rx=max(1.4, rx * 0.07), ry=max(1.2, ry * 0.10), fill="#F2F8E4")


def _lemon_slice(p, x, y, r):
    p.ell(cx=x, cy=y, rx=r, ry=r, fill="#F2C14E", outline="#C99A2E", width=2)
    p.ell(cx=x, cy=y, rx=r * 0.84, ry=r * 0.84, fill="#FFF6D8")
    for k in range(8):
        a = k * math.tau / 8
        p.line([(x, y), (x + math.cos(a) * r * 0.76, y + math.sin(a) * r * 0.76)],
               fill="#F2C14E", width=max(1.6, r * 0.10))
    p.ell(cx=x, cy=y, rx=r * 0.10, ry=r * 0.10, fill="#FFF6D8")


def _broccoli(p, x, y, r, green="#5E9A48", dark="#3F7A3A"):
    p.rect(x - r * 0.18, y, x + r * 0.18, y + r * 0.9, r=r * 0.15, fill="#A9C46A")
    for dx, dy, rr in ((0, -r * 0.30, r * 0.58), (-r * 0.48, -r * 0.05, r * 0.44),
                       (r * 0.48, -r * 0.05, r * 0.44), (-r * 0.22, -r * 0.58, r * 0.40),
                       (r * 0.26, -r * 0.56, r * 0.40)):
        p.ell(cx=x + dx, cy=y + dy, rx=rr, ry=rr * 0.88, fill=green, outline=dark, width=1.8)
        p.ell(cx=x + dx - rr * 0.25, cy=y + dy - rr * 0.25, rx=rr * 0.38, ry=rr * 0.28,
              fill=_mix(green, "#FFFFFF", 0.28))


def _pepper_ring(p, x, y, r, col="#D9822B"):
    p.ell(cx=x, cy=y, rx=r, ry=r * 0.72, fill=col, outline=_mix(col, "#000000", 0.25), width=2)
    p.ell(cx=x, cy=y, rx=r * 0.62, ry=r * 0.42, fill="#FFF3DF", outline=_mix(col, "#000000", 0.12), width=1.4)
    p.arc(x, y, r * 0.86, r * 0.60, 200, 320, fill=_mix(col, "#FFFFFF", 0.35), width=max(2, r * 0.10))


def _olive(p, x, y, r, col="#3C3B4A"):
    p.ell(cx=x, cy=y, rx=r, ry=r * 0.86, fill=col, outline=_mix(col, "#000000", 0.3), width=1.4)
    p.ell(cx=x, cy=y, rx=r * 0.28, ry=r * 0.24, fill="#C9484B")
    p.ell(cx=x - r * 0.38, cy=y - r * 0.34, rx=r * 0.18, ry=r * 0.14, fill="#6E6A80")


def _tile_zakuska(tile, pal, accent):
    cx, cy = 282, 438
    _soft_ellipse(tile, cx, cy + 20, 230, 44, (90, 62, 34, 72), 14)
    art = _layer()
    p = _Pen(art)
    _wood_board(p, cx, cy + 4, 230, 54)
    # три брускетты/канапе
    for bx, by, rx, ry, kind in ((202, 366, 62, 31, "salmon"), (366, 362, 60, 30, "cheese"),
                                 (280, 410, 68, 33, "avocado")):
        p.ell(cx=bx, cy=by + 10, rx=rx, ry=ry, fill="#B97834")
        p.ell(cx=bx, cy=by + 7, rx=rx, ry=ry, fill="#D9A153", outline="#A9763A", width=1.8)
        p.ell(cx=bx, cy=by + 3, rx=rx * 0.84, ry=ry * 0.78, fill="#F2D69A")
        if kind == "salmon":
            p.ell(cx=bx, cy=by + 1, rx=rx * 0.66, ry=ry * 0.62, fill="#FFFBF2", outline="#E3D6C0", width=1.4)
            for k in range(3):
                p.poly([(bx - 30 + k * 14, by - 8), (bx + 4 + k * 12, by - 18 + k * 4),
                        (bx + 18 + k * 10, by - 6 + k * 4), (bx - 14 + k * 12, by + 4)], fill="#E88A6A")
            for dx, dy in ((-22, -4), (2, -10), (24, -2)):
                p.ell(cx=bx + dx, cy=by + dy, rx=7, ry=6, fill="#FFFFFF", outline="#E3D6C0", width=1.2)
            _leaf_p(p, bx + 4, by - 6, 30, 8, math.radians(-70), "#5E8A48", vein=False)
            _leaf_p(p, bx + 10, by - 4, 26, 7, math.radians(-40), "#4F7A3A", vein=False)
        elif kind == "cheese":
            p.ell(cx=bx, cy=by + 1, rx=rx * 0.66, ry=ry * 0.62, fill="#FFFBF2", outline="#E3D6C0", width=1.4)
            for dx, dy in ((-20, -4), (16, 2)):
                _tomato_p(p, bx + dx, by + dy, 17)
            p.ell(cx=bx + 2, cy=by - 12, rx=18, ry=12, fill="#FFFDF6", outline="#E3D6C0", width=1.4)
            _leaf_p(p, bx - 4, by - 12, 26, 8, math.radians(-110), "#3F7A3A", vein=False)
            _leaf_p(p, bx + 2, by - 12, 24, 7, math.radians(-60), "#5E8A48", vein=False)
        else:
            p.ell(cx=bx, cy=by + 1, rx=rx * 0.72, ry=ry * 0.64, fill="#F1E0B6", outline="#D9C08A", width=1.4)
            for k in range(4):
                p.ell(cx=bx - 36 + k * 20, cy=by - 2 - (k % 2) * 3, rx=15, ry=19,
                      fill="#9CC069" if k % 2 else "#B5D486", outline="#6E9A4E", width=1.6)
                p.ell(cx=bx - 36 + k * 20, cy=by - 2 - (k % 2) * 3, rx=6, ry=8, fill="#E4F0C8")
            for dx, dy in ((-34, 2), (30, -4)):
                _berry(p, bx + dx, by + dy, 5, "#C9484B", "#9E2F35", seeds=False)
            _mint(p, bx + 6, by - 18, math.radians(-40), 26)
    # оливки и клин лимона
    for ox, oy, r, col in ((142, 426, 11, "#3C3B4A"), (160, 438, 10, "#5E7A3A"), (128, 442, 9, "#3C3B4A")):
        _olive(p, ox, oy, r, col)
    _lemon_slice(p, 430, 432, 24)
    _sprig(p, 408, 402, 52, math.radians(-52), "#5E8A48")
    tile.alpha_composite(art)


def _salad_heap(p, cx, rim_y, rx, ry, accent):
    # листья салата горкой
    rng = random.Random(13)
    for i in range(26):
        ang = rng.uniform(0, math.tau)
        dx = math.cos(ang) * rx * 0.70 * math.sqrt(rng.random())
        dy = -abs(math.sin(ang)) * ry * 1.5 * rng.random() - 4
        col = ("#5E9A48", "#7FB35C", "#4F8A3F", "#8FBF6A")[i % 4]
        _leaf_p(p, cx + dx, rim_y + dy + 10, 46 + rng.random() * 18, 14 + rng.random() * 5,
                rng.uniform(-2.6, -0.5), col, vein=False)
    p.ell(cx=cx, cy=rim_y - 6, rx=rx * 0.88, ry=ry * 0.66, fill="#5E9A48")
    for i in range(12):
        a = i * math.tau / 12
        _leaf_p(p, cx + math.cos(a) * rx * 0.42, rim_y - 10 + math.sin(a) * ry * 0.36,
                34, 12, a + 0.6, ("#7FB35C", "#4F8A3F")[i % 2], vein=False)


def _tile_salat(tile, pal, accent):
    cx = 282
    rim_y = 334
    _soft_ellipse(tile, cx, 470, 208, 36, (90, 62, 34, 72), 16)
    art = _layer()
    p = _Pen(art)
    _salad_heap(p, cx, rim_y - 26, 152, 40, accent)
    # помидоры черри, огурец, авокадо, лук, фета
    for tx, ty, r in ((206, 306, 24), (348, 302, 22), (292, 286, 20)):
        _tomato_p(p, tx, ty, r)
    for x, y, rx, ry in ((166, 350, 38, 19), (402, 344, 36, 18)):
        _cucumber_slice(p, x, y, rx, ry)
    for k in range(3):
        p.ell(cx=246 + k * 26, cy=348 - k * 4, rx=17, ry=30, fill="#B5D486", outline="#6E9A4E", width=1.8)
        p.ell(cx=246 + k * 26, cy=346 - k * 4, rx=7, ry=16, fill="#E4F0C8")
    for ox, oy, r in ((326, 338, 13), (350, 350, 11)):
        p.ell(cx=ox, cy=oy, rx=r, ry=r * 0.78, fill="#9C4A86", outline="#6E2F5E", width=1.8)
        p.ell(cx=ox, cy=oy, rx=r * 0.52, ry=r * 0.38, fill="#EBD6E6")
    for fx, fy, r in ((230, 372, 15), (376, 376, 14), (302, 362, 13)):
        p.rect(fx - r, fy - r * 0.8, fx + r, fy + r * 0.8, r=4, fill="#FFFDF6", outline="#E3D6C0", width=1.4)
    _mint(p, 312, 280, math.radians(-44), 34)
    # чаша поверх нижнего края салата
    _bowl(p, cx, rim_y, 168, 50, fill="#F6EEE0", outline="#C9B596", depth=98,
          inner_fill="#E4D0AF", accent=accent)
    # салат выглядывает над бортом: перерисуем листья и верхушки поверх внутренности
    p.ell(cx=cx, cy=rim_y - 4, rx=142, ry=38, fill="#5E9A48")
    for i in range(10):
        a = i * math.tau / 10
        _leaf_p(p, cx + math.cos(a) * 92, rim_y - 8 + math.sin(a) * 26, 40, 13,
                a + 0.4, ("#7FB35C", "#4F8A3F", "#8FBF6A")[i % 3], vein=False)
    for tx, ty, r in ((236, 328, 15), (326, 322, 14), (284, 314, 13)):
        _tomato_p(p, tx, ty, r)
    p.arc(cx, rim_y, 168, 50, 10, 170, fill=accent, width=3)
    tile.alpha_composite(art)


def _soup_bowl(tile, cx, rim_y, rx, ry, broth, inner_light, accent, fillings, bowl_col="#F6EEE0",
               rim_outline="#C9B596", depth=100, steam=True):
    _soft_ellipse(tile, cx, rim_y + depth + 6, rx * 1.12, 32, (90, 62, 34, 68), 15)
    art = _layer()
    p = _Pen(art)
    # блюдце-подложка
    p.ell(cx=cx, cy=rim_y + depth + 4, rx=rx * 1.10, ry=ry * 0.86, fill="#E8DCC8", outline="#C9B596", width=2)
    _bowl(p, cx, rim_y, rx, ry, fill=bowl_col, outline=rim_outline, depth=depth,
          inner_fill=broth, accent=accent)
    p.ell(cx=cx, cy=rim_y, rx=rx - 18, ry=ry - 9, fill=broth)
    p.ell(cx=cx, cy=rim_y - 2, rx=(rx - 18) * 0.9, ry=(ry - 9) * 0.82, fill=inner_light)
    fillings(p, cx, rim_y)
    p.arc(cx, rim_y, rx, ry, 10, 170, fill=accent, width=3.4)
    tile.alpha_composite(art)
    if steam:
        _steam(tile, cx, rim_y - 86, height=118, spread=40, width=3.8, blur=2.0, color=(255, 253, 246, 155))


def _tile_sup(tile, pal, accent):
    cx, rim_y = 282, 330

    def fillings(p, cx, rim_y):
        # морковь, картофель, горошек, зелень, сметана
        for dx, dy, r in ((-70, -2, 15), (46, -12, 14), (96, 4, 12)):
            p.ell(cx=cx + dx, cy=rim_y + dy, rx=r, ry=r * 0.72, fill="#E8913C", outline="#C97A26", width=1.6)
            p.ell(cx=cx + dx, cy=rim_y + dy, rx=r * 0.45, ry=r * 0.32, fill="#F7C67A")
        for dx, dy, r in ((-20, 8, 16), (18, -4, 14), (-102, -8, 12), (74, 10, 12)):
            p.rect(cx + dx - r, rim_y + dy - r * 0.72, cx + dx + r, rim_y + dy + r * 0.72, r=5,
                   fill="#F2D69A", outline="#D9B86A", width=1.4)
        for dx, dy in ((6, 4), (34, 6), (-44, 8), (58, -4), (-84, 8), (88, -8), (-6, -12), (22, -16)):
            p.ell(cx=cx + dx, cy=rim_y + dy, rx=6, ry=6, fill="#6E9A4E", outline="#4F7A3A", width=1.2)
            p.ell(cx=cx + dx - 2, cy=rim_y + dy - 2, rx=2.2, ry=2.2, fill="#A9C46A")
        # ложка сметаны
        p.ell(cx=cx - 10, cy=rim_y - 4, rx=34, ry=13, fill="#FFFDF6", outline="#E3D6C0", width=1.4)
        p.ell(cx=cx - 16, cy=rim_y - 7, rx=17, ry=6, fill="#FFFFFF")
        _leaf_p(p, cx + 24, rim_y - 14, 32, 8, math.radians(-68), "#4F7A3A", vein=False)
        _leaf_p(p, cx + 42, rim_y - 8, 26, 7, math.radians(-46), "#5E8A48", vein=False)

    # ложка справа и хлеб слева
    _soft_ellipse(tile, 282, 474, 200, 30, (90, 62, 34, 62), 12)
    _soup_bowl(tile, cx, rim_y, 168, 52, "#D9822B", "#E8A64A", accent, fillings)
    art = _layer()
    p = _Pen(art)
    p.line([(430, 342), (508, 248)], fill="#C99A5E", width=12)
    p.line([(433, 339), (504, 252)], fill="#E4C088", width=5)
    p.ell(cx=424, cy=350, rx=26, ry=17, fill="#D9B070", outline="#A9763A", width=2)
    # ломоть хлеба с маслом
    p.ell(cx=112, cy=452, rx=52, ry=28, fill="#B97F42", outline="#8A5A2E", width=2)
    p.ell(cx=112, cy=448, rx=45, ry=23, fill="#E8C78E")
    p.rect(92, 432, 132, 448, r=5, fill="#FFE08A", outline="#E9BE5A", width=1.6)
    for dx, dy in ((94, 442), (116, 456), (132, 446)):
        p.ell(cx=dx, cy=dy, rx=2, ry=2, fill="#8A5A2E")
    tile.alpha_composite(art)


def _tile_shchi(tile, pal, accent):
    cx, rim_y = 282, 330

    def fillings(p, cx, rim_y):
        p.ell(cx=cx, cy=rim_y - 2, rx=126, ry=34, fill="#9DBF62")
        p.ell(cx=cx - 12, cy=rim_y - 4, rx=104, ry=26, fill="#B5D07A")
        # половинки яйца
        for ex, ey, r in ((226, rim_y - 6, 27), (348, rim_y - 8, 25)):
            p.ell(cx=ex, cy=ey, rx=r, ry=r * 0.74, fill="#FFFDF6", outline="#E3D6C0", width=1.8)
            p.ell(cx=ex, cy=ey, rx=r * 0.46, ry=r * 0.34, fill="#F2C14E")
        # зелень, лук, сметана
        for dx, dy, col in ((-26, 4, "#4F7A3A"), (18, -8, "#3F6A2E"), (56, 6, "#5E8A48"),
                            (-70, 8, "#4F7A3A"), (6, 12, "#5E8A48")):
            _leaf_p(p, cx + dx, rim_y + dy, 32, 9, math.radians(-52), col, vein=False)
        p.ell(cx=cx + 34, cy=rim_y - 10, rx=32, ry=12, fill="#FFFDF6", outline="#E3D6C0", width=1.4)
        p.ell(cx=cx + 28, cy=rim_y - 13, rx=15, ry=5, fill="#FFFFFF")
        for dx, dy in ((-58, -4), (72, -4), (0, 2), (-34, 10), (40, 8)):
            p.ell(cx=cx + dx, cy=rim_y + dy, rx=5.5, ry=4, fill="#E3F0C8", outline="#B9D98A", width=1)

    _soft_ellipse(tile, 282, 474, 200, 30, (90, 62, 34, 62), 12)
    _soup_bowl(tile, cx, rim_y, 164, 51, "#8FAF5A", "#A9C46A", accent, fillings,
               bowl_col="#F2F6EC", rim_outline="#B9C9A8")
    art = _layer()
    p = _Pen(art)
    # щавель и зелёный лук рядом
    for k in range(4):
        _leaf_p(p, 434 + (k % 2) * 8, 448 - k * 4, 56, 16, math.radians(-64 + k * 16), "#4F8A3F", vein=True)
    p.line([(66, 446), (120, 418)], fill="#E8F0D8", width=8)
    for k in range(4):
        p.line([(66 + k * 3, 446 - k * 1), (44 + k * 8, 402 - k * 4)], fill="#5E9A48", width=5)
    tile.alpha_composite(art)


def _tile_goryachee(tile, pal, accent):
    cx, cy = 282, 438
    _soft_ellipse(tile, cx, cy + 16, 230, 42, (101, 65, 28, 68), 14)
    art = _layer()
    p = _Pen(art)
    _plate(p, cx, cy, 230, 58)
    # запечённое горячее: румяный медальон с глазурью и гарнир
    for ox, oy, r, col, dark in ((170, 372, 34, "#E0A84E", "#B97A34"), (398, 366, 32, "#E0A84E", "#B97A34")):
        p.rect(ox - r * 0.5, oy - r, ox + r * 0.5, oy + r * 0.8, r=r * 0.28, fill=col, outline=dark, width=2)
        p.rect(ox - r * 0.32, oy - r * 0.8, ox + r * 0.10, oy + r * 0.5, r=r * 0.2, fill="#F2C87C")
    p.ell(cx=274, cy=374, rx=102, ry=62, fill="#8E4A28")
    p.ell(cx=266, cy=362, rx=96, ry=60, fill="#B5672E", outline="#7E3F22", width=2.4)
    p.ell(cx=250, cy=342, rx=66, ry=38, fill="#D08A42")
    p.ell(cx=234, cy=328, rx=38, ry=18, fill="#E8AE64")
    # поджаристая корочка и розмарин
    for k in range(4):
        p.arc(224 + k * 22, 352, 26, 46, 210, 330, fill="#9E5428", width=3)
    p.line([(286, 348), (340, 372)], fill="#C97A3A", width=5)
    _sprig(p, 310, 370, 48, math.radians(-32), "#4F7A3A")
    # соус, помидорки, брокколи
    p.ell(cx=330, cy=410, rx=54, ry=14, fill="#8E3A1E")
    p.ell(cx=322, cy=406, rx=32, ry=8, fill="#B8522F")
    _broccoli(p, 402, 398, 26)
    _tomato_p(p, 154, 414, 18)
    _tomato_p(p, 190, 428, 13)
    _mint(p, 238, 300, math.radians(-40), 32)
    tile.alpha_composite(art)
    _steam(tile, 274, 194, height=110, spread=38, width=3.8, blur=2.0, color=(255, 253, 246, 150))


def _tile_ryba(tile, pal, accent):
    cx, cy = 282, 438
    _soft_ellipse(tile, cx, cy + 16, 234, 42, (101, 65, 28, 68), 14)
    art = _layer()
    p = _Pen(art)
    _plate(p, cx, cy, 232, 58)
    # зелень под рыбой
    for i in range(7):
        _leaf_p(p, 180 + i * 34, 396, 70, 18, math.radians(-150 + i * 16), ("#5E8A48", "#4F7A3A")[i % 2], vein=False)
    # тушка рыбы
    body_top = [(120, 348), (156, 310), (214, 288), (286, 278), (356, 288), (412, 314), (438, 336)]
    body_bot = [(438, 356), (406, 388), (346, 404), (276, 408), (208, 398), (156, 380), (120, 366)]
    p.poly(body_top + body_bot, fill="#C98E56", outline="#8E5A2E", width=2.2)
    p.poly([(156, 330), (214, 302), (286, 292), (356, 302), (408, 326), (360, 332), (286, 322),
            (214, 332)], fill="#E2B27A")
    p.poly([(214, 370), (286, 362), (356, 370), (400, 378), (346, 396), (276, 398), (214, 386)],
           fill="#9E6636")
    p.poly([(438, 336), (486, 302), (474, 344), (486, 382), (438, 356)], fill="#B87A44",
           outline="#8E5A2E", width=2)
    for k in range(4):
        p.line([(448 + k * 8, 344 + k * 2), (480 - k * 2, 316 + k * 20)], fill="#D9A46A", width=2)
    # голова
    p.ell(cx=144, cy=356, rx=46, ry=40, fill="#C98E56", outline="#8E5A2E", width=2.2)
    p.ell(cx=140, cy=344, rx=32, ry=24, fill="#E2B27A")
    p.ell(cx=128, cy=342, rx=9, ry=9, fill="#FFFDF6", outline="#8E5A2E", width=1.6)
    p.ell(cx=127, cy=342, rx=4.6, ry=4.6, fill="#2B2622")
    p.line([(100, 368), (128, 374)], fill="#7E4A24", width=3)
    p.line([(146, 366), (160, 378)], fill="#8E5A2E", width=2.4)
    # чешуя
    for i in range(7):
        for j in range(3):
            p.arc(188 + i * 34 + (j % 2) * 16, 326 + j * 26, 16, 12, 10, 170, fill="#EBC28E", width=2)
    # поджаренные полоски
    for x in (230, 286, 342, 394):
        p.line([(x, 294), (x - 18, 388)], fill="#8E5A2E", width=3)
    # лимон, помидоры, укроп
    _lemon_slice(p, 250, 344, 30)
    _lemon_slice(p, 316, 384, 24)
    _tomato_p(p, 410, 400, 18)
    _tomato_p(p, 446, 388, 14)
    _sprig(p, 336, 300, 50, math.radians(-40), "#4F7A3A")
    _sprig(p, 356, 306, 44, math.radians(-70), "#5E8A48")
    tile.alpha_composite(art)
    _steam(tile, 282, 198, height=96, spread=42, width=3.4, blur=2.0, color=(255, 253, 246, 130))


def _tile_garnir(tile, pal, accent):
    cx, rim_y = 282, 340
    _soft_ellipse(tile, cx, rim_y + 110, 196, 34, (90, 62, 34, 68), 15)
    art = _layer()
    p = _Pen(art)
    # горка риса/крупы над чашей
    p.ell(cx=cx, cy=rim_y - 18, rx=146, ry=62, fill="#E8D5A8")
    p.ell(cx=cx, cy=rim_y - 34, rx=124, ry=52, fill="#F0E0BC")
    rng = random.Random(19)
    grain_cols = ("#FFF6E0", "#EAD4A2", "#F6E6C4", "#D9BE86", "#FBF0D2")
    for _ in range(190):
        ang = rng.uniform(0, math.tau)
        rad = rng.random() ** 0.55
        gx = cx + math.cos(ang) * rad * 132
        gy = rim_y - 26 + math.sin(ang) * rad * 58
        if gy > rim_y - 2:
            continue
        col = grain_cols[rng.randrange(len(grain_cols))]
        p.ell(cx=gx, cy=gy, rx=rng.uniform(5, 8), ry=rng.uniform(2.4, 3.8), fill=col,
              outline=_mix(col, "#A98850", 0.25), width=0.8)
    # горошек, морковь, зелень
    for gx, gy in ((216, 336), (252, 360), (306, 318), (348, 348), (278, 324), (328, 296), (196, 358)):
        p.ell(cx=gx, cy=gy, rx=11, ry=11, fill="#6E9A4E", outline="#4F7A3A", width=1.6)
        p.ell(cx=gx - 3, cy=gy - 3, rx=4, ry=4, fill="#A9C46A")
    for dx, dy, r in ((-34, 24, 12), (38, 34, 11), (58, 10, 10)):
        p.rect(cx + dx - r, rim_y + dy - r * 0.7, cx + dx + r, rim_y + dy + r * 0.7, r=4,
               fill="#E8913C", outline="#C97A26", width=1.4)
    # масло тает сверху
    p.rect(cx - 22, rim_y - 58, cx + 22, rim_y - 34, r=7, fill="#FFE08A", outline="#E9BE5A", width=1.8)
    p.rect(cx - 16, rim_y - 54, cx + 12, rim_y - 42, r=4, fill="#FFF0B0")
    for k in range(4):
        _leaf_p(p, cx - 30 + k * 20, rim_y - 44, 28, 8, math.radians(-66 + k * 24), "#4F7A3A", vein=False)
    _bowl(p, cx, rim_y + 12, 160, 48, fill="#F6EEE0", outline="#C9B596", depth=92,
          inner_fill="#E4D0AF", accent=accent)
    p.ell(cx=cx, cy=rim_y + 10, rx=144, ry=40, fill="#EAD4A2")
    for i in range(18):
        a = i * math.tau / 18
        p.ell(cx=cx + math.cos(a) * 112, cy=rim_y + 10 + math.sin(a) * 28, rx=8, ry=3.6,
              fill=("#FFF6E0", "#D9BE86")[i % 2])
    p.arc(cx, rim_y + 12, 160, 48, 10, 170, fill=accent, width=3.4)
    tile.alpha_composite(art)
    _steam(tile, cx, rim_y - 106, height=100, spread=36, width=3.6, blur=2.0, color=(255, 253, 246, 145))


def _tile_myaso(tile, pal, accent):
    cx, cy = 282, 438
    _soft_ellipse(tile, cx, cy + 18, 232, 44, (90, 62, 34, 72), 14)
    art = _layer()
    p = _Pen(art)
    _wood_board(p, cx, cy + 2, 230, 54)
    # стейк: толстый кусок с корочкой и срезом
    p.ell(cx=272, cy=394, rx=118, ry=44, fill="#6B2A22")
    p.poly([(168, 372), (196, 332), (260, 314), (332, 320), (382, 346), (386, 382), (344, 400),
            (288, 404), (216, 398)], fill="#7E3428", outline="#54201A", width=2.4)
    p.poly([(198, 360), (228, 334), (278, 324), (330, 330), (360, 350), (342, 372), (286, 380),
            (228, 378)], fill="#B8523C")
    p.poly([(218, 354), (246, 338), (290, 334), (326, 342), (300, 354), (252, 360)], fill="#D97A62")
    for k in range(4):
        p.line([(224 + k * 30, 330 + (k % 2) * 12), (204 + k * 30, 386 - (k % 2) * 8)],
               fill="#54201A", width=5)
    # три ломтика веером
    for i, (sx, sy, ang) in enumerate(((400, 360, 0), (420, 384, 1), (438, 410, 2))):
        p.ell(cx=sx, cy=sy, rx=34, ry=22, fill="#7E3428", outline="#54201A", width=2)
        p.ell(cx=sx, cy=sy, rx=26, ry=15, fill="#C9615A", outline="#8E3A2E", width=1.6)
        p.ell(cx=sx - 2, cy=sy, rx=14, ry=8, fill="#E88A7A")
    # розмарин, чеснок, соль, помидорки
    _sprig(p, 160, 386, 62, math.radians(-52), "#3F6A2E")
    _sprig(p, 174, 398, 48, math.radians(-22), "#4F7A3A")
    p.ell(cx=140, cy=414, rx=20, ry=17, fill="#F6EEE0", outline="#D9C5A8", width=1.8)
    p.arc(140, 414, 14, 12, 30, 320, fill="#D9C5A8", width=1.6)
    p.ell(cx=140, cy=404, rx=8, ry=7, fill="#FFFDF6")
    _tomato_p(p, 366, 428, 15)
    _tomato_p(p, 336, 440, 12)
    for dx, dy in ((262, 396), (300, 430), (206, 430), (420, 444), (388, 340)):
        p.ell(cx=dx, cy=dy, rx=2.4, ry=2.4, fill="#FFF6E0")
        p.ell(cx=dx + 7, cy=dy + 4, rx=1.8, ry=1.8, fill="#3C3028")
    tile.alpha_composite(art)


def _tile_ovoshi(tile, pal, accent):
    cx, cy = 282, 438
    _soft_ellipse(tile, cx, cy + 16, 232, 42, (101, 65, 28, 68), 14)
    art = _layer()
    p = _Pen(art)
    _plate(p, cx, cy, 230, 58)
    # овощная горка: кабачок/баклажан-гриль, перец, брокколи, морковь, томаты, огурец, лук
    for k in range(3):
        p.ell(cx=226 + k * 32, cy=372 - k * 6, rx=34, ry=16, fill="#8FBF6A", outline="#4F7A3A", width=2)
        p.line([(204 + k * 32, 372 - k * 6), (248 + k * 32, 366 - k * 6)], fill="#4F7A3A", width=3)
        p.line([(206 + k * 32, 380 - k * 6), (240 + k * 32, 380 - k * 6)], fill="#4F7A3A", width=2.4)
    for ox, oy, r, col in ((322, 340, 34, "#D64545"), (344, 386, 32, "#E0A43A"), (382, 352, 28, "#6E9A4E")):
        p.ell(cx=ox, cy=oy, rx=r, ry=r * 0.72, fill=col, outline=_mix(col, "#000000", 0.25), width=2)
        p.ell(cx=ox, cy=oy, rx=r * 0.60, ry=r * 0.40, fill=_mix(col, "#FFFFFF", 0.18))
        for k in (-1, 0, 1):
            p.line([(ox - r * 0.4, oy + k * 12), (ox + r * 0.4, oy + k * 12 - 4)], fill=_mix(col, "#000000", 0.35), width=3)
    _broccoli(p, 184, 386, 34)
    _tomato_p(p, 260, 396, 24)
    _tomato_p(p, 296, 412, 17)
    for k in range(3):
        p.line([(392, 404 - k * 12), (452, 436 - k * 12)], fill="#D9822B", width=11)
        p.line([(398, 402 - k * 12), (444, 428 - k * 12)], fill="#F0A84E", width=4)
    _cucumber_slice(p, 156, 420, 34, 17)
    _cucumber_slice(p, 424, 424, 30, 15)
    for ox, oy, r in ((236, 342, 12), (288, 352, 10)):
        _olive(p, ox, oy, r, "#3C3B4A")
    _sprig(p, 280, 356, 42, math.radians(-66), "#3F7A3A")
    p.line([(318, 404), (362, 418)], fill="#9C4A86", width=7)
    p.line([(318, 404), (362, 418)], fill="#EBD6E6", width=2)
    tile.alpha_composite(art)


def _tile_grill(tile, pal, accent):
    cx, cy = 282, 438
    _soft_ellipse(tile, cx, cy + 18, 232, 44, (90, 62, 34, 72), 14)
    art = _layer()
    p = _Pen(art)
    # решётка-мангал на доске
    _wood_board(p, cx, cy + 2, 230, 54)
    p.rect(112, 350, 452, 436, r=22, fill="#4A4038", outline="#2F2822", width=3)
    for k in range(5):
        p.line([(146 + k * 62, 360), (132 + k * 62, 426)], fill="#6B5E52", width=4)
    # угли/пламя
    _glow(tile, 282, 396, 132, 60, "#F2A43C", alpha=0.35)
    # два шампура с мясом и овощами
    for sx, sy, ex, ey in ((126, 406, 444, 324), (136, 334, 440, 412)):
        p.line([(sx, sy), (ex, ey)], fill="#8A6A4A", width=6)
        p.line([(sx + 2, sy - 1), (ex - 2, ey + 1)], fill="#B98F62", width=2.4)
        for i in range(5):
            t = 0.16 + i * 0.17
            x, y = sx + (ex - sx) * t, sy + (ey - sy) * t
            if i % 2 == 0:
                p.ell(cx=x, cy=y, rx=26, ry=20, fill="#8E3A2E", outline="#54201A", width=2)
                p.ell(cx=x - 4, cy=y - 4, rx=18, ry=11, fill="#B8523C")
                p.line([(x - 12, y - 8), (x + 12, y + 8)], fill="#54201A", width=3)
            else:
                col = ("#D64545", "#E0A43A", "#6E9A4E")[i % 3]
                p.ell(cx=x, cy=y, rx=19, ry=18, fill=col, outline=_mix(col, "#000000", 0.28), width=2)
                p.ell(cx=x - 5, cy=y - 5, rx=7, ry=6, fill=_mix(col, "#FFFFFF", 0.35))
    # дым и огоньки
    for dx, dy in ((188, 370), (338, 356), (392, 400), (232, 416)):
        p.ell(cx=dx, cy=dy, rx=3.4, ry=3.4, fill="#F2A43C")
    _lemon_slice(p, 430, 434, 22)
    _tomato_p(p, 132, 440, 16)
    tile.alpha_composite(art)
    _steam(tile, 282, 196, height=118, spread=46, width=4.4, blur=2.4, color=(255, 252, 244, 125))


# ---------- герои: десерт, напиток, приёмы пищи ----------

def _orange_slice(p, x, y, r):
    p.ell(cx=x, cy=y, rx=r, ry=r, fill="#F09A3E", outline="#C9752A", width=2)
    p.ell(cx=x, cy=y, rx=r * 0.84, ry=r * 0.84, fill="#FFD9A0")
    for k in range(8):
        a = k * math.tau / 8 + 0.2
        p.line([(x, y), (x + math.cos(a) * r * 0.74, y + math.sin(a) * r * 0.74)],
               fill="#F09A3E", width=max(1.8, r * 0.11))
    p.ell(cx=x, cy=y, rx=r * 0.12, ry=r * 0.12, fill="#FFF1D6")


def _tile_desert(tile, pal, accent):
    cx, cy = 282, 438
    _soft_ellipse(tile, cx, cy + 14, 208, 40, (101, 65, 28, 68), 14)
    art = _layer()
    p = _Pen(art)
    _plate(p, cx, cy, 212, 54)
    # кусок слоёного чизкейка/торта
    p.poly([(190, 414), (376, 414), (348, 322), (222, 322)], fill="#FFF4DC")
    p.poly([(190, 414), (376, 414), (380, 386), (196, 386)], fill="#E3B26A")
    p.poly([(196, 386), (380, 386), (372, 356), (206, 356)], fill="#C9485B")
    p.poly([(206, 356), (372, 356), (360, 328), (222, 328)], fill="#FFF8E8")
    for k in range(3):
        p.arc(238 + k * 46, 364, 18, 7, 190, 350, fill="#F7D9E3", width=2.6)
    # верхняя поверхность с глазурью и ягодами
    p.ell(cx=286, cy=322, rx=68, ry=20, fill="#FFFDF6", outline="#E8D9C4", width=1.8)
    p.ell(cx=274, cy=316, rx=42, ry=11, fill="#FFFFFF")
    for dx, dy, br, col, dk in ((306, 310, 16, "#C9484B", "#9E2F35"), (272, 306, 12, "#B84F72", "#8E3A57"),
                                (334, 318, 11, "#D4565A", "#A8353A")):
        _berry(p, dx, dy, br, col, dk)
    _mint(p, 322, 298, math.radians(-40), 32)
    # шоколадный соус по передней грани
    for x0, x1, y1 in ((222, 208, 384), (262, 256, 398), (306, 308, 380), (338, 344, 394)):
        p.line([(x0, 332), (x1, y1)], fill="#6B3A22", width=5)
        p.ell(cx=x1, cy=y1, rx=4.6, ry=4.6, fill="#6B3A22")
    # сахарная пудра, ягоды на тарелке, мята
    for dx, dy in ((212, 420), (236, 430), (350, 428), (372, 418), (262, 340), (298, 350)):
        p.ell(cx=dx, cy=dy, rx=2.4, ry=2.4, fill="#FFFFFF")
    for dx, dy, br, col, dk in ((152, 428, 14, "#C9484B", "#9E2F35"), (424, 422, 13, "#4A3E70", "#2D2448"),
                                (182, 442, 11, "#D4565A", "#A8353A")):
        _berry(p, dx, dy, br, col, dk)
    tile.alpha_composite(art)


def _tile_napitok(tile, pal, accent):
    cx = 282
    _soft_ellipse(tile, cx, 470, 186, 36, (101, 65, 28, 68), 14)
    art = _layer()
    p = _Pen(art)
    # блюдце
    p.ell(cx=cx, cy=456, rx=172, ry=42, fill="#E8DCC8")
    p.ell(cx=cx, cy=448, rx=172, ry=42, fill="#FBF3E4", outline="#E2C99F", width=2)
    p.ell(cx=cx, cy=446, rx=130, ry=30, fill="#FFF9EF", outline="#EAD9BE", width=1.6)
    # ручка чашки
    p.arc(392, 372, 54, 46, -80, 90, fill="#EAD9C4", width=18)
    p.arc(392, 372, 54, 46, -80, 90, fill="#FBF7EF", width=12)
    # корпус чашки
    p.poly([(204, 302), (360, 302), (348, 430), (216, 430)], fill="#F6EEE0", outline="#C9B596", width=2.4)
    p.poly([(204, 302), (248, 302), (254, 430), (216, 430)], fill="#FFF9EF")
    p.arc(cx, 420, 62, 28, 20, 160, fill=accent, width=5)
    # напиток в чашке
    p.ell(cx=cx, cy=304, rx=78, ry=23, fill="#F6EEE0", outline="#C9B596", width=2.4)
    p.ell(cx=cx, cy=306, rx=68, ry=18, fill="#A8442A")
    p.ell(cx=cx - 10, cy=302, rx=46, ry=10, fill="#C9613C")
    p.arc(cx - 4, 304, 42, 10, 200, 330, fill="#E8A078", width=2.6)
    # апельсин на борту, палочка корицы, бадьян
    _orange_slice(p, 344, 300, 32)
    p.line([(228, 306), (188, 252)], fill="#7A4A24", width=7)
    p.line([(226, 304), (192, 256)], fill="#B57A42", width=2.4)
    for k in range(8):
        a = k * math.tau / 8
        p.line([(166, 438), (166 + math.cos(a) * 11, 438 + math.sin(a) * 11)], fill="#5E3A22", width=3)
    _star5(p, 166, 438, 6, "#8A5A2E")
    # ягоды на блюдце
    for dx, dy, br, col, dk in ((148, 442, 12, "#C9484B", "#9E2F35"), (406, 440, 11, "#B84F72", "#8E3A57")):
        _berry(p, dx, dy, br, col, dk)
    _mint(p, 406, 424, math.radians(-50), 26)
    tile.alpha_composite(art)
    _steam(tile, cx, 224, height=104, spread=34, width=4.0, blur=2.2, color=(255, 253, 246, 160))


def _fried_egg(p, x, y, r, flip=False):
    for dx, dy, rx, ry in ((0, 0, r * 1.15, r * 0.82), (-r * 0.45, r * 0.10, r * 0.70, r * 0.62),
                           (r * 0.45, r * 0.05, r * 0.72, r * 0.60), (0, r * 0.28, r * 0.85, r * 0.55)):
        p.ell(cx=x + dx, cy=y + dy, rx=rx, ry=ry, fill="#FFFDF6", outline="#EDE3D0", width=1.4)
    yx, yy = x + (r * 0.12 if flip else -r * 0.06), y - r * 0.05
    p.ell(cx=yx, cy=yy, rx=r * 0.46, ry=r * 0.40, fill="#F2B33A", outline="#D99A2E", width=1.6)
    p.ell(cx=yx - r * 0.12, cy=yy - r * 0.12, rx=r * 0.20, ry=r * 0.14, fill="#FBD776")
    p.ell(cx=yx + r * 0.12, cy=yy + r * 0.10, rx=r * 0.10, ry=r * 0.08, fill="#E8A232")


def _tile_zavtrak(tile, pal, accent):
    cx, cy = 282, 438
    _soft_ellipse(tile, cx, cy + 16, 230, 42, (101, 65, 28, 68), 14)
    art = _layer()
    p = _Pen(art)
    _plate(p, cx, cy, 230, 58)
    # тост с маслом
    for k, (ox, oy) in enumerate(((0, 0), (10, -8))):
        p.rect(308 + ox, 314 + oy, 418 + ox, 404 + oy, r=14, fill="#D9A153", outline="#A9763A", width=2.4)
        p.rect(318 + ox, 324 + oy, 408 + ox, 394 + oy, r=10, fill="#F2D69A")
    p.rect(334, 332, 386, 366, r=6, fill="#FFE08A", outline="#E9BE5A", width=1.6)
    p.rect(340, 336, 370, 350, r=4, fill="#FFF0B0")
    # два глазуньи
    _fried_egg(p, 208, 356, 48, flip=False)
    _fried_egg(p, 270, 404, 46, flip=True)
    # бекон/помидоры и зелень
    for k in range(2):
        pts = [(138, 398 + k * 22), (170, 386 + k * 22), (204, 400 + k * 22), (238, 390 + k * 22)]
        p.line(pts, fill="#B8523A", width=13)
        p.line(pts, fill="#E08A6A", width=5)
    _tomato_p(p, 388, 420, 15)
    _mint(p, 258, 336, math.radians(-42), 32)
    # стакан сока сзади справа
    p.poly([(418, 250), (468, 250), (458, 344), (428, 344)], fill="#FFF3DC", outline="#E2C99F", width=2)
    p.poly([(422, 276), (464, 276), (458, 340), (428, 340)], fill="#F09A3E")
    p.poly([(424, 280), (464, 280), (462, 294), (426, 294)], fill="#F7B45E")
    p.line([(450, 252), (456, 232)], fill="#D64545", width=4)
    p.line([(436, 258), (436, 332)], fill="#FFFFFF", width=3)
    tile.alpha_composite(art)
    _steam(tile, 236, 250, height=76, spread=30, width=3.2, blur=1.8, color=(255, 253, 246, 120))


def _cutlet(p, x, y, rx, ry):
    p.ell(cx=x, cy=y + 8, rx=rx, ry=ry * 0.9, fill="#8E5424")
    p.ell(cx=x, cy=y, rx=rx, ry=ry, fill="#C9863C", outline="#8E5424", width=2.2)
    p.ell(cx=x - rx * 0.08, cy=y - ry * 0.10, rx=rx * 0.80, ry=ry * 0.76, fill="#E0A65A")
    p.arc(x, y, rx * 0.68, ry * 0.66, 200, 330, fill="#F7D08E", width=3)
    for k in range(3):
        p.ell(cx=x - rx * 0.35 + k * rx * 0.35, cy=y + ry * 0.10, rx=rx * 0.14, ry=ry * 0.10, fill="#B97632")


def _tile_obed(tile, pal, accent):
    # суп слева сзади
    soup_cx, soup_rim = 150, 292
    _soft_ellipse(tile, soup_cx, 390, 112, 22, (90, 62, 34, 60), 12)
    art = _layer()
    p = _Pen(art)
    _bowl(p, soup_cx, soup_rim, 92, 30, fill="#F6EEE0", outline="#C9B596", depth=60,
          inner_fill="#D9822B", accent=accent)
    p.ell(cx=soup_cx, cy=soup_rim, rx=78, ry=24, fill="#D9822B")
    p.ell(cx=soup_cx, cy=soup_rim - 2, rx=66, ry=18, fill="#E8A64A")
    p.ell(cx=soup_cx - 8, cy=soup_rim - 2, rx=20, ry=7, fill="#FFFDF6")
    for dx, dy in ((-34, 2), (16, 4), (34, -4), (-12, -8)):
        p.ell(cx=soup_cx + dx, cy=soup_rim + dy, rx=5, ry=4, fill="#6E9A4E")
    # основное блюдо справа
    cx, cy = 328, 440
    _soft_ellipse(tile, cx, cy + 16, 170, 34, (101, 65, 28, 68), 12)
    _plate(p, cx, cy, 164, 46)
    # горка риса
    p.ell(cx=270, cy=396, rx=74, ry=38, fill="#E8D5A8")
    p.ell(cx=266, cy=386, rx=58, ry=28, fill="#F2E4C2")
    for dx, dy in ((-30, -4), (-10, 4), (12, -6), (28, 2), (-22, 8), (6, 10), (-40, 4), (36, 10),
                   (0, -10), (20, -12)):
        p.ell(cx=270 + dx, cy=390 + dy, rx=7, ry=3.4, fill="#FFF6E0", outline="#D9BE86", width=0.8)
    _cutlet(p, 366, 372, 54, 36)
    _tomato_p(p, 398, 416, 16)
    _cucumber_slice(p, 420, 398, 22, 11)
    _mint(p, 330, 344, math.radians(-40), 28)
    # стакан компота
    p.poly([(444, 256), (486, 256), (478, 352), (452, 352)], fill="#FFF3DC", outline="#E2C99F", width=2)
    p.poly([(448, 284), (482, 284), (476, 348), (454, 348)], fill="#B8523A")
    p.poly([(448, 288), (480, 288), (479, 300), (449, 300)], fill="#D9826A")
    for dx, dy in ((460, 316), (470, 330), (458, 336)):
        p.ell(cx=dx, cy=dy, rx=5, ry=5, fill="#E8B04B")
    for k in range(2):
        p.line([(462 + k * 8, 256), (452 + k * 12, 196)], fill="#C9484B", width=3.4)
    tile.alpha_composite(art)
    _steam(tile, soup_cx, 214, height=78, spread=28, width=3.2, blur=1.8, color=(255, 253, 246, 130))


def _salmon_fillet(p, x, y, rx, ry):
    p.poly([(x - rx, y + ry * 0.55), (x - rx * 0.82, y - ry * 0.35), (x - rx * 0.1, y - ry * 0.78),
            (x + rx * 0.74, y - ry * 0.42), (x + rx, y + ry * 0.28), (x + rx * 0.5, y + ry * 0.72),
            (x - rx * 0.4, y + ry * 0.82)], fill="#D9704E", outline="#A84A32", width=2.4)
    p.poly([(x - rx * 0.86, y + ry * 0.45), (x - rx * 0.68, y - ry * 0.22), (x - rx * 0.06, y - ry * 0.6),
            (x + rx * 0.62, y - ry * 0.28), (x + rx * 0.84, y + ry * 0.24), (x + rx * 0.4, y + ry * 0.58),
            (x - rx * 0.34, y + ry * 0.64)], fill="#F09A76")
    for k in range(3):
        p.arc(x + k * rx * 0.38 - rx * 0.35, y, rx * 0.34, ry * 0.62, 20, 160, fill="#FBD0BC", width=3)
    p.poly([(x - rx * 0.95, y + ry * 0.44), (x - rx * 0.4, y + ry * 0.8), (x + rx * 0.52, y + ry * 0.7),
            (x + rx * 0.9, y + ry * 0.24), (x + rx * 0.86, y + ry * 0.44), (x + rx * 0.46, y + ry * 0.86),
            (x - rx * 0.42, y + ry * 0.92), (x - rx * 0.98, y + ry * 0.56)], fill="#5A5A5A")
    for k in range(6):
        p.ell(cx=x - rx * 0.5 + k * rx * 0.2, cy=y + ry * 0.3 + (k % 2) * 6, rx=4, ry=2.4, fill="#7E7E7E")


def _tile_uzhin(tile, pal, accent):
    cx, cy = 282, 440
    _soft_ellipse(tile, cx, cy + 16, 228, 42, (101, 65, 28, 68), 14)
    art = _layer()
    p = _Pen(art)
    _plate(p, cx, cy, 228, 56)
    _salmon_fillet(p, 264, 372, 98, 48)
    # спаржа/зелёная фасоль
    for k in range(4):
        x0 = 336 + k * 14
        y0 = 406 - k * 6
        p.line([(x0 - 64, y0 + 12), (x0 + 36, y0 - 26)], fill="#4F7A3A", width=8)
        p.line([(x0 - 60, y0 + 10), (x0 + 32, y0 - 26)], fill="#7FB35C", width=4)
        p.ell(cx=x0 + 40, cy=y0 - 28, rx=11, ry=7, fill="#3F6A2E")
    _lemon_slice(p, 348, 394, 26)
    _tomato_p(p, 156, 408, 18)
    _tomato_p(p, 192, 430, 13)
    for mx, my, r in ((188, 362, 15), (212, 382, 13), (160, 386, 12)):
        p.rect(mx - r, my - r * 0.7, mx + r, my + r * 0.7, r=7, fill="#C9A277", outline="#8A6A48", width=1.8)
        p.ell(cx=mx - 3, cy=my - 2, rx=r * 0.5, ry=r * 0.3, fill="#E3C6A2")
    _sprig(p, 240, 336, 46, math.radians(-52), "#4F7A3A")
    # свеча в стакане сзади справа
    cxx, cyy = 452, 328
    _glow(tile, cxx, cyy - 30, 80, 90, "#F5C868", alpha=0.40)
    p.rect(cxx - 24, cyy - 4, cxx + 24, cyy + 48, r=12, fill="#FBE9C8", outline="#D9B87A", width=2)
    p.rect(cxx - 15, cyy + 6, cxx + 15, cyy + 44, r=8, fill="#FFF3D6")
    p.line([(cxx, cyy + 4), (cxx, cyy - 6)], fill="#4B3A2C", width=2.4)
    p.poly([(cxx, cyy - 32), (cxx + 9, cyy - 14), (cxx, cyy - 6), (cxx - 9, cyy - 14)], fill="#E8912B")
    p.poly([(cxx, cyy - 25), (cxx + 5, cyy - 12), (cxx, cyy - 7), (cxx - 5, cyy - 12)], fill="#F6C85A")
    tile.alpha_composite(art)
    _steam(tile, 264, 200, height=92, spread=36, width=3.2, blur=2.0, color=(255, 253, 246, 115))


def _tile_perekus(tile, pal, accent):
    cx, cy = 282, 438
    _soft_ellipse(tile, cx, cy + 20, 230, 44, (90, 62, 34, 72), 14)
    art = _layer()
    p = _Pen(art)
    _wood_board(p, cx, cy + 2, 228, 54)
    # мисочка с йогуртом слева
    _soft_ellipse(tile, 164, 400, 74, 18, (90, 62, 34, 50), 8)
    _bowl(p, 164, 344, 72, 24, fill="#F7F1E6", outline="#CFC0AA", depth=46,
          inner_fill="#FFFDF6", accent=accent)
    p.ell(cx=164, cy=344, rx=56, ry=15, fill="#FFFDF6")
    for dx, dy, br, col, dk in ((148, 340, 10, "#C9484B", "#9E2F35"), (172, 344, 8, "#4A3E70", "#2D2448"),
                                (160, 348, 7, "#D4565A", "#A8353A")):
        _berry(p, dx, dy, br, col, dk, seeds=False)
    # веер яблочных долек справа
    for k in range(4):
        ang = math.radians(20 + k * 26)
        ax, ay = 372, 372
        p.poly([(ax, ay), (ax + math.cos(ang - 0.5) * 70, ay + math.sin(ang - 0.5) * 70),
                (ax + math.cos(ang) * 96, ay + math.sin(ang) * 96),
                (ax + math.cos(ang + 0.4) * 54, ay + math.sin(ang + 0.4) * 54)],
               fill="#F7E3C4", outline="#D64545", width=2)
        p.poly([(ax + 8, ay + 2), (ax + math.cos(ang) * 78, ay + math.sin(ang) * 78),
                (ax + math.cos(ang + 0.25) * 48, ay + math.sin(ang + 0.25) * 48)], fill="#FFF3DC")
    # сырные кубики, крекеры, орехи, сухофрукты
    for dx, dy, col in ((250, 420, "#F2C14E"), (286, 432, "#F7D27A"), (262, 446, "#E8B04B")):
        p.rect(dx - 18, dy - 14, dx + 18, dy + 14, r=5, fill=col, outline="#C99A2E", width=1.8)
        p.rect(dx - 12, dy - 10, dx + 4, dy + 2, r=3, fill="#FBE3A0")
    for dx, dy in ((336, 440), (404, 434), (376, 458)):
        p.ell(cx=dx, cy=dy, rx=24, ry=15, fill="#E0B26A", outline="#B9863C", width=1.8)
        for k in range(4):
            p.ell(cx=dx - 12 + k * 8, cy=dy - 3 + (k % 2) * 6, rx=2, ry=2, fill="#B9863C")
    for dx, dy, r in ((118, 380, 12), (96, 416, 10), (220, 388, 11)):
        p.ell(cx=dx, cy=dy, rx=r, ry=r * 0.78, fill="#B9824F", outline="#8A5A2E", width=1.6)
        p.arc(dx - 3, dy, r * 0.4, r * 0.6, 80, 280, fill="#7A4A24", width=1.8)
    for dx, dy, r, col in ((206, 438, 11, "#D98A3C"), (430, 398, 10, "#5D3A57"), (300, 388, 9, "#D98A3C")):
        p.ell(cx=dx, cy=dy, rx=r, ry=r * 0.72, fill=col, outline=_mix(col, "#000000", 0.25), width=1.4)
    _mint(p, 300, 356, math.radians(-42), 30)
    tile.alpha_composite(art)


def _grain_mound(p, x, y, rx, ry, base="#E8D5A8", light="#F2E4C2", grains=("#FFF6E0", "#EAD4A2", "#D9BE86"),
                 seed=19, n=28):
    p.ell(cx=x, cy=y, rx=rx, ry=ry, fill=base)
    p.ell(cx=x, cy=y - ry * 0.22, rx=rx * 0.80, ry=ry * 0.72, fill=light)
    rng = random.Random(seed)
    for _ in range(n):
        ang = rng.uniform(0, math.tau)
        rad = rng.random() ** 0.6
        gx = x + math.cos(ang) * rad * rx * 0.78
        gy = y - ry * 0.16 + math.sin(ang) * rad * ry * 0.58
        col = grains[rng.randrange(len(grains))]
        p.ell(cx=gx, cy=gy, rx=rng.uniform(5, 8), ry=rng.uniform(2.2, 3.6), fill=col,
              outline=_mix(col, "#A98850", 0.25), width=0.7)


def _avocado_half(p, x, y, rx, ry, angle=0.0):
    p.ell(cx=x, cy=y, rx=rx, ry=ry, fill="#3F6A2E", outline="#2F5222", width=2)
    p.ell(cx=x, cy=y, rx=rx * 0.86, ry=ry * 0.88, fill="#B5D486")
    p.ell(cx=x, cy=y, rx=rx * 0.68, ry=ry * 0.70, fill="#D9EAB2")
    p.ell(cx=x, cy=y + ry * 0.18, rx=rx * 0.30, ry=ry * 0.30, fill="#8A5A2E", outline="#5E3A1E", width=1.8)
    p.ell(cx=x - rx * 0.10, cy=y + ry * 0.10, rx=rx * 0.11, ry=ry * 0.10, fill="#B9824F")


def _tile_poleznoe(tile, pal, accent):
    cx, cy = 282, 438
    _soft_ellipse(tile, cx, cy + 16, 226, 42, (101, 65, 28, 68), 14)
    art = _layer()
    p = _Pen(art)
    _plate(p, cx, cy, 224, 56)
    # киноа/булгур
    _grain_mound(p, 214, 388, 92, 46, base="#D9C08A", light="#E8D5A8", grains=("#F6E6C4", "#D9BE86", "#BFA26A"))
    # авокадо
    _avocado_half(p, 366, 356, 50, 62)
    # половинка яйца, помидоры, нут, зелень
    p.ell(cx=150, cy=422, rx=30, ry=20, fill="#FFFDF6", outline="#E3D6C0", width=1.8)
    p.ell(cx=150, cy=420, rx=15, ry=11, fill="#F2C14E")
    p.ell(cx=146, cy=416, rx=5, ry=4, fill="#FBE08A")
    _tomato_p(p, 270, 430, 17)
    _tomato_p(p, 232, 446, 13)
    _tomato_p(p, 344, 434, 15)
    for dx, dy in ((186, 360), (200, 348), (170, 372), (198, 372)):
        p.ell(cx=dx, cy=dy, rx=6, ry=5, fill="#D9B36A", outline="#A98446", width=1.2)
    _cucumber_slice(p, 396, 424, 30, 15)
    _sprig(p, 300, 364, 42, math.radians(-58), "#4F7A3A")
    for dx, dy in ((260, 378), (310, 392), (344, 398)):
        p.ell(cx=dx, cy=dy, rx=3, ry=2, fill="#3F6A2E")
    tile.alpha_composite(art)


def _tile_zabeg(tile, pal, accent):
    cx, cy = 282, 438
    _soft_ellipse(tile, cx, cy + 20, 228, 44, (90, 62, 34, 72), 14)
    art = _layer()
    p = _Pen(art)
    _wood_board(p, cx, cy + 2, 228, 54)
    # бутылка воды
    p.rect(120, 276, 182, 444, r=26, fill="#DCEBF2", outline="#8FB3C9", width=2.4)
    p.rect(136, 252, 166, 282, r=6, fill="#3B7FA8", outline="#2F6486", width=1.8)
    p.rect(134, 268, 168, 280, r=4, fill="#5A9BC0")
    p.rect(128, 344, 174, 398, fill="#E6F0EA")
    p.rect(128, 360, 174, 380, fill=accent)
    p.rect(132, 330, 142, 424, r=5, fill="#F6FBFD")
    p.rect(150, 290, 156, 436, r=3, fill="#FFFFFF")
    for k in range(3):
        p.arc(151, 340 + k * 20, 9, 6, 200, 340, fill="#8FB3C9", width=2)
    # банан
    outer, inner = [], []
    for i in range(17):
        a = math.radians(192 + i * (150 / 16.0))
        outer.append((332 + math.cos(a) * 126, 444 + math.sin(a) * 128))
        inner.append((332 + math.cos(a) * 112, 444 + math.sin(a) * 96))
    p.poly(outer + inner[::-1], fill="#F2C14E", outline="#C99A2E", width=2.4)
    p.poly(outer[2:-2] + [(x, y + 10) for x, y in inner[::-1][2:-2]], fill="#F8D97A")
    for t in (0.25, 0.5, 0.75):
        idx = int(t * 16)
        ox, oy = outer[idx]
        ix, iy = inner[idx]
        p.line([(ox + (ix - ox) * 0.12, oy + (iy - oy) * 0.12),
                (ox + (ix - ox) * 0.86, oy + (iy - oy) * 0.86)], fill="#E0AE42", width=2.4)
    p.ell(cx=outer[0][0] + 3, cy=outer[0][1] - 3, rx=8, ry=5, fill="#6B4A2A")
    p.ell(cx=outer[-1][0] - 3, cy=outer[-1][1] - 3, rx=8, ry=5, fill="#6B4A2A")
    # энергетические шарики
    for bx, by, r in ((226, 430, 22), (266, 448, 21), (304, 436, 19)):
        p.ell(cx=bx, cy=by, rx=r, ry=r * 0.94, fill="#B9824F", outline="#8A5A2E", width=2)
        p.ell(cx=bx - r * 0.28, cy=by - r * 0.30, rx=r * 0.36, ry=r * 0.26, fill="#D9A46A")
        for dx, dy in ((-6, -2), (5, 4), (-2, 8), (8, -6), (-9, 5)):
            p.ell(cx=bx + dx, cy=by + dy, rx=2.6, ry=2.0, fill="#F6E6C4")
        p.ell(cx=bx + 2, cy=by - 3, rx=3, ry=2.4, fill="#5D3A2E")
    # миндаль и финики
    for ax, ay in ((170, 430), (196, 448), (410, 420)):
        p.ell(cx=ax, cy=ay, rx=14, ry=8, fill="#D9A46A", outline="#A9763A", width=1.6)
        p.line([(ax - 8, ay), (ax + 8, ay)], fill="#B9863C", width=1.6)
    for dx, dy in ((372, 444), (400, 452)):
        p.ell(cx=dx, cy=dy, rx=17, ry=10, fill="#6B4630", outline="#4A2E1E", width=1.8)
        p.line([(dx - 8, dy - 2), (dx + 8, dy + 2)], fill="#8A5E42", width=2)
    tile.alpha_composite(art)


def _tile_massa(tile, pal, accent):
    cx, cy = 282, 438
    _soft_ellipse(tile, cx, cy + 16, 230, 42, (101, 65, 28, 68), 14)
    art = _layer()
    p = _Pen(art)
    # стакан молока сзади справа
    p.poly([(432, 262), (486, 262), (478, 362), (440, 362)], fill="#F6FBFD", outline="#BFD3DE", width=2.2)
    p.poly([(436, 288), (482, 288), (476, 358), (442, 358)], fill="#FFFDF6")
    p.poly([(438, 292), (480, 292), (478, 306), (440, 306)], fill="#F2F6F8")
    p.line([(446, 272), (448, 348)], fill="#FFFFFF", width=4)
    _plate(p, cx, cy, 230, 58)
    # рис
    _grain_mound(p, 198, 386, 86, 46, seed=29, n=24)
    # мясо/курица двумя кусками
    for mx, my, rx, ry in ((334, 356, 62, 40), (356, 386, 52, 34)):
        p.ell(cx=mx, cy=my + 7, rx=rx, ry=ry * 0.86, fill="#8E5424")
        p.ell(cx=mx, cy=my, rx=rx, ry=ry, fill="#C9863C", outline="#8E5424", width=2.2)
        p.ell(cx=mx - rx * 0.08, cy=my - ry * 0.10, rx=rx * 0.78, ry=ry * 0.72, fill="#E0A65A")
        for k in range(3):
            p.line([(mx - rx * 0.6, my - 12 + k * 12), (mx + rx * 0.3, my - 20 + k * 12)], fill="#8E5424", width=3.4)
    # половинки яйца
    for ex, ey, r in ((252, 424, 26), (306, 434, 24)):
        p.ell(cx=ex, cy=ey, rx=r, ry=r * 0.74, fill="#FFFDF6", outline="#E3D6C0", width=1.8)
        p.ell(cx=ex, cy=ey, rx=r * 0.46, ry=r * 0.34, fill="#F2C14E")
        p.ell(cx=ex - r * 0.14, cy=ey - r * 0.08, rx=r * 0.12, ry=r * 0.08, fill="#FBE08A")
    _broccoli(p, 420, 404, 30)
    _tomato_p(p, 386, 438, 15)
    _sprig(p, 286, 344, 40, math.radians(-58), "#4F7A3A")
    tile.alpha_composite(art)


def _tile_balans(tile, pal, accent):
    cx, cy = 282, 438
    _soft_ellipse(tile, cx, cy + 16, 230, 42, (101, 65, 28, 68), 14)
    art = _layer()
    p = _Pen(art)
    _plate(p, cx, cy, 228, 56)
    _salmon_fillet(p, 226, 350, 84, 40)
    # гречка
    _grain_mound(p, 208, 412, 76, 34, base="#A98558", light="#C9A878", grains=("#E0C08A", "#B8925E", "#8E6A42"),
                 seed=37, n=26)
    # брокколи, авокадо, помидоры, орехи
    _broccoli(p, 396, 380, 38)
    _avocado_half(p, 320, 392, 34, 42)
    _tomato_p(p, 366, 430, 15)
    _tomato_p(p, 334, 444, 12)
    _lemon_slice(p, 170, 372, 22)
    for nx, ny in ((250, 386), (274, 400)):
        p.ell(cx=nx, cy=ny, rx=12, ry=9, fill="#C99A5E", outline="#8A5C2A", width=1.6)
        p.arc(nx - 2, ny, 5, 7, 80, 280, fill="#8A5C2A", width=1.8)
    _mint(p, 268, 330, math.radians(-40), 30)
    for dx, dy in ((360, 410), (386, 452), (300, 358), (228, 376)):
        p.ell(cx=dx, cy=dy, rx=2.2, ry=2.2, fill="#F6E6C4")
    tile.alpha_composite(art)


def _spice_pile(p, x, y, r, col, dark=None):
    p.ell(cx=x, cy=y, rx=r, ry=r * 0.42, fill=dark or _mix(col, "#000000", 0.18))
    p.ell(cx=x, cy=y - r * 0.10, rx=r * 0.86, ry=r * 0.46, fill=col)
    p.ell(cx=x, cy=y - r * 0.34, rx=r * 0.58, ry=r * 0.44, fill=_mix(col, "#FFFFFF", 0.18))
    p.ell(cx=x - r * 0.16, cy=y - r * 0.5, rx=r * 0.24, ry=r * 0.20, fill=_mix(col, "#FFFFFF", 0.36))


def _tile_ayurveda(tile, pal, accent):
    cx = 282
    _soft_ellipse(tile, cx, 466, 220, 40, (90, 62, 34, 68), 14)
    art = _layer()
    p = _Pen(art)
    _wood_board(p, cx, 432, 224, 52, col="#D2A878", dark="#A9764A", light="#E3C298")
    # специи вокруг чаши
    _spice_pile(p, 108, 426, 34, "#E8B93A", "#B98C2A")
    _spice_pile(p, 452, 420, 32, "#C9483A", "#8E2F2A")
    _spice_pile(p, 164, 460, 26, "#6E9A48", "#4A6E30")
    _spice_pile(p, 412, 462, 24, "#7A4A2A", "#4A2A16")
    # центральная чаша с далом
    _soft_ellipse(tile, cx, 448, 132, 28, (90, 62, 34, 62), 12)
    _bowl(p, cx, 330, 140, 44, fill="#EADFC8", outline="#B99A6A", depth=82,
          inner_fill="#E8A63A", accent=accent)
    p.ell(cx=cx, cy=330, rx=124, ry=36, fill="#E8A63A")
    p.ell(cx=cx, cy=328, rx=108, ry=28, fill="#F2B84C")
    # гхи и сливки-свирл, кинза, томаты, тмин
    p.arc(cx - 6, 328, 62, 18, 200, 350, fill="#FBE08A", width=5)
    p.arc(cx + 8, 330, 26, 8, 10, 200, fill="#FFFDF6", width=4)
    for dx, dy, r, col in ((-64, -4, 11, "#C9483A"), (58, 2, 10, "#C9483A"), (-20, -10, 9, "#D9822B"),
                           (26, 6, 8, "#D9822B")):
        p.ell(cx=cx + dx, cy=330 + dy, rx=r, ry=r * 0.62, fill=col, outline=_mix(col, "#000000", 0.22), width=1.2)
    for dx, dy in ((-44, 2), (0, 10), (40, -2), (74, 4), (-84, 2), (-10, -6)):
        p.ell(cx=cx + dx, cy=330 + dy, rx=4.5, ry=2.8, fill="#3C3028")
    for dx, dy, ang in ((-30, -14, -60), (10, -16, -100), (46, -10, -40), (-70, -8, -130)):
        _leaf_p(p, cx + dx, 330 + dy, 26, 7, math.radians(ang), "#4F7A3A", vein=False)
    # имбирь, бадьян, палочка корицы
    p.ell(cx=506, cy=452, rx=26, ry=14, fill="#D9B36A", outline="#A98446", width=1.8)
    for k in range(3):
        p.arc(494 + k * 12, 452, 8, 7, 0, 240, fill="#B99658", width=2)
    _star5(p, 382, 462, 13, "#5E3A22")
    _star5(p, 382, 462, 6, "#8A5A2E", inner=0.5)
    p.line([(66, 442), (120, 430)], fill="#7A4A24", width=8)
    p.line([(68, 440), (118, 430)], fill="#B57A42", width=2.4)
    tile.alpha_composite(art)
    _steam(tile, cx, 222, height=98, spread=38, width=3.8, blur=2.2, color=(255, 250, 236, 140))


def _tile_vozmozhnosti(tile, pal, accent):
    cx = 282
    _soft_ellipse(tile, cx, 466, 172, 32, (90, 62, 34, 72), 16)
    art = _layer()
    p = _Pen(art)
    # планшет
    p.rect(148, 236, 418, 452, r=32, fill="#B9AFA2")
    p.rect(140, 224, 410, 440, r=32, fill="#2B2622", outline="#4A4038", width=2.4)
    p.rect(158, 244, 392, 420, r=20, fill="#FBF7F2")
    p.ell(cx=275, cy=430, rx=13, ry=4.4, fill="#5E544A")
    # мини-карточка на экране
    p.rect(174, 258, 250, 282, r=12, fill=_mix(accent, "#FFFFFF", 0.72), outline=_mix(accent, "#FFFFFF", 0.4), width=1.6)
    p.ell(cx=188, cy=270, rx=5, ry=5, fill=accent)
    p.line([(198, 270), (236, 270)], fill=accent, width=4)
    p.rect(174, 298, 268, 314, r=6, fill=INK)
    p.rect(174, 324, 240, 338, r=6, fill=INK)
    p.rect(174, 352, 226, 360, r=4, fill=accent)
    p.rect(174, 374, 228, 382, r=4, fill=_mix(accent, "#FFFFFF", 0.4))
    p.rect(174, 392, 210, 400, r=4, fill="#D9CFC2")
    # правая плитка на экране
    p.rect(276, 258, 378, 394, r=18, fill=_mix(accent, pal["circle"], 0.30), outline=_mix(accent, "#FFFFFF", 0.5), width=1.6)
    p.ell(cx=327, cy=316, rx=36, ry=12, fill="#FFFFFF", outline="#D9CFC2", width=1.4)
    p.ell(cx=327, cy=306, rx=26, ry=9, fill=pal.get("soft", "#F7D9A0"), outline="#D9B87A", width=1.4)
    p.ell(cx=327, cy=300, rx=17, ry=6, fill="#FFFFFF")
    for k in range(3):
        p.arc(327, 292 - k * 7, 9, 14, 200, 340, fill=_mix(accent, "#FFFFFF", 0.55), width=2.4)
    p.ell(cx=327, cy=360, rx=26, ry=7, fill="#D9CFC2")
    # стилус/карандаш справа
    p.line([(432, 428), (508, 302)], fill="#C99A5E", width=11)
    p.line([(432, 428), (508, 302)], fill="#E4C088", width=5)
    p.poly([(432, 428), (452, 412), (442, 440)], fill="#2B2622")
    p.line([(496, 300), (510, 300)], fill=accent, width=7)
    # искры и звёзды
    for sx, sy, r, col in ((124, 214, 20, accent), (438, 214, 22, "#F2C14E"), (468, 376, 13, accent),
                           (94, 350, 12, "#E0A84E"), (390, 182, 10, accent)):
        _star5(p, sx, sy, r, col, outline=_mix(col, "#000000", 0.18), width=1.6, inner=0.34)
    for sx, sy in ((370, 206), (112, 408), (492, 242)):
        p.ell(cx=sx, cy=sy, rx=4.2, ry=4.2, fill=_mix(accent, "#FFFFFF", 0.35))
    _mint(p, 132, 416, math.radians(-46), 34)
    tile.alpha_composite(art)


# ---------- реестр героев по коду блюда ----------

_HEROES = {
    "блины": _tile_bliny,
    "сочиво": _tile_sochivo,
    "оладьи": _tile_oladyi,
    "сырники": _tile_syrniki,
    "начинки": _tile_nachinki,
    "выпечка": _tile_vypechka,
    "пирог": _tile_pirog,
    "ягодный пирог": _tile_yagodny_pirog,
    "осенний пирог": _tile_osenny_pirog,
    "кулич": _tile_kulich,
    "пасха": _tile_pascha,
    "крашенки": _tile_krashenki,
    "закуска": _tile_zakuska,
    "салат": _tile_salat,
    "горячее": _tile_goryachee,
    "суп": _tile_sup,
    "щи": _tile_shchi,
    "рыба": _tile_ryba,
    "гарнир": _tile_garnir,
    "мясо": _tile_myaso,
    "овощи": _tile_ovoshi,
    "гриль": _tile_grill,
    "десерт": _tile_desert,
    "напиток": _tile_napitok,
    "завтрак": _tile_zavtrak,
    "обед": _tile_obed,
    "ужин": _tile_uzhin,
    "перекус": _tile_perekus,
    "полезное": _tile_poleznoe,
    "забег": _tile_zabeg,
    "масса": _tile_massa,
    "баланс": _tile_balans,
    "аюрведа": _tile_ayurveda,
    "возможности": _tile_vozmozhnosti,
    "крупы": _tile_garnir,
    "фрукты": _tile_perekus,
    "кутья": _tile_sochivo,
}







