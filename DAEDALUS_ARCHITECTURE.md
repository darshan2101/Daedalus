# Daedalus Architecture — Complete Reference

## Core Concept
Multi-agent LLM orchestration engine (Python + LangGraph):
1. **Goal** → Planner decomposes into **dependency DAG** of specialist agents
2. **Topological waves**: execute → merge → aggregate → evaluate → repair loop
3. **Multi-provider waterfall** + **Redis circuit breaker** + **Mongo checkpoints**
4. Output: runnable zip at `outputs/builds/<run>.zip`

---

## Project Structure

```
Daedalus/
├── main.py                    # CLI entry, orchestration
├── config.yaml                # Thresholds, concurrency, infra
├── models.py                  # 26-model waterfall across 6 roles
├── requirements.txt
├── daedalus/
│   ├── state.py               # TypedDicts: AgentSpec, StepResult, RunState, BrokenInterface
│   ├── graph.py               # LangGraph state machine
│   ├── planner.py             # Goal → agent DAG (JSON)
│   ├── major_agent.py         # Complexity assessor (fragment vs direct)
│   ├── sub_agent.py           # Bridge: AgentSpec → KimiFlow pipeline
│   ├── coordinator.py         # Inline fallback (tech debt: duplicates graph)
│   ├── local_coordinator.py   # Sub-agent coordination per major
│   ├── merger.py              # Cross-agent conflict detection/resolution
│   ├── aggregator.py          # Combine outputs (code: FILE blocks; docs: concat)
│   ├── evaluator.py           # System evaluation (5 dims, weighted)
│   ├── repair.py              # Unfreeze weakest agents for re-run
│   ├── component_generator.py # Modular gen: test→impl→validate loop
│   ├── test_validator.py      # Go test runner
│   ├── python_validator.py    # Python: py_compile → import → pytest
│   ├── node_validator.py      # TS/JS: tsc → vitest
│   ├── runnability_runner.py  # Real runnability for evaluator
│   ├── circuit_breaker.py     # Redis-backed model health
│   └── assembler.py           # Parse markdown → files → ZIP
├── kimiflow/
│   ├── agents.py              # 6 roles + provider registry + fallbacks
│   └── pipeline.py            # LangGraph self-correcting pipeline
├── infra/
│   ├── redis_client.py        # Upstash: freeze, semaphores, TTL
│   ├── mongo_client.py        # Motor: checkpoints, runs, decisions
│   └── workspace.py           # Local file I/O
└── tests/                     # Unit + integration (11 skipped = intentional)
```

---

## Execution Flow

```
MAIN.PY
  ├─ Parse CLI (--preset, --resume, --threshold, --max-depth)
  ├─ Load config.yaml
  ├─ RESUME: load run_state from Mongo + restore checkpoints
  └─ NEW: plan_goal() → create run_state with DAG
       │
       ▼
LANGGRAPH (graph.py)
  plan_node       → planner decomposes goal
  execute_node    → run agents in topological waves (parallel)
  merge_node      → detect/resolve interface conflicts
  aggregate_node  → combine outputs
  evaluate_node   → score system (5 dims, weighted)
  repair_node     → if score < threshold: unfreeze weakest
  ROUTING: evaluate → (pass? END : repair) → execute (loop)
```

---

## 6 Agent Roles & Model Waterfalls (models.py)

| Role | Purpose | Primary | Fallback Chain |
|------|---------|---------|----------------|
| **Orchestrator** | Planning, JSON, decomposition | `__groq__` (llama-3.3-70b) | NVIDIA → Scaleway → OpenRouter free |
| **Coder** | Code gen, tool calling | `__cerebras__:gpt-oss-120b` | NVIDIA qwen3 → Scaleway qwen3 → Groq 8B → OpenRouter free |
| **Reasoner** | Multi-step analysis | `__groq__:llama-3.1-8b-instant` | Cerebras → NVIDIA Maverick → Scaleway → OpenRouter free |
| **Drafter** | Writing, summaries, tests | `__scaleway__:mistral-small-3.2` | Scaleway Llama → Groq 8B → OpenRouter free |
| **Creative** | Imaginative, brainstorming | `__groq__` (direct) | Dolphin Mistral → Trinity → OpenRouter free |
| **Fast** | Triage, simple lookups | `nvidia/nemotron-3-nano-30b:free` | Cerebras → Scaleway → Groq → OpenRouter free |
| **Evaluator** | Judgment, scoring | `nvidia/nemotron-3-super-120b:free` | Scaleway GPT-OSS → Cerebras GPT-OSS → Groq → OpenRouter free |

**Pattern**: Direct provider sentinels (`__cerebras__`, `__groq__`, `__nvidia__`, `__scaleway__`) lead; OpenRouter free = last resort.

---

## Provider Registry & Circuit Breaker

```python
_PROVIDER_REGISTRY = {
    "__groq__":     (GROQ_BASE,     GROQ_KEY,     GROQ_MODEL),
    "__cerebras__": (CEREBRAS_BASE, CEREBRAS_KEY, CEREBRAS_MODEL),
    "__scaleway__": (SCALEWAY_BASE, SCALEWAY_KEY, None),   # model required in sentinel
    "__nvidia__":   (NVIDIA_BASE,   NVIDIA_KEY,   None),
}
```

