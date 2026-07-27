# Assignment — GEMINI-01 (from Coordinator/Director)

**To:** Gemini (Test + Researcher)
**Repo:** F:\Darshan-New\Daedalus  **Branch:** session/01-first-run
**Read first:** GEMINI.md → AGENTS.md → PROGRESS.md (top). Evidence-first; never touch `.env`.

---

## Two tasks — run them in order.

### TASK A — Research (do this BEFORE Hermes finishes HERMES-01)
Question: does Daedalus **already** have any code-execution / sandbox / import-check harness that the
Runnability gate could reuse, so Hermes doesn't reinvent one?
- Search the repo (`daedalus/`, `kimiflow/`, `scripts/`, tests) for existing use of `subprocess`,
  `py_compile`, `ast`, `importlib`, `exec(`, `pytest` invocation, or any "sandbox"/"runner" module.
- Deliver: a short findings note — file:line of anything reusable, or an explicit "nothing exists,
  Hermes must add it fresh." This directly informs HERMES-01's scope. Post it in PROGRESS.md and ping
  Coordinator.

### TASK B — Verify HERMES-01 (AFTER Hermes reports it done)
Independently confirm Hermes' runnability gate actually works:
1. `./.venv/Scripts/python.exe -m pytest -q` → confirm 128 passed / 11 skipped (+ Hermes' new test).
2. Re-run the auth demo goal:
   `./.venv/Scripts/python.exe main.py "Write a Python function that hashes and verifies a password using the stdlib hashlib.scrypt, with a test" --max-depth 1 --preset default`
   Report the **Runnability sub-score** and whether it now reflects real execution (vs. the old ~0.95
   opinion). Provider waterfall: note any 404/410/403/429.
3. Adversarial check: feed one goal whose obvious solution imports a **missing** dependency; confirm
   Runnability scores it LOW. If it still scores high, the gate is cosmetic — flag it.

## Constraints
- Do NOT edit production code (that's Hermes' lane). You may add/run tests and write findings.
- Raw logs, not summaries. Leave changes unstaged for Coordinator review.
- Deliverable: findings note (Task A) + verification report with real command output (Task B) in PROGRESS.md.
