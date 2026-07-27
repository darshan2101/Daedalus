# Daedalus Pipeline — Confidence Scoring & Threshold Mechanics

This file is an interview-facing explanation grounded in the actual code.
Facts are pulled from `daedalus/graph.py`, `daedalus/coordinator.py`,
`daedalus/evaluator.py`, `config.yaml`, and `PROGRESS.md`.

---

## 1) What we mean by “confidence” in Daedalus

In an LLM orchestration pipeline, “confidence” is not a model probability.
It is a **derived quality score** for the final assembled artifact.

Daedalus computes it as one scalar in `[−1.0, 1.0]`:

- `1.0` = perfect score
- `0.0` = valid score, but didn’t pass threshold
- `−1.0` = **not scored** sentinel; evaluator failed permanently

Why the sentinel matters: downstream repair loops need to
distinguish “this run was never evaluated” from “this run scored zero.”

Implementation:
- computed in `daedalus/evaluator.py`
- persisted in `RunState["system_score"]`
- consumed in `daedalus/graph.py` (`build_resume_graph`) and
  the inline fallback path in `daedalus/coordinator.py`

---

## 2) How the score is calculated

### 2.1 Dimensions
The evaluator asks the LLM to score the assembled output on 5 dimensions,
each `[0.0, 1.0]`:

- correctness
- completeness
- consistency
- runnability
- format

Note: `runnability` is special. Before the weighted sum, Daedalus
overrides it with a real execution check:

- `py_compile` every `.py` file
- import each module in a subprocess
- optional `pytest` on `test_*.py`

This removes LLM self-report inflation from one axis.

### 2.2 Weights
Dimension scores are combined with weights from `config["evaluation_weights"]`,
keyed first by preset, then falling back to `default`. A representative
default distribution is:

- correctness: `0.30`
- completeness: `0.20`
- consistency: `0.20`
- runnability: `0.20`
- format: `0.10`

Formula in `evaluator.py`:

```python
score = sum(
    float(dimensions.get(dim, 0.0)) * float(weight)
    for dim, weight in weights.items()
)
```

So the score is a **weighted average**, bounded to `[0, 1]`.

---

## 3) The threshold: hard cut between PASS and REPAIR

`config["thresholds"]["default"]` defines the bar (e.g. `0.82`).

After computing `score`:

- `score >= threshold` → accept output, zip build, finish
- `score < threshold` → enter repair loop

The threshold is configurable per output type; evaluator uses:

```python
threshold = thresholds.get(output_type, thresholds.get("default", 0.82))
```

It is a **deterministic scalar gate**, not a probabilistic confidence band.

---

## 4) How LangGraph uses the threshold

Daedalus’s LangGraph loop is:

```
execute -> merge -> aggregate -> evaluate ->
  (repair -> execute)*  [bounded retry]
```

1. First pass runs the DAG.
2. Evaluation writes `state["system_score"]`.
3. Graph checks `score` against threshold.
4. If below threshold and repair attempts remain:
   - unfreeze affected agents
   - rerun execution waves
   - re-evaluate
5. If repair attempts are exhausted:
   - finish with the best score found
   - do not silently pass below-threshold output

The cap exists because `--max-depth 1` goals are intentionally small;
without it, a small goal could spawn unbounded repair iterations.

### Sentinel handling in graph/coordinator
When `system_score == -1.0`:
- evaluator did not produce a valid score
- repair can still re-attempt
- final run is marked explicitly, not falsely accepted

---

## 5) Current evidence

From the validated run on `session/01-first-run`:

- `evaluator.py` real-runnability override active
- `pytest`: **131 passed, 11 skipped**
- Demo split:
  - clean artifact: runnability `0.70`
  - broken artifact: runnability `0.10`

That low/high split is the proof that one dimension now gates broken output
instead of trusting LLM opinion.

---

## 6) Interview phrasing you can use

> “We don’t use LangGraph’s confidence as a built-in signal. We compute our own
> `system_score` after every end-to-end run: five LLM-rated dimensions, weighted
> by config, with `runnability` overridden by a real compile/import/test check.
> `system_score >= threshold` means PASS; otherwise we do bounded repair passes
> in the LangGraph loop. If evaluator fails entirely we emit `-1.0` so
> orchestration knows the artifact was never scored, not that it scored zero.”

If asked for a code pointer, refer to:
- `daedalus/evaluator.py`
- `daedalus/runnability_runner.py`
- `daedalus/graph.py`
- `daedalus/coordinator.py`
