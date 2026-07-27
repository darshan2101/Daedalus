"""
daedalus/python_validator.py

Real Python validation for generated Python artifacts.
Mirrors the async-subprocess pattern from test_validator.py / runnability_runner.py.

Scoring (same rubric):
  - Any .py file fails py_compile       -> 0.0 (hard block)
  - Any .py file fails import check     -> 0.1
  - All imports pass, no tests found    -> 0.7
  - Tests present and all pass          -> 1.0
  - Tests present and any fail          -> 0.2
"""

import asyncio
import os
import sys
import tempfile
import re
from typing import Dict, List, Optional


async def validate_python(impl_code: str, test_code: str = "") -> Dict:
    """
    Validate Python implementation code against tests in isolated temp directory.
    
    Args:
        impl_code: The implementation code (with --- FILE: --- delimiters)
        test_code: Optional test code (with --- FILE: --- delimiters)
    
    Returns:
        {
            "status": "passing" | "failing" | "error" | "timeout",
            "score": 0.0-1.0,
            "failures": [{"test": "...", "error": "..."}],
            "coverage": float,  # -1 if N/A
            "feedback": "human-readable summary"
        }
    """
    with tempfile.TemporaryDirectory() as td:
        # Parse and write implementation files
        impl_files = _parse_file_blocks(impl_code)
        for rel_path, content in impl_files.items():
            abs_path = os.path.join(td, rel_path)
            os.makedirs(os.path.dirname(abs_path), exist_ok=True)
            with open(abs_path, "w", encoding="utf-8") as f:
                f.write(content)
        
        # Parse and write test files
        test_files = _parse_file_blocks(test_code)
        for rel_path, content in test_files.items():
            abs_path = os.path.join(td, rel_path)
            os.makedirs(os.path.dirname(abs_path), exist_ok=True)
            with open(abs_path, "w", encoding="utf-8") as f:
                f.write(content)
        
        # If no explicit test files, look for test_*.py in the same dir
        if not test_files:
            test_files = _discover_test_files(td)
        
        # 1. Syntax check: py_compile on all .py files
        for root, _, files in os.walk(td):
            for f in files:
                if f.endswith(".py"):
                    py_path = os.path.join(root, f)
                    stdout, stderr, rc, err = await _run_subprocess(
                        [sys.executable, "-m", "py_compile", py_path],
                        td,
                    )
                    if rc != 0:
                        return {
                            "status": "error",
                            "score": 0.0,
                            "failures": [{"test": "py_compile", "error": stderr.decode() if stderr else "Syntax error"}],
                            "coverage": -1.0,
                            "feedback": f"Syntax error in {f}: {stderr.decode() if stderr else 'unknown'}"
                        }
        
        # 2. Import check: try to import each module
        for rel_path in impl_files:
            if not rel_path.endswith(".py"):
                continue
            module_name = rel_path[:-3].replace("/", ".")
            import_script = (
                "import importlib.util, sys\n"
                f"spec = importlib.util.spec_from_file_location('{module_name}', r'{os.path.join(td, rel_path)}')\n"
                "if spec is None or spec.loader is None:\n"
                "    sys.stderr.write('spec/loader is None')\n"
                "    raise SystemExit(1)\n"
                "mod = importlib.util.module_from_spec(spec)\n"
                "spec.loader.exec_module(mod)\n"
                "sys.stdout.write('OK')\n"
            )
            stdout, stderr, rc, err = await _run_subprocess(
                [sys.executable, "-c", import_script],
                td,
            )
            if rc != 0:
                return {
                    "status": "error",
                    "score": 0.1,
                    "failures": [{"test": "import", "error": stderr.decode() if stderr else "Import failed"}],
                    "coverage": -1.0,
                    "feedback": f"Import failed for {rel_path}: {stderr.decode() if stderr else 'unknown'}"
                }
        
        # 3. Run tests if any
        if not test_files:
            return {
                "status": "passing",
                "score": 0.7,
                "failures": [],
                "coverage": -1.0,
                "feedback": "All imports OK, no tests found"
            }
        
        # Run pytest on discovered test files
        all_passed = True
        failures = []
        
        # Build pytest command
        test_paths = [os.path.join(td, p) for p in test_files]
        if not test_paths:
            return {
                "status": "passing",
                "score": 0.7,
                "failures": [],
                "coverage": -1.0,
                "feedback": "All imports OK, no tests found"
            }
        
        # Run all tests at once for coverage
        stdout, stderr, rc, err = await _run_subprocess(
            [
                sys.executable,
                "-m",
                "pytest",
                "-q",
                "--disable-warnings",
                "--no-header",
                *test_paths,
            ],
            td,
        )
        
        output = stdout.decode("utf-8", errors="replace") if stdout else ""
        if stderr:
            output += "\n" + stderr.decode("utf-8", errors="replace")
        
        if rc != 0:
            all_passed = False
            failures = _parse_pytest_failures(output)
        
        # Try to extract coverage if available
        coverage = _parse_coverage(output)
        
        if all_passed:
            return {
                "status": "passing",
                "score": 1.0,
                "failures": [],
                "coverage": coverage,
                "feedback": "All tests passed"
            }
        else:
            return {
                "status": "failing",
                "score": 0.2,
                "failures": failures,
                "coverage": coverage,
                "feedback": "; ".join(f"{f['test']}: {f['error']}" for f in failures) if failures else "Tests failed"
            }


