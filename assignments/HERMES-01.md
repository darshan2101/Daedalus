# Assignment — HERMES-01 (from Coordinator/Director)

**To:** Hermes (Senior Staff AI Engineer)
**Repo:** F:\Darshan-New\Daedalus  **Branch:** session/01-first-run
**Read first:** AGENTS.md, then DAEDALUS_COORDINATION_CHARTER.md (§3 TDD flow, §5 bite sizing, §6 verification). Follow both.

---

## Bite ID
HERMES-01

## Goal (one sentence)
Make the evaluator's **Runnability** dimension reflect a *real* execution check of the generated
artifact (does it import / does its own test suite run), not just an LLM judgment — so broken code
can no longer score high on runnability.

## Why (context — do not skip)
On the CV/auth demo runs the LLM evaluator gave Runnability ~0.95 to a generated FastAPI artifact
that was **missing a `get_password_hash` import** and had a tokenUrl mismatch (see charter §7). The
score is currently an opinion, not a fact. This bite closes that gap. This is the root cause behind
inflated scores; everything downstream trusts this number.

## Research result — Gemini Task A (scopes this bite)
Confirmed: **no reusable Python execution harness exists.** Build fresh. The *only* precedent is
`daedalus/test_validator.py`, which runs **Go** via `asyncio.subprocess` (`go mod init` / `go test`).
Mirror that async-subprocess pattern for consistency; do not invent a different execution style.

## Integration point (pinned — don't hunt)
`daedalus/evaluator.py`: `runnability` is currently self-reported by the LLM inside `dimensions`
(prompt line ~29; parsed at `parsed.get("dimensions")` ~line 77) and folded into the weighted score
at lines ~90–93. **Override `dimensions["runnability"]` with your real runner's 0..1 result before the
weighted sum** — leave the other four dimensions as the LLM's. The artifact to check is the assembled
build (the same files that get zipped to `outputs/builds/<run>.zip`).

## Scope / constraints (Rule of One)
- Touch the evaluation path only. Expected files: `daedalus/evaluator.py` (+ at most one small helper
  module if you must). **Upper bound 5 file-touches.**
- **First increment only** (keep it bite-sized): a *static+import* execution check is enough for this
  bite — compile the generated Python (`py_compile` / `ast.parse`) and attempt to import its modules in
  a subprocess; if it has a test file, run it. Full sandboxed runtime execution of web servers is OUT
  of scope for HERMES-01 — do not build a container/sandbox here.
- Do NOT change thresholds, provider waterfalls (`models.py`), or the LangGraph topology.
- Do NOT commit. Leave changes unstaged for Coordinator review. Never touch `.env`.

## Acceptance criteria (evidence required, same turn)
1. `./.venv/Scripts/python.exe -m pytest -q` → **128 passed / 11 skipped** (or higher; no regressions).
   Add at least one new test proving the runnability check scores broken code LOW and good code HIGH.
2. A demonstration run on a deliberately-broken snippet (e.g. a file with a missing import) shows the
   **Runnability dimension drop** vs. a clean snippet — paste both score breakdowns.
3. Evidence package: exact paths changed, unified `git diff`, full pytest summary line, and the two
   run outputs. Raw logs, not summaries (dev-ops playbook §"Collaborator handoff").

## If blocked
If a real execution check can't be wired without touching >5 files or changing topology, **ESCALATE**
to Coordinator with the specific obstacle — do not widen scope unilaterally (charter §9).

## Queued next (do NOT start yet — for context)
- HERMES-02: repackage run_19311901 auth zip with the `get_password_hash` fix; prove `auth_smoke.py` green.
- HERMES-03: depth-aware repair-loop cap for `--max-depth 1` goals (charter §7 overrun).
