# Evaluation & Grounding

This file is an interview-facing explanation grounded in the actual code.
Facts are pulled from `daedalus/evaluator.py`, `daedalus/runnability_runner.py`,
`kimiflow/agents.py`, `daedalus/graph.py`, `daedalus/repair.py`, and `config.yaml`.

---

## 1) Tools we use to ground model-generated responses

**A. Structured output schema**
- `kimiflow/agents.py` `FILE_FORMAT_INSTRUCTION` forces coder output into exact file delimiters:
  `--- FILE: <path> ---` / `--- END FILE ---`
- `evaluator.py` requires exact JSON keys: `dimensions`, `breakdown`, `weakest_agents`
- Result: model output is parsed, not freeform prose

**B. Real execution harness**
- `daedalus/runnability_runner.py` run actual Python execution against assembled artifacts:
  - `py_compile` every `.py` file
  - import each module in a subprocess
  - optional `pytest` run on `test_*.py`
- This is tool-verified fact, not LLM opinion

**C. Model fallback waterfall**
- `kimiflow/agents.py` `_call_with_fallback` + `models.py` per-role model lists
- If one provider returns `None`, garbage, or 429, a configured fallback serves retry
- Reduces single-provider hallucination risk in generation and evaluation

**D. Circuit breaker + retry**
- `daedalus/circuit_breaker.py` disables persistently failing providers
- `evaluator.py` retries LLM evaluation up to `max_eval_retries=2` before emitting sentinel `-1.0`
- Format parsing failure (`_parse_json`) also triggers retry

**E. Repair loop**
- `daedalus/graph.py` / `daedalus/coordinator.py` / `daedalus/repair.py`
- If `system_score < threshold`, the LangGraph loop unfreezes agents and reruns
- Bad output is not accepted; it is reattempted until bounded exhaustion

**F. Checkpoints / state persistence**
- Mongo + Redis checkpoints preserve run state across agent transitions
- Reduces the chance that a single bad turn cascades through the graph

---

## 2) The 5-parameter quality check: what actually happens

The evaluator prompts the LLM for a `dimensions` dict, but one dimension
is replaced by measured evidence before the weighted sum.

Dimensions scored by the LLM:
- correctness
- completeness
- consistency
- format

Dimension overridden by tool execution:
- runnability → `runnability_runner.py` score replaces LLM opinion

So the pipeline is:
- 4 subjective dimensions from the LLM, grounded by prompt context from actual run state
- 1 verified dimension from tool execution

We do **not** just “give code to the model and let it decide.”
The model only sees the assembled output for subjective ranking; one axis
is hard-disconnected from LLM opinion and tied to interpreter behavior.

---

## 3) Can we be certain the response isn’t hallucinated?

Short answer: **not 100%**, but hallucination is made operationally expensive
through multiple layers:

**A. Execution is the strongest lie detector**
- A hallucinated artifact (stub implementation, fake imports, invented APIs)
- will fail `py_compile` or import check → `runnability <= 0.1`
- That usually collapses `system_score` below `config.yaml` threshold
- → repair loop retries

**B. Schema gating**
- The model must emit exact JSON or file-delimited blocks
- Drift into prose triggers parsing failure → retry / sentinel `-1.0`

**C. Multi-provider redundancy**
- Generation and evaluation happen on separate healthy providers when possible
- Single-provider hallucination must survive both stages

**D. Artifact reproducibility**
- Outputs are zipped to `outputs/builds/<run>.zip`
- Reviewers can inspect the actual files that were scored

**E. Bounded retry + sentinel**
- Persistent failure does not silently pass
- Exhausted repair prints explicit below-threshold result or `-1.0` not-scored sentinel

---

## 4) What is judged, what is measured

| Dimension       | Source                | Verifiable? | Notes                                 |
|-----------------|----------------------|-------------|---------------------------------------|
| correctness     | LLM eval             | No          | Subjective correctness grading        |
| completeness    | LLM eval             | No          | Requirements coverage check           |
| consistency     | LLM eval             | No          | Internal coherence / naming           |
| **runnability** | **tool execution**    | **Yes**     | py_compile + import + optional pytest |
| format          | LLM eval             | No          | Structure / readability               |

If asked which dimension is the most trustworthy in an interview,
the answer is `runnability`, because the score is derived from the Python
interpreter’s own errors, not natural-language judgment.

---

## 5) Interview phrasing

> “We don’t fully trust the LLM grader. Four of the five dimensions come from the model, but we ground the response in three ways: exact output schemas, real execution checks on the artifact itself, and a bounded repair loop. Runnability, the hardest dimension to fake, is computed by actually compiling and importing the generated code. If the output hallucinates a function or misses an import, `py_compile` or the import check fails, the score drops below threshold, and the graph repairs instead of passing garbage.”
