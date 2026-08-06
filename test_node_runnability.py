import os
import tempfile
import shutil
from daedalus.runnability_runner import evaluate_runnability_sync

def test_node_runnability():
    # Test 1: No package.json -> 0.0
    with tempfile.TemporaryDirectory() as tmpdir:
        score = evaluate_runnability_sync(tmpdir)
        assert score == 0.0, f"Expected 0.0, got {score}"
        print("Test 1 passed: no package.json -> 0.0")

    # Test 2: package.json but no JS/TS files -> 0.0
    with tempfile.TemporaryDirectory() as tmpdir:
        package_json = os.path.join(tmpdir, "package.json")
        with open(package_json, 'w') as f:
            f.write('{"name": "test", "version": "1.0.0"}')
        score = evaluate_runnability_sync(tmpdir)
        assert score == 0.0, f"Expected 0.0, got {score}"
        print("Test 2 passed: package.json but no JS/TS -> 0.0")

    # Test 3: package.json and a JS file with valid syntax, no test script -> 0.7
    with tempfile.TemporaryDirectory() as tmpdir:
        package_json = os.path.join(tmpdir, "package.json")
        with open(package_json, 'w') as f:
            f.write('{"name": "test", "version": "1.0.0"}')
        js_file = os.path.join(tmpdir, "index.js")
        with open(js_file, 'w') as f:
            f.write('console.log("hello");')
        score = evaluate_runnability_sync(tmpdir)
        assert score == 0.7, f"Expected 0.7, got {score}"
        print("Test 3 passed: JS file, no test script -> 0.7")

    # Test 4: package.json and a JS file with invalid syntax -> 0.0
    with tempfile.TemporaryDirectory() as tmpdir:
        package_json = os.path.join(tmpdir, "package.json")
        with open(package_json, 'w') as f:
            f.write('{"name": "test", "version": "1.0.0"}')
        js_file = os.path.join(tmpdir, "index.js")
        with open(js_file, 'w') as f:
            f.write('console.log("hello"')  # missing closing parenthesis
        score = evaluate_runnability_sync(tmpdir)
        assert score == 0.0, f"Expected 0.0, got {score}"
        print("Test 4 passed: JS file with syntax error -> 0.0")

    # Test 5: package.json, JS file, and a test script that passes (we'll simulate by making the test script exit 0)
    with tempfile.TemporaryDirectory() as tmpdir:
        package_json = os.path.join(tmpdir, "package.json")
        with open(package_json, 'w') as f:
            f.write('{"name": "test", "version": "1.0.0", "scripts": {"test": "exit 0"}}')
        js_file = os.path.join(tmpdir, "index.js")
        with open(js_file, 'w') as f:
            f.write('console.log("hello");')
        score = evaluate_runnability_sync(tmpdir)
        assert score == 1.0, f"Expected 1.0, got {score}"
        print("Test 5 passed: JS file with passing test script -> 1.0")

    # Test 6: package.json, JS file, and a test script that fails (exit 1)
    with tempfile.TemporaryDirectory() as tmpdir:
        package_json = os.path.join(tmpdir, "package.json")
        with open(package_json, 'w') as f:
            f.write('{"name": "test", "version": "1.0.0", "scripts": {"test": "exit 1"}}')
        js_file = os.path.join(tmpdir, "index.js")
        with open(js_file, 'w') as f:
            f.write('console.log("hello");')
        score = evaluate_runnability_sync(tmpdir)
        assert score == 0.2, f"Expected 0.2, got {score}"
        print("Test 6 passed: JS file with failing test script -> 0.2")

    print("All tests passed!")

if __name__ == "__main__":
    test_node_runnability()