"""
Параллельный запуск тестов Cooking: N потоков, каждый на своей копии проекта.

Зачем: тесты жёстко зашивают путь /tmp/ct и пишут рядом с собой базы и временные
файлы. check.ps1 готовит по копии на поток (путь в копии заменяется на /tmp/ct_jN)
и передаёт сюда манифест. Этот скрипт гоняет тесты, печатает строки по мере
готовности и пишет отчёт с деталями провалов.

Почему не PowerShell: [Diagnostics.Process] с редиректом потоков внутри Start-Job
на Windows не запускает дочерний процесс (виснет), поэтому потоки ведёт Python.

Использование:
    python tests/run_tests.py --manifest manifest.json

Манифест (JSON):
    {"total": 79, "timeout": 240, "logdir": "...", "report": "...",
     "jobs": [{"root": "C:/tmp/ct_j1", "names": ["test_lists", "test_book"]}, ...]}

Код возврата: 0 — все тесты прошли, 1 — есть провалы.
"""
import argparse
import concurrent.futures
import json
import os
import re
import subprocess
import sys
import threading
import time

PASS_RE = re.compile(r"(?m)^PASS ")
FAIL_RE = re.compile(r"(?m)^(?:FAIL |ИТОГ: ПРОВАЛЕНО|Traceback \(most recent call last\))")
LOAD_OK_RE = re.compile(r"(?m)^ИТОГ:\s*ВСЁ ОК")

PRINT_LOCK = threading.Lock()


def _run_once(python, root, test_path, extra, timeout):
    """Один запуск одного теста. Возвращает (output, exit_code, seconds, timed_out)."""
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    env["PYTHONUNBUFFERED"] = "1"
    started = time.monotonic()
    try:
        proc = subprocess.run(
            [python, test_path] + extra,
            cwd=root,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=timeout,
        )
        output = (proc.stdout or b"").decode("utf-8", "replace")
        return output, proc.returncode, time.monotonic() - started, False
    except subprocess.TimeoutExpired as e:
        output = (e.stdout or b"").decode("utf-8", "replace")
        return output, -1, time.monotonic() - started, True
    except Exception as e:  # noqa: BLE001 — тест должен попасть в отчёт, а не уронить раннер
        return f"не удалось запустить тест: {e!r}", -1, time.monotonic() - started, False


def run_test(python, root, name, timeout, logdir):
    """Прогнать тест (test_load — двумя режимами) и вернуть запись для отчёта."""
    test_path = os.path.join(root, "tests", name + ".py")
    arg_sets = [["bot"], ["web"]] if name == "test_load" else [[]]

    combined = ""
    seconds = 0.0
    exit_code = 0
    timed_out = False
    run_ok = True
    load_runs = 0
    load_ok_runs = 0

    for extra in arg_sets:
        output, code, took, hit_timeout = _run_once(python, root, test_path, extra, timeout)
        combined += output + "\n"
        seconds += took
        if hit_timeout:
            timed_out = True
            run_ok = False
        if code != 0:
            exit_code = code
            run_ok = False
        if name == "test_load":
            load_runs += 1
            if LOAD_OK_RE.search(output):
                load_ok_runs += 1

    if FAIL_RE.search(combined):
        run_ok = False

    pass_count = len(PASS_RE.findall(combined))
    if name == "test_load":
        if load_runs == 0 or load_ok_runs != load_runs:
            run_ok = False
    elif pass_count == 0:
        run_ok = False

    log_path = os.path.join(logdir, re.sub(r"[^\w.-]", "_", name) + ".log")
    with open(log_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(combined)

    return {
        "name": name,
        "ok": run_ok,
        "timed_out": timed_out,
        "exit_code": exit_code,
        "seconds": seconds,
        "pass_count": pass_count,
        "log": log_path,
        "output": combined,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Параллельный запуск тестов Cooking")
    parser.add_argument("--manifest", required=True)
    args = parser.parse_args()

    with open(args.manifest, encoding="utf-8") as f:
        manifest = json.load(f)

    python = manifest.get("python") or sys.executable
    timeout = int(manifest.get("timeout") or 240)
    logdir = manifest["logdir"]
    jobs = manifest["jobs"]
    # PowerShell может сериализовать массив из одного элемента как строку — не ловим по буквам.
    if isinstance(jobs, dict):
        jobs = [jobs]
    for job in jobs:
        if isinstance(job["names"], str):
            job["names"] = [job["names"]]
    total = int(manifest.get("total") or sum(len(j["names"]) for j in jobs))
    index = {}
    for job in jobs:
        for name in job["names"]:
            index[name] = len(index) + 1

    os.makedirs(logdir, exist_ok=True)
    results = []

    def worker(job):
        for name in job["names"]:
            record = run_test(python, job["root"], name, timeout, logdir)
            results.append(record)
            if record["ok"]:
                line = (f"[{index[name]}/{total}] {name} — OK "
                        f"({record['pass_count']} проверок, {record['seconds']:.1f} c)")
            else:
                line = f"[{index[name]}/{total}] {name} — ПРОВАЛ"
            with PRINT_LOCK:
                print(line, flush=True)

    started = time.monotonic()
    if len(jobs) > 1:
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(jobs)) as pool:
            for future in [pool.submit(worker, job) for job in jobs]:
                future.result()
    else:
        worker(jobs[0])

    report = {"seconds": round(time.monotonic() - started, 2), "results": results}
    report_path = manifest.get("report")
    if report_path:
        os.makedirs(os.path.dirname(report_path) or ".", exist_ok=True)
        with open(report_path, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False)

    return 0 if all(r["ok"] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