def _parse_file_blocks(content: str) -> Dict[str, str]:
    """Parse --- FILE: path --- ... --- END FILE --- blocks."""
    files = {}
    if not content:
        return files
    
    # Pattern: --- FILE: path ---\ncontent\n--- END FILE ---
    pattern = r"--- FILE:\s*(.+?)\s*---\n(.*?)\n--- END FILE ---"
    matches = re.findall(pattern, content, re.DOTALL)
    
    for path, file_content in matches:
        files[path.strip()] = file_content.strip()
    
    return files


def _discover_test_files(base_dir: str) -> List[str]:
    """Find test_*.py files in the temp directory."""
    test_files = []
    for root, _, files in os.walk(base_dir):
        for f in files:
            if f.startswith("test_") and f.endswith(".py"):
                rel_root = os.path.relpath(root, base_dir)
                if rel_root == ".":
                    test_files.append(f)
                else:
                    test_files.append(os.path.join(rel_root, f))
    return test_files


def _parse_pytest_failures(output: str) -> List[Dict[str, str]]:
    """Parse pytest output to extract failed test names and errors."""
    failures = []
    lines = output.split("\n")
    
    current_test = None
    current_error = []
    
    for line in lines:
        # Match: test_file.py::TestClass::test_name FAILED
        match = re.search(r"(\S+)::(test_\w+)\s+(FAILED|ERROR)", line)
        if match:
            if current_test and current_error:
                failures.append({"test": current_test, "error": " ".join(current_error).strip()})
            current_test = match.group(2)
            current_error = []
            continue
        
        # Collect error lines
        if current_test and line.strip() and not line.startswith(("=", "-", "passed", "failed", "error", "PASSED", "FAILED", "ERROR")):
            current_error.append(line.strip())
    
    if current_test and current_error:
        failures.append({"test": current_test, "error": " ".join(current_error).strip()})
    
    return failures


def _parse_coverage(output: str) -> float:
    """Extract coverage percentage from pytest output."""
    # Look for: coverage: 85%
    match = re.search(r"coverage:\s*([0-9.]+)%", output)
    if match:
        return float(match.group(1))
    # Also check for: TOTAL ... 85%
    match = re.search(r"TOTAL\s+\d+\s+\d+\s+([0-9.]+)%", output)
    if match:
        return float(match.group(1))
    return -1.0


async def _run_subprocess(
    cmd: list[str],
    cwd: str,
    timeout: int = 120,
) -> tuple[Optional[bytes], Optional[bytes], int, Optional[str]]:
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


def validate_python_sync(impl_code: str, test_code: str = "") -> Dict:
    """Sync wrapper for non-async callers."""
    try:
        loop = asyncio.get_event_loop()
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
    return loop.run_until_complete(validate_python(impl_code, test_code))