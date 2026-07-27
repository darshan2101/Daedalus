"""
daedalus/runnability_runner.py

Real runnability checker for generated Python artifacts.
Mirrors the async-subprocess pattern from daedalus/test_validator.py.

Scoring:
  - Any .py file fails py_compile       -> 0.0 (hard block)
  - Any .py file fails import check     -> 0.1
  - All imports pass, no tests found    -> 0.7
  - Tests present and all pass          -> 1.0
  - Tests present and any fail          -> 0.2
"""
from __future__ import annotations

import asyncio
import os
import sys
from typing import Optional


async def evaluate_runnability(code_dir: str) -> float:
    if not code_dir or not os.path.isdir(code_dir):
        return 0.0

    py_files: list[str] = []
    for root, _, files in os.walk(code_dir):
        for f in files:
            if f.endswith(".py"):
                py_files.append(os.path.join(root, f))
    if not py_files:
        return 0.0

    for py_file in py_files:
        stdout, stderr, rc, err = await _run_subprocess(
            [sys.executable, "-m", "py_compile", py_file],
            code_dir,
        )
        if rc != 0:
            return 0.0

    for py_file in py_files:
        import_script = (
            "import importlib.util, sys\n"
            "try:\n"
            f"    spec = importlib.util.spec_from_file_location('_runnability_module', r'{py_file}')\n"
            "    mod = importlib.util.module_from_spec(spec)\n"
            "    spec.loader.exec_module(mod)\n"
            "    sys.stdout.write('OK')\n"
            "except Exception as e:\n"
            "    sys.stderr.write(str(e))\n"
            "    raise SystemExit(1)\n"
        )
        stdout, stderr, rc, err = await _run_subprocess(
            [sys.executable, "-c", import_script],
            code_dir,
        )
        if rc != 0:
            return 0.1

    test_files = [
        f for f in os.listdir(code_dir)
        if f.startswith("test_") and f.endswith(".py")
    ]

    if not test_files:
        return 0.7

    all_tests_passed = True
    for test_file in test_files:
        stdout, stderr, rc, err = await _run_subprocess(
            [
                sys.executable,
                "-m",
                "pytest",
                "-q",
                "--disable-warnings",
                test_file,
            ],
            code_dir,
        )
        if rc != 0:
            all_tests_passed = False

    return 1.0 if all_tests_passed else 0.2


async def _run_subprocess(
    cmd: list[str],
    cwd: str,
    timeout: int = 120,
) -> Tuple[Optional[bytes], Optional[bytes], int, Optional[str]]:
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        cwd=cwd,
    )
    try:
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except asyncio.TimeoutError:
        try:
            proc.kill()
            await proc.wait()
        except ProcessLookupError:
            pass
        return None, None, -1, "timeout"
    return stdout, stderr, proc.returncode, None


def evaluate_runnability_sync(code_dir: str) -> float:
    try:
        loop = asyncio.get_event_loop()
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
    return loop.run_until_complete(evaluate_runnability(code_dir))
