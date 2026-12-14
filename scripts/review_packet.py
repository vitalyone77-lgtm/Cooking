#!/usr/bin/env python3
"""Компактный пакет для ревью старшей моделью («слоном»).

Печатает ветку, базу сравнения, `git diff --stat`, список изменённых файлов и
коммиты ветки. Полный дифф не печатается: ревьюер читает его сам через git,
поэтому пакет остаётся коротким и не жжёт токены.

Использование:
    python scripts/review_packet.py            # база: origin/main, иначе main
    python scripts/review_packet.py --base HEAD~1
"""
from __future__ import annotations

import argparse
import subprocess
import sys


def git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], text=True, capture_output=True, encoding="utf-8", errors="replace"
    ).stdout.strip()


def pick_base(explicit: str | None) -> str:
    if explicit:
        return explicit
    for ref in ("origin/main", "main"):
        if subprocess.run(
            ["git", "rev-parse", "--verify", "--quiet", ref],
            capture_output=True,
        ).returncode == 0:
            return ref
    return "HEAD"


def main() -> int:
    try:
        sys.stdout.reconfigure(errors="replace")
    except Exception:  # noqa: BLE001
        pass

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", help="база сравнения (по умолчанию origin/main или main)")
    args = parser.parse_args()

    base = pick_base(args.base)
    branch = git("rev-parse", "--abbrev-ref", "HEAD") or "?"
    head = git("rev-parse", "--short", "HEAD") or "?"

    print("== Пакет ревью ==")
    print(f"ветка: {branch} ({head})")
    print(f"база:  {base}")

    commits = git("log", "--oneline", f"{base}..HEAD")
    print("\n== Коммиты ветки ==")
    print(commits or "нет")

    stat = git("diff", "--stat", base)
    print("\n== Изменения (git diff --stat) ==")
    print(stat or "нет изменений относительно базы")

    files = git("diff", "--name-status", base)
    print("\n== Файлы ==")
    print(files or "нет")

    dirty = git("status", "--porcelain")
    if dirty:
        print("\n== Незакоммиченное ==")
        print(dirty)

    print("\n== Что приложить к пакету ==")
    print("- задание одной-двумя строками;")
    print("- команду тестов и строки OK/SKIP/FAIL (без полных логов);")
    print("- на что смотреть особенно.")
    print("\nПолный дифф не печатается: `git diff <база>` ревьюер выполнит сам.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
