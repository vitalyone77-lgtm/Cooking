#!/usr/bin/env python3
"""Drift-check документации (информационный).

Сверяет с фактом:
  * последний коммит, менявший код, указанный в docs/ARCHITECTURE.md и docs/STATE.md
    (коммиты одних документов, *.md и самого drift-check не считаются — иначе
    проверка ругалась бы на собственные правки);
  * число тестов (tests/test_*.py);
  * список таблиц accounts.SCHEMA с разделом хранения в ARCHITECTURE.md.

Всегда завершается с кодом 0: расхождения печатаются, но не блокируют работу.
В общий прогон тестов (tests/run_all.sh) намеренно не включён.
"""
import glob
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS = ["docs/ARCHITECTURE.md", "docs/STATE.md"]


def say(msg):
    print(msg)


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


def last_code_commit():
    """Последний коммит, менявший код.

    Исключены docs/, все *.md и сам scripts/check_drift.py: коммит одних документов
    не должен сдвигать «факт» и давать ложное расхождение.
    """
    try:
        out = subprocess.check_output(
            ["git", "-C", ROOT, "log", "-1", "--format=%h", "--",
             ".", ":(exclude)docs", ":(exclude)*.md", ":(exclude)scripts/check_drift.py"],
            stderr=subprocess.DEVNULL, text=True,
        )
        return out.strip() or None
    except Exception:
        return None


def test_count():
    return len(glob.glob(os.path.join(ROOT, "tests", "test_*.py")))


def schema_tables():
    text = read("accounts.py")
    mt = re.search(r'SCHEMA\s*=\s*"""(.*?)"""', text, re.S)
    if not mt:
        return []
    return re.findall(r"CREATE TABLE(?: IF NOT EXISTS)?\s+(\w+)", mt.group(1))


def doc_tables(text):
    mt = re.search(r"<!--\s*SCHEMA-TABLES:START\s*-->(.*?)<!--\s*SCHEMA-TABLES:END\s*-->", text, re.S)
    if not mt:
        return None
    return re.findall(r"`([a-z_][a-z0-9_]*)`", mt.group(1))


def main():
    try:
        sys.stdout.reconfigure(errors="replace")
    except Exception:
        pass

    head = last_code_commit()
    tests = test_count()
    tables = schema_tables()

    say("== Drift-check документации (информационный) ==")
    say(f"Факт: коммит {head or '—'}, тестов {tests}, таблиц accounts.SCHEMA {len(tables)}.")

    problems = []
    for rel in DOCS:
        try:
            text = read(rel)
        except FileNotFoundError:
            problems.append(f"{rel}: файл не найден")
            continue
        name = os.path.basename(rel)

        mt = re.search(r"последний коммит\s+`([0-9a-f]{7,40})`", text)
        if not mt:
            problems.append(f"{name}: не найден «последний коммит `...`»")
        elif head and not (head.startswith(mt.group(1)) or mt.group(1).startswith(head)):
            problems.append(f"{name}: коммит {mt.group(1)} ≠ факт {head}")

        mt = re.search(r"(\d+)\s+тест", text)
        if not mt:
            problems.append(f"{name}: не найдено число тестов")
        elif int(mt.group(1)) != tests:
            problems.append(f"{name}: тестов {mt.group(1)} ≠ факт {tests}")

        if rel.endswith("ARCHITECTURE.md"):
            got = doc_tables(text)
            if got is None:
                problems.append(f"{name}: нет блока SCHEMA-TABLES:START/END")
            else:
                missing = [t for t in tables if t not in got]
                extra = [t for t in got if t not in tables]
                if missing:
                    problems.append(f"{name}: не описаны таблицы: {', '.join(missing)}")
                if extra:
                    problems.append(f"{name}: описаны лишние таблицы: {', '.join(extra)}")
                if len(got) != len(set(got)):
                    problems.append(f"{name}: таблицы в блоке повторяются")

    if problems:
        say("Расхождения:")
        for p in problems:
            say("  - " + p)
    else:
        say("Расхождения: нет.")
    say("Отчёт информационный; exit 0.")
    return 0


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # drift-check никогда не ломает сборку
        print("Drift-check: внутренняя ошибка —", e)
    sys.exit(0)
