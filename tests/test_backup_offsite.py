"""Ночная копия: офсайт-архив проверяется после отправки и не пропадает молча.

Аудит 14.12.2026: при отсутствии rclone шаг молча пропускался, а успешная выгрузка
нигде не подтверждалась — сбой облака оставался незамеченным.
"""
import os
import shutil
import sys
from pathlib import Path

PROJ = "/tmp/ct"
os.chdir(PROJ)
sys.path.insert(0, PROJ)

import backup

fails = []


def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
    if not cond:
        fails.append(name)


class FakeRun:
    def __init__(self, returncode=0, stdout="", stderr=""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def make_folder(name="2026-12-14"):
    folder = Path(PROJ) / "_backup_tmp" / name
    shutil.rmtree(folder.parent, ignore_errors=True)
    folder.mkdir(parents=True)
    (folder / "accounts.db").write_text("x", encoding="utf-8")
    return folder


def with_rclone(present=True):
    old = backup.shutil.which
    backup.shutil.which = lambda name: ("/usr/bin/rclone" if present and name == "rclone" else None)
    return old


# 1. rclone не установлен — шаг не считается ошибкой и ничего не запускает
folder = make_folder()
old_which = with_rclone(False)
old_run = backup.subprocess.run
backup.subprocess.run = lambda *a, **k: (_ for _ in ()).throw(AssertionError("rclone не должен запускаться"))
try:
    check("без rclone — тихий пропуск (None)", backup.offsite(folder, "gdrive:Cooking-backups") is None)
finally:
    backup.shutil.which = old_which
    backup.subprocess.run = old_run

# 2. успешная отправка: архив есть в облаке, ошибки нет, временный архив удалён
folder = make_folder()
calls = []


def run_ok(cmd, **kw):
    calls.append(cmd)
    if cmd[1] == "lsf":
        return FakeRun(stdout="2026-12-13.tar.gz\n2026-12-14.tar.gz\n")
    return FakeRun()


old_which = with_rclone(True)
backup.subprocess.run = run_ok
try:
    err = backup.offsite(folder, "gdrive:Cooking-backups")
    check("успех: ошибки нет", err is None, str(err))
    check("успех: отправка, чистка и проверка выполнены",
          [c[1] for c in calls] == ["copyto", "delete", "lsf"], str([c[1] for c in calls]))
    check("успех: временный архив убран", not (folder.parent / (folder.name + ".tar.gz")).exists())
finally:
    backup.shutil.which = old_which
    backup.subprocess.run = old_run

# 3. отправили, но в облаке архива нет — это ошибка, а не успех
folder = make_folder()


def run_missing(cmd, **kw):
    if cmd[1] == "lsf":
        return FakeRun(stdout="2026-12-13.tar.gz\n")
    return FakeRun()


old_which = with_rclone(True)
backup.subprocess.run = run_missing
try:
    err = backup.offsite(folder, "gdrive:Cooking-backups")
    check("архива нет в облаке — названа ошибка", bool(err) and "не найден" in err, str(err))
finally:
    backup.shutil.which = old_which
    backup.subprocess.run = old_run

# 4. сбой rclone copyto — ошибка с текстом
folder = make_folder()


def run_fail(cmd, **kw):
    return FakeRun(returncode=1, stderr="Fatal error: directory not found")


old_which = with_rclone(True)
backup.subprocess.run = run_fail
try:
    err = backup.offsite(folder, "gdrive:Cooking-backups")
    check("сбой облака — ошибка", bool(err) and "облако" in err, str(err))
finally:
    backup.shutil.which = old_which
    backup.subprocess.run = old_run

# 5. run() без источников: папка копии создаётся, ошибок нет
folder = Path(PROJ) / "_backup_tmp" / "run"
shutil.rmtree(folder.parent, ignore_errors=True)
old_sources = backup.sources
old_prune = backup.prune
backup.sources = lambda: ([], [], [])
backup.prune = lambda *a, **k: []
try:
    out, errs = backup.run(dest=folder.parent, today=__import__("datetime").date(2026, 12, 14))
    check("run(): папка создана", out.is_dir() and out.name == "2026-12-14", str(out))
    check("run(): ошибок нет", errs == [], str(errs))
finally:
    backup.sources = old_sources
    backup.prune = old_prune
    shutil.rmtree(folder.parent, ignore_errors=True)

print("ИТОГ:", "все проверки прошли" if not fails else f"провалов: {len(fails)} — {fails}")
sys.exit(1 if fails else 0)
