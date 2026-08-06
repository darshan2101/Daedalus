"""
daedalus/node_validator.py

Real Node.js/TypeScript validation for generated artifacts.
Uses npx tsc for type-checking and npx vitest for testing.
Same scoring rubric as Python/Go validators.
"""

import asyncio
import os
import tempfile
import json
import re
from typing import Dict, List, Optional


async def validate_node(impl_code: str, test_code: str = "", use_typescript: bool = True) -> Dict:
    """
    Validate Node.js/TypeScript implementation code against tests.
    
    Args:
        impl_code: Implementation code (with --- FILE: --- delimiters)
        test_code: Optional test code (with --- FILE: --- delimiters)
        use_typescript: Whether to use TypeScript (True) or plain JS (False)
    
    Returns:
        Same dict structure as validate_python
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
        
        # Auto-discover test files if none provided
        if not test_files:
            test_files = _discover_test_files(td)
        
        # Create minimal package.json for vitest
        _write_package_json(td)
        
        # Create tsconfig.json if TypeScript
        if use_typescript:
            _write_tsconfig(td)
        
        # Install dependencies (npm install)
        stdout, stderr, rc, err = await _run_subprocess(
            ["npm", "install"],
            td,
        )
        if rc != 0:
            return {
                "status": "error",
                "score": 0.0,
                "failures": [{"test": "npm install", "error": stderr.decode() if stderr else "npm install failed"}],
                "coverage": -1.0,
                "feedback": f"npm install failed: {stderr.decode() if stderr else 'unknown'}"
            }
        
        # 1. Type check / syntax check
        if use_typescript:
            stdout, stderr, rc, err = await _run_subprocess(
                ["npx", "tsc", "--noEmit", "--skipLibCheck"],
                td,
            )
            if rc != 0:
                return {
                    "status": "error",
                    "score": 0.0,
                    "failures": [{"test": "tsc", "error": stderr.decode() if stderr else "TypeScript compilation failed"}],
                    "coverage": -1.0,
                    "feedback": f"TypeScript type check failed: {stderr.decode() if stderr else 'unknown'}"
                }
        else:
            # For plain JS, do a syntax check with node --check
            for rel_path in impl_files:
                if rel_path.endswith((".js", ".mjs")):
                    stdout, stderr, rc, err = await _run_subprocess(
                        ["node", "--check", rel_path],
                        td,
                    )
                    if rc != 0:
                        return {
                            "status": "error",
                            "score": 0.0,
                            "failures": [{"test": "node --check", "error": stderr.decode() if stderr else "Syntax error"}],
                            "coverage": -1.0,
                            "feedback": f"Syntax error in {rel_path}: {stderr.decode() if stderr else 'unknown'}"
                        }
        
        # 2. Run tests if any
        if not test_files:
            return {
                "status": "passing",
                "score": 0.7,
                "failures": [],
                "coverage": -1.0,
                "feedback": "Type check passed, no tests found"
            }
        
        # Run vitest
        test_paths = [os.path.join(td, p) for p in test_files]
        stdout, stderr, rc, err = await _run_subprocess(
            [
                "npx",
                "vitest",
                "run",
                "--reporter=verbose",
                *test_paths,
            ],
            td,
        )
        
        output = stdout.decode("utf-8", errors="replace") if stdout else ""
        if stderr:
            output += "\n" + stderr.decode("utf-8", errors="replace")
        
        all_passed = rc == 0
        failures = []
        if not all_passed:
            failures = _parse_vitest_failures(output)
        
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
    
    pattern = r"--- FILE:\s*(.+?)\s*---\n(.*?)\n--- END FILE ---"
    matches = re.findall(pattern, content, re.DOTALL)
    
    for path, file_content in matches:
        files[path.strip()] = file_content.strip()
    
    return files


def _discover_test_files(base_dir: str) -> List[str]:
    """Find test files (test_*.ts, test_*.js, *.test.ts, *.test.js, *.spec.ts, *.spec.js)."""
    test_files = []
    patterns = [
        r"^test_.*\.(ts|js)$",
        r".*\.test\.(ts|js)$",
        r".*\.spec\.(ts|js)$",
    ]
    for root, _, files in os.walk(base_dir):
        for f in files:
            for pattern in patterns:
                if re.match(pattern, f):
                    rel_root = os.path.relpath(root, base_dir)
                    if rel_root == ".":
                        test_files.append(f)
                    else:
                        test_files.append(os.path.join(rel_root, f))
                    break
    return test_files


def _write_package_json(td: str) -> None:
    """Write minimal package.json for vitest."""
    pkg = {
        "name": "sandbox",
        "type": "module",
        "devDependencies": {
            "vitest": "^1.0.0",
            "typescript": "^5.0.0",
            "@types/node": "^20.0.0",
            "@types/express": "^4.17.21",
            "@types/supertest": "^2.0.16"
        },
        "dependencies": {
            "express": "^4.18.2",
            "supertest": "^6.3.0"
        }
    }
    with open(os.path.join(td, "package.json"), "w") as f:
        json.dump(pkg, f)


def _write_tsconfig(td: str) -> None:
    """Write minimal tsconfig.json."""
    tsconfig = {
        "compilerOptions": {
            "target": "ES2020",
            "module": "ESNext",
            "moduleResolution": "bundler",
            "strict": True,
            "esModuleInterop": True,
            "skipLibCheck": True,
            "forceConsistentCasingInFileNames": True,
            "resolveJsonModule": True,
            "isolatedModules": True,
            "noEmit": True,
            "lib": ["ES2020"]
        },
        "include": ["*.ts", "*.tsx"]
    }
    with open(os.path.join(td, "tsconfig.json"), "w") as f:
        json.dump(tsconfig, f)


def _parse_vitest_failures(output: str) -> List[Dict[str, str]]:
    """Parse vitest output to extract failed test names and errors."""
    failures = []
    
    # vitest verbose output format:
    #  × test_name (file.test.ts:10)
    #     Error message...
    lines = output.split("\n")
    current_test = None
    current_error = []
    
    for line in lines:
        # Match: × test_name (file:line)
        match = re.search(r"[×✕]\s+(.+?)\s+\(.+?:\d+\)", line)
        if match:
            if current_test and current_error:
                failures.append({"test": current_test, "error": " ".join(current_error).strip()})
            current_test = match.group(1).strip()
            current_error = []
            continue
        
        # Collect error lines
        if current_test and line.strip() and not line.startswith(("PASS", "FAIL", "Test Files", "Tests", "×", "✓")):
            current_error.append(line.strip())
    
    if current_test and current_error:
        failures.append({"test": current_test, "error": " ".join(current_error).strip()})
    
    return failures


def _parse_coverage(output: str) -> float:
    """Extract coverage percentage from vitest output."""
    # vitest coverage output: All Files  |  85.00 | ...
    match = re.search(r"All Files\s+\|\s+([0-9.]+)\s+\|", output)
    if match:
        return float(match.group(1))
    # Also check for: coverage: 85%
    match = re.search(r"coverage:\s*([0-9.]+)%", output)
    if match:
        return float(match.group(1))
    return -1.0


async def _run_subprocess(
    cmd: list[str],
    cwd: str,
    timeout: int = 120,
) -> tuple[Optional[bytes], Optional[bytes], int, Optional[str]]:
    # Use shell to find npm/node in PATH on Windows
    import platform
    if platform.system() == "Windows":
        shell_cmd = " ".join(cmd)
        proc = await asyncio.create_subprocess_shell(
            shell_cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=cwd,
        )
    else:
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


def validate_node_sync(impl_code: str, test_code: str = "", use_typescript: bool = True) -> Dict:
    """Sync wrapper for non-async callers."""
    try:
        loop = asyncio.get_event_loop()
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
    return loop.run_until_complete(validate_node(impl_code, test_code, use_typescript))