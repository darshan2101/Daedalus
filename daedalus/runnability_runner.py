"""
daedalus/runnability_runner.py

Real runnability checker for generated Python and Node.js artifacts.
Mirrors the async-subprocess pattern from daedalus/test_validator.py.

Scoring for Python:
  - Any .py file fails py_compile       -> 0.0 (hard block)
  - Any .py file fails import check     -> 0.1
  - All imports pass, no tests found    -> 0.7
  - Tests present and all pass          -> 1.0
  - Tests present and any fail          -> 0.2

Scoring for Node.js:
  - package.json missing or invalid JSON -> 0.0
  - No JS/TS files found                  -> 0.0
  - Syntax check (node -c) fails on any JS/TS file -> 0.0
  - No test script defined in package.json -> 0.7
  - Test script defined but npm test fails -> 0.2
  - Test script defined and npm test passes -> 1.0
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from typing import Optional, Tuple


async def evaluate_runnability(code_dir: str) -> float:
    if not code_dir or not os.path.isdir(code_dir):
        return 0.0

    code_dir = os.path.abspath(code_dir)

    # Check for Python files
    py_files = []
    for root, _, files in os.walk(code_dir):
        for f in files:
            if f.endswith(".py"):
                py_files.append(os.path.join(root, f))

    if py_files:
        # Evaluate Python runnability
        # Step 1: py_compile each file
        for py_file in py_files:
            try:
                proc = await asyncio.create_subprocess_exec(
                    sys.executable,
                    "-m",
                    "py_compile",
                    py_file,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                )
                stdout, stderr = await proc.communicate()
                if proc.returncode != 0:
                    return 0.0
            except Exception:
                return 0.0

        # Step 2: try to import each module (add the directory to sys.path)
        # We'll try to import each file as a module (stripping .py and using relative path)
        # For simplicity, we just check that there are no syntax errors in import by
        # attempting to exec the file in a temporary module.
        # Note: This is a basic check and may not catch all import errors, but it's a start.
        for py_file in py_files:
            try:
                with open(py_file, "r", encoding="utf-8") as f:
                    content = f.read()
                # Execute in a new module namespace
                mod = type(sys)("temp_module")
                exec(content, mod.__dict__)
            except SyntaxError:
                return 0.1  # Import check failed (syntax error during import simulation)
            except Exception:
                # Other errors during execution (like missing imports) we treat as import check fail
                return 0.1

        # Step 3: check for tests (using pytest discovery)
        # We'll run pytest in quiet mode and see if any tests are collected.
        try:
            proc = await asyncio.create_subprocess_exec(
                sys.executable,
                "-m",
                "pytest",
                "--co",
                "-q",
                cwd=code_dir,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await proc.communicate()
            # If pytest returns non-zero due to no tests found, that's okay (we treat as no tests)
            # If there are test collection errors, we might still treat as no tests?
            # For simplicity, if we see "collected 0 items" or similar, we treat as no tests.
            stdout_text = stdout.decode("utf-8", errors="ignore").lower()
            if "collected" in stdout_text and "0 items" in stdout_text:
                # No tests found
                return 0.7
            # If there are any collected items, we try to run the tests
            # Run pytest again to see if they pass
            proc2 = await asyncio.create_subprocess_exec(
                sys.executable,
                "-m",
                "pytest",
                "-q",
                cwd=code_dir,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout2, stderr2 = await proc2.communicate()
            if proc2.returncode == 0:
                return 1.0
            else:
                return 0.2
        except Exception:
            # If pytest fails to run, assume no tests
            return 0.7

    # Check for Node.js project (package.json)
    package_json_path = os.path.join(code_dir, "package.json")
    if os.path.isfile(package_json_path):
        try:
            with open(package_json_path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except json.JSONDecodeError:
            return 0.0

        # Find JS/TS files (excluding node_modules)
        js_ts_files = []
        for root, _, files in os.walk(code_dir):
            # Skip node_modules directory
            if "node_modules" in root.split(os.sep):
                continue
            for f in files:
                if f.endswith((".js", ".ts", ".jsx", ".tsx")):
                    js_ts_files.append(os.path.join(root, f))
        if not js_ts_files:
            return 0.0

        # Syntax check for each JS/TS file using node -c
        node_cmd = "node"  # assume node is in PATH
        for file_path in js_ts_files:
            try:
                import platform
                if platform.system() == "Windows":
                    proc = await asyncio.create_subprocess_shell(
                        f"{node_cmd} -c {file_path}",
                        stdout=asyncio.subprocess.PIPE,
                        stderr=asyncio.subprocess.PIPE,
                    )
                else:
                    proc = await asyncio.create_subprocess_exec(
                        node_cmd,
                        "-c",
                        file_path,
                        stdout=asyncio.subprocess.PIPE,
                        stderr=asyncio.subprocess.PIPE,
                    )
                stdout, stderr = await proc.communicate()
                if proc.returncode != 0:
                    return 0.0
            except Exception:
                return 0.0

        # Check for test script
        scripts = data.get("scripts", {})
        test_script = scripts.get("test")
        if not test_script:
            return 0.7  # No test defined, assume syntax OK

        # Run npm test (or the test script)
        try:
            # Use shell to find npm/npx in PATH on Windows
            import platform
            # For npm scripts, we need to run them through npm/npx to pick up local binaries
            # Prepend 'npx' if it's a known command like vitest, jest, etc.
            test_commands_that_need_npx = ['vitest', 'jest', 'mocha', 'jasmine']
            needs_npx = any(test_script.startswith(cmd) for cmd in test_commands_that_need_npx)

            if needs_npx:
                test_script = f"npx {test_script}"

            if platform.system() == "Windows":
                proc = await asyncio.create_subprocess_shell(
                    test_script,
                    cwd=os.path.dirname(package_json_path),
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                )
            else:
                proc = await asyncio.create_subprocess_exec(
                    *test_script.split(),
                    cwd=os.path.dirname(package_json_path),
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                )
            stdout, stderr = await proc.communicate()
            if proc.returncode == 0:
                return 1.0
            else:
                return 0.2
        except Exception:
            return 0.2

    # No Python or Node.js project found
    return 0.0


def evaluate_runnability_sync(code_dir: str) -> float:
    try:
        loop = asyncio.get_event_loop()
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
    return loop.run_until_complete(evaluate_runnability(code_dir))