#!/usr/bin/env python3
"""Промо-набор «Что умеет Кухонный помощник»: 9 рисованных карточек 1200×900.

Рисует фирменные карточки без нейросети и сети (cards.py), сохраняет PNG в папку
и печатает список файлов. Работает и локально, и на сервере.

    python scripts/make_promo_cards.py --out promo_cards
    python scripts/make_promo_cards.py --out promo_cards --season spring

--season подменяет сезонный стиль у карточек, у которых он сезонный (обложка
остаётся нейтральной, праздничные — своими). Без флага у каждой карточки свой стиль.
"""
import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import cards  # noqa: E402

SEASONAL = {"spring", "summer", "autumn", "winter"}


def main() -> int:
    parser = argparse.ArgumentParser(description="Нарисовать промо-набор из 9 карточек 1200×900")
    parser.add_argument("--out", default="promo_cards", help="папка для PNG (по умолчанию promo_cards)")
    parser.add_argument("--season", default="", choices=["", *sorted(cards.PALETTES)],
                        help="подменить сезонный стиль карточек")
    args = parser.parse_args()

    folder = os.path.abspath(os.path.expanduser(args.out))
    os.makedirs(folder, exist_ok=True)

    items = cards.promo_cards()
    if args.season:
        for item in items:
            if item["style"] in SEASONAL:
                item["style"] = args.season
                item["png"] = cards.post_card(item["title"], item["subtitle"], style=args.season,
                                              size=(1200, 900), badge=item["badge"])

    for item in items:
        path = os.path.join(folder, item["filename"])
        with open(path, "wb") as f:
            f.write(item["png"])
        print(f"{path}  {len(item['png']) // 1024} КБ  {item['title']}")
    print(f"\nГотово: {len(items)} карточек 1200×900 в {folder}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
