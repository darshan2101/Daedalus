import sys
sys.path.insert(0, '.')
from daedalus.runnability_runner import evaluate_runnability_sync
import os
import tempfile

# Create a temporary directory with a simple Flask app
with tempfile.TemporaryDirectory() as tmpdir:
    # Write app.py
    app_py = os.path.join(tmpdir, 'app.py')
    with open(app_py, 'w') as f:
        f.write('''from flask import Flask
app = Flask(__name__)

@app.route('/hello')
def hello():
    return 'Hello World'

if __name__ == '__main__':
    app.run()
''')
    # Write requirements.txt
    req_txt = os.path.join(tmpdir, 'requirements.txt')
    with open(req_txt, 'w') as f:
        f.write('flask\\n')
    # No test files
    score = evaluate_runnability_sync(tmpdir)
    print(f"Flask app with no tests: {score}")
    # Expect 0.7 (no tests found)
    
    # Now add a dummy test that passes
    test_dir = os.path.join(tmpdir, 'tests')
    os.makedirs(test_dir, exist_ok=True)
    test_file = os.path.join(test_dir, 'test_app.py')
    with open(test_file, 'w') as f:
        f.write('''def test_trivial():
    assert True
''')
    score2 = evaluate_runnability_sync(tmpdir)
    print(f"Flask app with a passing test: {score2}")
    # Expect 1.0
    
    # Now add a failing test
    with open(test_file, 'w') as f:
        f.write('''def test_fails():
    assert False
''')
    score3 = evaluate_runnability_sync(tmpdir)
    print(f"Flask app with a failing test: {score3}")
    # Expect 0.2