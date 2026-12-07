"""
Публичная страница рецепта (/r/<адрес>): рецепт текстом и карточка-картинка. Нужна, чтобы ВКонтакте и мессенджеры показывали
под ссылкой красивое превью (метки og:*), а поисковики находили рецепт. Все данные экранируются.
"""
import html
import io
import re

from PIL import Image, ImageOps

SLUG_RE = re.compile(r"^[a-z0-9-]{3,80}$")
DEFAULT_SIZE = (1200, 630)


def image_size(data: bytes | None) -> tuple[int, int]:
    """Реальный размер картинки для og:image:width/height; 1200×630, если файл не читается."""
    try:
        with Image.open(io.BytesIO(data or b"")) as im:
            return im.size
    except Exception:  # noqa: BLE001
        return DEFAULT_SIZE


def image_mime(data: bytes | None) -> str:
    """Тип картинки по сигнатуре: нейросети отдают JPEG, карточки — PNG."""
    b = data or b""
    if b[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if b[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if b[:4] == b"RIFF" and b[8:12] == b"WEBP":
        return "image/webp"
    if b[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    return "image/png"


def prepare_og_image(data: bytes | None) -> bytes:
    """Готовит превью для ВК: горизонтальный кадр 1200×630 (пропорции 1.91:1), иначе ВК отклоняет
    ссылку правилом link_photo_sizing_rule. Квадратные картинки нейросети обрезаются по центру.
    Уже готовый 1200×630 и нечитаемые байты возвращаются как есть — публикация не ломается."""
    if not data:
        return b""
    try:
        with Image.open(io.BytesIO(data)) as im:
            im.load()
            if im.size == DEFAULT_SIZE:
                return data
            fmt = (im.format or "").upper()
            im = ImageOps.exif_transpose(im)
            fitted = ImageOps.fit(im, DEFAULT_SIZE, Image.Resampling.LANCZOS)
            out = io.BytesIO()
            if fmt == "PNG":
                if fitted.mode not in ("RGB", "RGBA", "L"):
                    fitted = fitted.convert("RGBA")
                fitted.save(out, "PNG", optimize=True)
            else:
                if fitted.mode in ("RGBA", "LA", "P"):
                    fitted = fitted.convert("RGBA")
                    bg = Image.new("RGB", fitted.size, (255, 255, 255))
                    bg.paste(fitted, mask=fitted.split()[-1])
                    fitted = bg
                elif fitted.mode != "RGB":
                    fitted = fitted.convert("RGB")
                fitted.save(out, "JPEG", quality=90, optimize=True)
            return out.getvalue()
    except Exception:  # noqa: BLE001
        return data


def _description(title: str, body: str) -> str:
    m = re.search(r"Калорийность:[^\n]+", body or "")
    kcal = f" {m.group(0).strip()}." if m else ""
    return f"Рецепт: {title}.{kcal} Продукты и пошаговое приготовление. Подобрать рецепт под себя можно в боте и на сайте."[:300]


def render(recipe: dict, slug: str, base: str, bot_username: str, image: bytes | None = None) -> str:
    title = html.escape(recipe["title"])
    body = html.escape(recipe["body"])
    desc = html.escape(_description(recipe["title"], recipe["body"]))
    url = f"{base}/r/{slug}"
    img = f"{base}/rimg/{slug}.png"
    width, height = image_size(image)
    bot = f"https://t.me/{html.escape(bot_username)}?start=ref_site"
    return f"""<!doctype html>
<html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}: рецепт и КБЖУ | Кухонный помощник</title>
<meta name="description" content="{desc}">
<link rel="canonical" href="{url}">
<meta property="og:type" content="article"><meta property="og:site_name" content="Кухонный помощник">
<meta property="og:title" content="{title}"><meta property="og:description" content="{desc}">
<meta property="og:url" content="{url}"><meta property="og:image" content="{img}">
<meta property="og:image:width" content="{width}"><meta property="og:image:height" content="{height}">
<meta name="twitter:card" content="summary_large_image">
<style>
:root{{--bg:#FBF7F2;--fg:#2B2622;--muted:#6B625A;--line:#E7DED3;--primary:#2F6B4F;--on:#fff;--soft:#E6F0EA;color-scheme:light}}
@media (prefers-color-scheme:dark){{:root{{--bg:#1A1714;--fg:#F1EAE2;--muted:#B5AA9E;--line:#3A342E;--primary:#7CC5A0;--on:#10261B;--soft:#24352C;color-scheme:dark}}}}
body{{margin:0;background:var(--bg);color:var(--fg);font:17px/1.6 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Arial,sans-serif}}
main{{max-width:720px;margin:0 auto;padding:16px}}
h1{{font-size:28px;line-height:1.25;margin:12px 0}}
img{{width:100%;height:auto;border-radius:16px;border:1px solid var(--line)}}
.recipe{{white-space:pre-wrap;word-wrap:break-word;margin:16px 0}}
.cta{{background:var(--soft);border-radius:16px;padding:16px;margin:20px 0}}
.btn{{display:block;text-align:center;background:var(--primary);color:var(--on);text-decoration:none;font-weight:600;padding:14px 16px;border-radius:14px;margin-top:10px}}
.note{{color:var(--muted);font-size:14px}}
</style></head><body><main>
<p class="note"><a href="/" style="color:inherit">Кухонный помощник</a></p>
<h1>{title}</h1>
<img src="{img}" width="{width}" height="{height}" alt="{title}">
<div class="recipe">{body}</div>
<div class="cta"><strong>Хотите рецепт под свои продукты, время и цель по КБЖУ?</strong>
<a class="btn" href="{base}/?utm_source=recipe">Открыть сайт</a>
<a class="btn" href="{bot}">Бот в Telegram</a></div>
<p class="note">Калории и БЖУ приблизительные и не заменяют рекомендации врача. Если у вас аллергия, проверяйте состав.</p>
</main></body></html>"""