**Circuit Breaker** (Redis, per-model):
- 3 consecutive errors → `circuit_open` for 180s × 2^backoff
- Daily limit (TPD) → disable provider for session
- 429 on first attempt → skip model immediately

---

## Planner Output Format (planner.py)

```json
{
  "plan": "One paragraph strategy",
  "output_type": "code|docs|design|research|modular",
  "agent_specs": [{
    "agent_id": "ag_a1b2",
    "task": "Specific task description",
    "output_type": "code",
    "threshold": 0.88,
    "dependencies": ["ag_xxxx"],
    "specialist": "coder|reasoner|drafter|creative|fast|researcher",
    "language": "go|python|typescript|javascript"
  }],
  "dep_graph": { "ag_a1b2": ["ag_xxxx"] }
}
```

---

## Execution Waves (Kahn's Algorithm)

```
Agent Specs + dep_graph → topological sort → Waves
Wave 0: [ag_a1b2, ag_c3d4]      # No deps
Wave 1: [ag_e5f6]               # Depends on Wave 0
Wave 2: [ag_g7h8, ag_i9j0]      # Depends on Wave 1
```
Semaphore: `max_parallel_major=3`, optional `wave_delay_seconds=5`.

---

## MajorAgent: Direct vs Fragment

```python
# Quick heuristic: task < 800 chars → NEVER fragment
# LLM complexity assessment → should_fragment + sub_tasks
# Fragment: LocalCoordinator runs sub-agents (max_parallel_sub=3)
# Direct: run_agent_task() → KimiFlow pipeline
```

---

## KimiFlow Pipeline (kimiflow/pipeline.py)

```
PlanNode → ExecuteNode(specialist) → EvaluateNode → Router
                                              ↓
                                    score≥threshold ? DONE : RETRY
                                              ↓
                                    (max 15 iterations hard cap)
```

Specialist Map: coder/reasoner/drafter/creative/fast → agents.py functions.

---

## Merger: Conflict Detection & Resolution (merger.py)

1. **Detect**: LLM reviews all outputs + dep_graph → conflict list
2. **Resolve**: Per conflict, LLM picks canonical agent + patched output
3. **Patch** loser if:
   - Patch ≥ 200 chars
   - Patch ≥ 20% of original length
   - Canonical not previously overridden

---

## Aggregator (aggregator.py)

| Output Type | Method |
|-------------|--------|
| `code` / `modular` | Parse `--- FILE: path ---` blocks → `final_code/` + README |
| `docs` / `design` / `research` | Concat markdown with headers → `FINAL.md` |

---

## Evaluator (evaluator.py)

5 Dimensions + Weights (config.yaml per preset):
```python
weights = {
    "correctness":   0.30,
    "completeness":  0.20,
    "consistency":   0.20,
    "runnability":   0.20,  # OVERRIDDEN by real check
    "format":        0.10,
}
```

**Real Runnability** (before LLM scoring):
- py_compile fail → 0.0
- Import fail → 0.1
- No tests → 0.7
- Tests pass → 1.0
- Tests fail → 0.2

---

## Repair Engine (repair.py)

```python
if system_score < threshold_for_output_type:
    if repair_attempts < max_repair_attempts (3):
        unfreeze(weakest_agents)  # from evaluator or lowest scored
        inject repair_context: conflicts + evaluator feedback + goal constraint
        return True  # loop back to execute
```

---

## State Persistence

| Layer | Purpose | Key Operations |
|-------|---------|----------------|
| **MongoDB** | Durable run state, checkpoints, decisions | `update_run_status`, `insert_checkpoint`, `get_checkpoints` |
| **Redis** | Fast coordination: frozen, semaphores, circuit breaker | `freeze_agent`, `is_frozen`, `sem_incr`, model health |
| **Local FS** | Agent outputs, final builds | `write_agent_output`, `parse_and_zip` |

---

## Config Highlights (config.yaml)

```yaml
runtime:
  max_recursion_depth: 5
  max_parallel_major: 3
  max_parallel_sub: 3
  max_system_iterations: 3
  max_repair_attempts: 3
  max_module_iterations: 5
  wave_delay_seconds: 5
  use_langgraph: true

thresholds:
  system: 0.85
  code: 0.88
  docs: 0.80
  default: 0.82
```

---

## Running a Test

```bash
# Activate venv
./.venv/Scripts/python.exe -m pip install -r requirements.txt

# Tiny goal, depth=1 (no sub-agents, single wave)
./.venv/Scripts/python.exe main.py "Create a hello world FastAPI app" --max-depth 1
# Expected: prints real system score (not -1.0), writes outputs/builds/run_XXXX.zip
```

---

## Known Gaps (Reality Audit)

- ❌ No verified full end-to-end run yet
- ❌ Integration tests are skipped stubs (`test_week3/5/7`)
- ❌ Modular generation is Go-only (needs Python/TS validators hooked up)
- ✅ Circuit breaker coverage for all agents + runnability runner added recently

---

## Extension Points

1. **New Specialist** → `models.py` + `SPECIALIST_MAP` in `pipeline.py` + `AgentSpec.specialist`
2. **New Language Validator** → Follow `python_validator.py` / `node_validator.py`
3. **Custom Preset** → `config.yaml` presets + `evaluation_weights`
4. **New Conflict Type** → Extend merger prompts
5. **Different Aggregation** → Modify `aggregator.py` `_aggregate_code`/`_aggregate_docs`