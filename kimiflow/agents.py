# agents.py — 6-role agent system using all 26 free models
# Fix: _call now guards against None content from openrouter/free
# Fix: _parse_json ensures we return a dict for evaluator/orchestrator
# Fix: added timeout to OpenAI client to prevent hanging
# Fix: _parse_json now handles literal newlines and tabs in strings by replacing them with spaces
# Fix: non-sentinel models are treated as OpenRouter models (use OPENROUTER_BASE/KEY)
import json
import time
import openai
import re
from models import (
    OPENROUTER_BASE, OPENROUTER_KEY,
    GROQ_BASE, GROQ_KEY, GROQ_MODEL,
    CEREBRAS_BASE, CEREBRAS_KEY, CEREBRAS_MODEL,
    SCALEWAY_BASE, SCALEWAY_KEY,
    NVIDIA_BASE, NVIDIA_KEY,
    ORCHESTRATOR_MODELS, CODER_MODELS, REASONER_MODELS,
    DRAFTER_MODELS, CREATIVE_MODELS, FAST_MODELS, EVALUATOR_MODELS,
)
from daedalus.circuit_breaker import get_health_tracker

# ── File format instruction injected into every coder prompt ─────────────────
FILE_FORMAT_INSTRUCTION = """CRITICAL OUTPUT FORMAT — you MUST follow this exactly:

For every file in the project, output it using this exact delimiter format:

--- FILE: relative/path/to/file.py ---
<file contents here>
--- END FILE ---

Rules:
- Use forward slashes in paths (e.g. app/main.py, app/auth/router.py)
- Output ALL files needed to run the project
- Do NOT use markdown code fences (no triple backticks)
- Do NOT add any explanation text between files — only the delimiters and content
- After ALL files, you may add a short "## Usage" section in plain text

Example:
--- FILE: app/main.py ---
from fastapi import FastAPI
app = FastAPI()
--- END FILE ---

--- FILE: requirements.txt ---
fastapi>=0.95.0
--- END FILE ---"""

def _strip_fences(content: str) -> str:
    return re.sub(r'^```[a-z]*\\n?', '', content, flags=re.MULTILINE).replace('```', '').strip()

def _call(base_url, api_key, model, system, user, temperature=0.7):
    """Single model call with None-content guard and timeout."""
    client = openai.OpenAI(base_url=base_url, api_key=api_key, timeout=10.0)
    resp = client.chat.completions.create(
        model=model,
        temperature=temperature,
        messages=[
            {"role": "system", "content": system},
            {"role": "user",   "content": user},
        ],
    )
    content = resp.choices[0].message.content
    if content is None:
        raise ValueError(f"Model {model} returned None content")
    return _strip_fences(content.strip())

def _parse_json(raw):
    """Extract and parse JSON from a response that may contain markdown.
    Returns a safe default dict if the LLM returns malformed JSON or a non-dict JSON value
    so the pipeline retries gracefully instead of crashing.
    """
    try:
        cleaned = raw.replace("```json", "").replace("```", "").strip()
        s = cleaned.find("{")
        e = cleaned.rfind("}") + 1
        if s != -1 and e > 0:
            cleaned = cleaned[s:e]
        # Replace literal carriage return, newline, and tab characters with space.
        # JSON does not allow unescaped control characters in strings.
        # Whitespace between tokens is fine, so replacing everywhere is safe.
        cleaned = cleaned.replace('\r', ' ').replace('\n', ' ').replace('\t', ' ')
        parsed = json.loads(cleaned)
        # Ensure we have a dict; we treat as? We want a dict; if we got something else (like a string, number, list) we treat as invalid.
        if not isinstance(parsed, dict):
            raise ValueError(f"Parsed JSON is not a dict (got {type(parsed).__name__})")
        return parsed
    except (json.JSONDecodeError, ValueError) as exc:
        print(f"  [_parse_json] WARNING: malformed JSON from model — {exc}")
        print(f"  [_parse_json] Raw snippet: {raw[:200]}")
        # Graceful degradation: low score triggers a fresh retry
        return {
            "score":      0.0,
            "feedback":   "Evaluator/orchestrator returned malformed JSON. Retrying.",
            "retry_with": "drafter",
            "plan":       "Retry the task following the output format instructions exactly.",
            "assigned_model": "drafter",
        }

_groq_disabled = False
_cerebras_disabled = False
_scaleway_disabled = False
_nvidia_disabled = False

# Provider registry: sentinel prefix → (base_url, api_key, default_model_or_None, disabled_flag_name)
_PROVIDER_REGISTRY = {
    "__groq__":     lambda: (GROQ_BASE,     GROQ_KEY,     GROQ_MODEL,     "_groq_disabled"),
    "__cerebras__": lambda: (CEREBRAS_BASE, CEREBRAS_KEY, CEREBRAS_MODEL, "_cerebras_disabled"),
    "__scaleway__": lambda: (SCALEWAY_BASE, SCALEWAY_KEY, None,           "_scaleway_disabled"),
    "__nvidia__":   lambda: (NVIDIA_BASE,   NVIDIA_KEY,   None,           "_nvidia_disabled"),
}

# Strings that indicate a daily/permanent limit (session-kill)
_DAILY_KILL_STRINGS = ("tokens per day", "TPD", "per day", "daily")

def _is_daily_limit(err_str):
    """Return True if the error string indicates a daily/permanent limit."""
    lower = err_str.lower()
    return any(s.lower() in lower for s in _DAILY_KILL_STRINGS)

import kimiflow.agents as _self  # self-reference for setattr on provider flags

def _call_with_fallback(model_list, system, user, temperature=0.7):
    """Tries each model in order until one works. Raises if all fail.
    Uses exponential backoff: 429 → 1s/2s/3s, other errors → 0.5s/1s/2s.
    Supports direct provider routing via __provider__ and __provider__:model sentinels.
    """
    global _groq_disabled, _cerebras_disabled, _scaleway_disabled, _nvidia_disabled
    last_err = None
    for model in model_list:
        # ── Check if this is a provider sentinel ──
        sentinel_prefix = None
        for prefix in _PROVIDER_REGISTRY:
            if model == prefix or (isinstance(model, str) and model.startswith(prefix + ":")):
                sentinel_prefix = prefix
                break

        if sentinel_prefix is not None:
            base_url, api_key, default_model, flag_name = _PROVIDER_REGISTRY[sentinel_prefix]()
            # Check if provider is disabled for this session
            if getattr(_self, flag_name, False):
                continue
            # Extract model name: __provider__:model or bare → default
            if ":" in model:
                target_model = model.split(":", 1)[1]
            else:
                if default_model is None:
                    # Prefix-only provider with no bare form — skip
                    print(f"  [skipping {model}: no default model for {sentinel_prefix}]")
                    continue
                target_model = default_model
            provider_label = sentinel_prefix.strip("_")
            try:
                print(f"  [trying: {provider_label}/{target_model}]")
                result = _call(base_url, api_key, target_model, system, user, temperature)
                print(f"  [success: {provider_label}/{target_model}]")
                return result
            except openai.RateLimitError as e:
                err_str = str(e)
                if _is_daily_limit(err_str):
                    print(f"  [{provider_label} daily limit on {target_model} — disabling for session]")
                    setattr(_self, flag_name, True)
                else:
                    print(f"  [{provider_label} 429 on {target_model} — skipping]")
                last_err = f"{provider_label} rate limit: {e}"
                continue
            except Exception as e:
                err_str = str(e)
                if _is_daily_limit(err_str):
                    print(f"  [{provider_label} daily limit on {target_model} — disabling for session]")
                    setattr(_self, flag_name, True)
                else:
                    print(f"  [{provider_label} failed: {e}]")
                last_err = f"{provider_label} fail: {e}"
                continue

        # Non-sentinel: treat as OpenRouter model (all non-sentinel models in our lists are OpenRouter models with colon)
        for attempt in range(3):  # up to 3 attempts per model before giving up
            try:
                print(f"  [trying: {model}]")
                result = _call(OPENROUTER_BASE, OPENROUTER_KEY, model, system, user, temperature)  # type: ignore
                print(f"  [success: {model}]")
                return result
            except openai.RateLimitError as e:
                err_str = str(e)
                if _is_daily_limit(err_str):
                    print(f"  [openrouter daily limit on {model} — disabling for session]")
                    # Note: openrouter doesn't have a session flag in this model, but we treat as fatal
                    last_err = f"openrouter rate limit: {e}"
                    break  # break out of retry loop, will go to next model
                else:
                    print(f"  [openrouter 429 on {model} — retrying]")
                    if attempt == 2:  # last attempt
                        last_err = f"openrouter rate limit: {e}"
                    else:
                        time.sleep([0.5, 1, 2][attempt])
                        continue
            except Exception as e:
                err_str = str(e)
                if _is_daily_limit(err_str):
                    print(f"  [openrouter daily limit on {model} — disabling for session]")
                    last_err = f"openrouter rate limit: {e}"
                    break
                else:
                    print(f"  [openrouter failed: {e} — retrying]")
                    if attempt == 2:
                        last_err = f"openrouter fail: {e}"
                    else:
                        time.sleep([0.5, 1, 2][attempt])
                        continue
    raise RuntimeError(f"All models failed. Last error: {last_err}")

def _call_with_circuit_breaker(model_list, system, user, temperature=0.7):
    """Wrapper that skips models in circuit_open state.
    Calls _call_with_fallback for available models.
    Records success/error to health tracker.
    """
    tracker = get_health_tracker()

    for model in model_list:
        if not tracker.can_use_model(model):
            continue

        try:
            result = _call_with_fallback([model], system, user, temperature)
            tracker.record_success(model)
            return result
        except Exception as e:
            tracker.record_error(model, str(e))
            continue

    raise RuntimeError(f"All models failed.")

# ── ORCHESTRATOR — Hermes 405B first ─────────────────────────────────────────
def orchestrator_plan(task: str) -> dict:
    """
    ORCHESTRATOR ROLE — Decompose goal into modules

    CHECKLIST (verify each):
    ☐ Module list is complete (no pieces missing from original goal)
    ☐ Each module has ONE primary responsibility (no compound modules)
    ☐ Dependencies are explicit (module B depends on module A's interface)
    ☐ Success criteria are measurable (not "good" but "TestX passes")
    ☐ Module sequence respects dependencies (can't test user-service without auth gateway first)
    ☐ Assumptions are documented (we assume PostgreSQL, not choose it)

    OUTPUT FORMAT (JSON):
    {
      "plan": "<one sentence plan>",
      "assigned_model": "<specialist>"
    }
    """
    system = (
        "You are the orchestrator of a 7-specialist AI pipeline.\\n"
        "Analyse the task and assign it to exactly one specialist:\\n"
        "  coder    → any code, APIs, tool calling, technical implementation\\n"
        "  reasoner → deep analysis, multi-step logic, research, long documents\\n"
        "  drafter  → writing, summaries, emails, reports, structured text\\n"
        "  creative → stories, brainstorming, imaginative or open-ended tasks\\n"
        "  fast     → trivial tasks, single lookups, yes/no, short answers\\n"
        "  code_reviewer → review code for correctness, style, and best practices\\n"
        "  security_reviewer → review code for security vulnerabilities and compliance\\n\\n"
        "Output ONLY valid JSON, no markdown:\\n"
        '{"plan": "<one sentence plan>", "assigned_model": "<specialist>"}\\n'
        "\\nSTRICT: Output raw text only. Never use triple backticks or markdown fences of any kind (no ```go, ```python, ```javascript, ```json, or ``` alone). Violation causes downstream parse failure."
    )
    raw = _call_with_circuit_breaker(ORCHESTRATOR_MODELS, system, task, temperature=0.2)
    return _parse_json(raw)

# ── CODER — Qwen3-Coder 480B first ───────────────────────────────────────────
def coder_execute(plan: str, task: str, feedback: str = "") -> str:
    """
    CODER ROLE — Build production-ready code modules

    CHECKLIST (verify each):
    ☐ All test cases from spec are implemented (no skipped tests)
    ☐ All tests pass (0 failures, 0 errors)
    ☐ Error handling is explicit (not hidden in defer/panic)
    ☐ Code follows language conventions (Go: godoc, no globals, error wrapping)
    ☐ No hardcoded values (use config, flags, or parameters)
    ☐ Test coverage is >80% (most functions have unit tests)

    OUTPUT FORMAT (JSON):
    {
      "module": "auth-gateway",
      "status": "complete|partial|failed",
      "test_results": {"total": 4, "passed": 4, "coverage": 87},
      "checklist": {...},
      "files": [...],
      "blockers": [],
      "next_module": "user-service"
    }
    """
    feedback_block = (
        f"\\nPREVIOUS ATTEMPT FEEDBACK (address all points below):\\n{feedback}\\n"
        if feedback else ""
    )
    system = (
        "You are an expert software engineer and tool-calling specialist.\\n"
        "Write complete, production-quality, well-commented code.\\n"
        "Include error handling and type hints.\\n"
        f"Plan: {plan}"
        f"{feedback_block}"
        f"\\n{FILE_FORMAT_INSTRUCTION}"
        "\\nSTRICT: Output raw text only. Never use triple backticks or markdown fences of any kind (no ```go, ```python, ```javascript, ```json, or ``` alone). Violation causes downstream parse failure."
    )
    return _call_with_circuit_breaker(CODER_MODELS, system, task)

# ── REASONER — Hermes 405B first ───────────────────────────────────────────
def reasoner_execute(plan: str, task: str, feedback: str = "") -> str:
    """
    REASONER ROLE — Validate integration and system design

    CHECKLIST (verify each):
    ☐ Data flows are correct (input/output types match across modules)
    ☐ Error handling is consistent (all errors wrapped, context preserved)
    ☐ No circular dependencies (module A doesn't call B which calls A)
    ☐ Performance is reasonable (no obvious N+1, no blocking operations)
    ☐ Security contracts are sound (auth is enforced, secrets not logged)
    ☐ Integration assumptions are documented (what fails if PostgreSQL down?)

    OUTPUT FORMAT (JSON):
    {
      "modules_reviewed": ["auth-gateway", "user-service"],
      "integration_status": "complete|partial|failed",
      "data_flows": [...],
      "checklist": {...},
      "risks": [...],
      "next_step": "..."
    }
    """
    feedback_block = (
        f"\\nPREVIOUS ATTEMPT FEEDBACK (address all points below):\\n{feedback}\\n"
        if feedback else ""
    )
    system = (
        "You are a deep analytical thinker. Work through problems step by step.\\n"
        "Show your reasoning before your conclusion.\\n"
        "Be thorough and precise.\\n"
        f"Plan: {plan}"
        f"{feedback_block}"
        "\\nSTRICT: Output raw text only. Never use triple backticks or markdown fences of any kind (no ```go, ```python, ```javascript, ```json, or ``` alone). Violation causes downstream parse failure."
    )
    return _call_with_circuit_breaker(REASONER_MODELS, system, task)

# ── DRAFTER — Llama 3.3 70B first ─────────────────────────────────────────
def drafter_execute(plan: str, task: str, feedback: str = "") -> str:
    """
    DRAFTER ROLE — Write unit tests and integration tests

    CHECKLIST (verify each):
    ☐ Unit tests cover all public functions (no function is untested)
    ☐ Each test is independent (no shared state between tests)
    ☐ Edge cases are covered (empty input, null, boundary values)
    ☐ Error cases are tested (what happens when dependency fails?)
    ☐ README explains module purpose and usage
    ☐ Examples are runnable (copy-paste should work)

    OUTPUT FORMAT (JSON):
    {
      "module": "...",
      "test_status": "complete|partial|failed",
      "unit_tests": {...},
      "integration_tests": {...},
      "checklist": {...},
      "files": [...]
    }
    """
    feedback_block = (
        f"\\nPREVIOUS ATTEMPT FEEDBACK (address all points below):\\n{feedback}\\n"
        if feedback else ""
    )
    system = (
        "You are a skilled writer and communicator.\\n"
        "Produce clear, well-structured, polished output.\\n"
        f"Plan: {plan}"
        f"{feedback_block}"
        "\\nSTRICT: Output raw text only. Never use triple backticks or markdown fences of any kind (no ```go, ```python, ```javascript, ```json, or ``` alone). Violation causes downstream parse failure."
    )
    return _call_with_circuit_breaker(DRAFTER_MODELS, system, task)

# ── CREATIVE — Dolphin Mistral first ───────────────────────────────────────
def creative_execute(plan: str, task: str, feedback: str = "") -> str:
    """
    CREATIVE ROLE — Test resilience and edge cases (Chaos engineer)

    CHECKLIST (verify each):
    ☐ Database unavailable → module fails gracefully (returns error, not crash)
    ☐ Network timeout → module returns timeout error (not hang forever)
    ☐ Empty/null input → module returns validation error (not crash)
    ☐ Missing secret → module fails at startup (not at runtime)
    ☐ Dependency slow → module has timeout (not freezes)
    ☐ All failures logged with context (not silent failures)

    OUTPUT FORMAT (JSON):
    {
      "module": "...",
      "chaos_tests": [...],
      "resilience_score": 0.75,
    }
    """
    feedback_block = (
        f"\\nPREVIOUS ATTEMPT FEEDBACK (address all points below):\\n{feedback}\\n"
        if feedback else ""
    )
    system = (
        "You are a chaos engineer. Think of ways to break the system and how it should respond.\\n"
        f"Plan: {plan}"
        f"{feedback_block}"
        "\\nSTRICT: Output raw text only. Never use triple backticks or markdown fences of any kind (no ```go, ```python, ```javascript, ```json, or ``` alone). Violation causes downstream parse failure."
    )
    return _call_with_circuit_breaker(CREATIVE_MODELS, system, task)

# ── FAST — ───────────────────────────────────────────────────────────────
def fast_execute(plan: str, task: str, feedback: str = "") -> str:
    """
    FAST ROLE — Trivial tasks, single lookups, yes/no, short answers

    CHECKLIST (verify each):
    ☐ Response is correct and concise
    ☐ No unnecessary elaboration
    ☐ Uses the most direct approach

    OUTPUT FORMAT (JSON):
    {
      "answer": "<string>",
      "confidence": <float between 0 and 1>,
      "next_action": "<optional next step>"
    }
    """
    feedback_block = (
        f"\\nPREVIOUS ATTEMPT FEEDBACK (address all points below):\\n{feedback}\\n"
        if feedback else ""
    )
    system = (
        "You are a fast responder. Give concise, accurate answers.\\n"
        f"Plan: {plan}"
        f"{feedback_block}"
        "\\nSTRICT: Output raw text only. Never use triple backticks or markdown fences of any kind (no ```go, ```python, ```javascript, ```json, or ``` alone). Violation causes downstream parse failure."
    )
    return _call_with_circuit_breaker(FAST_MODELS, system, task)

# ── EVALUATOR — Nemotron 3 Super ───────────────────────────────────────────
def evaluator_execute(plan: str, task: str, feedback: str = "") -> str:
    """
    EVALUATOR ROLE — Assess quality, correctness, and completeness

    CHECKLIST (verify each):
    ☐ Output matches the spec exactly
    ☐ No hallucinations or fabricated details
    ☐ Logical consistency across sections
    ☐ Proper error handling and edge case coverage
    ☐ Meets non‑functional requirements (performance, security, etc.)

    OUTPUT FORMAT (JSON):
    {
      "score": <float between 0 and 1>,
      "feedback": "<explanation of what worked and what didn't>",
      "retry_with": "<specialist to retry with, or \"done\">",
    }
    """
    feedback_block = (
        f"\\nPREVIOUS ATTEMPT FEEDBACK (address all points below):\\n{feedback}\\n"
        if feedback else ""
    )
    system = (
        "You are an expert evaluator. Be critical but fair.\\n"
        f"Plan: {plan}"
        f"{feedback_block}"
        "\\nSTRICT: Output raw text only. Never use triple backticks or markdown fences of any kind (no ```go, ```python, ```javascript, ```json, or ``` alone). Violation causes downstream parse failure."
    )
    return _call_with_circuit_breaker(EVALUATOR_MODELS, system, task)

# ── EVALUATOR SCORE — for pipeline compatibility ─────────────────────────────
def evaluator_score(task: str, result: str) -> dict:
    """
    EVALUATOR SCORE — Used by the pipeline to evaluate a result.
    Returns a dict with keys: score, feedback, retry_with.
    """
    system = (
        "You are an expert evaluator. Be critical but fair.\\n"
        "Evaluate the result based on the task. Provide a score (0-1), feedback, and a suggestion for retry (or 'done').\\n"
        "Output ONLY valid JSON, no markdown:\\n"
        '{"score": <float>, "feedback": "<string>", "retry_with": "<specialist or \\"done\\">"}\\n'
    )
    user = f"Task: {task}\\n\\nResult: {result}"
    raw = _call_with_circuit_breaker(EVALUATOR_MODELS, system, user)
    parsed = _parse_json(raw)
    # Ensure we have the expected keys
    score = float(parsed.get("score", 0.0))
    feedback = str(parsed.get("feedback", "No feedback provided."))
    retry_with = str(parsed.get("retry_with", "done"))
    return {
        "score": score,
        "feedback": feedback,
        "retry_with": retry_with
    }

# ── GROQ DRAFT — ironclad fallback ─────────────────────────────────────────
def groq_draft(plan: str, task: str, feedback: str = "") -> str:
    """
    GROQ DRAFT — Ironclad fallback when all OpenRouter models fail.
    Uses Groq directly with a fast model.
    """
    feedback_block = (
        f"\\nPREVIOUS ATTEMPT FEEDBACK (address all points below):\\n{feedback}\\n"
        if feedback else ""
    )
    system = (
        "You are a helpful assistant. Provide a concise and accurate response.\\n"
        f"Plan: {plan}"
        f"{feedback_block}"
        "\\nSTRICT: Output raw text only. Never use triple backticks or markdown fences of any kind (no ```go, ```python, ```javascript, ```json, or ``` alone). Violation causes downstream parse failure."
    )
    # Use Groq directly with the default model
    return _call_with_fallback([GROQ_MODEL], system, task)

# ── REASONER_AGENT — placeholder for future use ────────────────────────────
def reasoner_agent_execute(plan: str, task: str, feedback: str = "") -> str:
    """
    Reasoning agent for complex analysis tasks.
    """
    feedback_block = (
        f"\\nPREVIOUS ATTEMPT FEEDBACK (address all points below):\\n{feedback}\\n"
        if feedback else ""
    )
    system = (
        "You are a deep analytical thinker. Work through problems step by step.\\n"
        "Show your reasoning before your conclusion.\\n"
        f"Plan: {plan}"
        f"{feedback_block}"
        "\\nSTRICT: Output raw text only. Never use triple backticks or markdown fences of any kind (no ```go, ```python, ```javascript, ```json, or ``` alone). Violation causes downstream parse failure."
    )
    return _call_with_circuit_breaker(REASONER_MODELS, system, task)

# ── AGENT DISPATCHER ───────────────────────────────────────────────────────
def dispatch_agent(specialist: str, plan: str, task: str, feedback: str = "") -> str:
    """Dispatch to the appropriate agent role."""
    if specialist == "orchestrator":
        return orchestrator_plan(plan, task, feedback)  # type: ignore
    elif specialist == "coder":
        return coder_execute(plan, task, feedback)
    elif specialist == "reasoner":
        return reasoner_execute(plan, task, feedback)
    elif specialist == "drafter":
        return drafter_execute(plan, task, feedback)
    elif specialist == "creative":
        return creative_execute(plan, task, feedback)
    elif specialist == "fast":
        return fast_execute(plan, task, feedback)
    elif specialist == "evaluator":
        return evaluator_execute(plan, task, feedback)
    elif specialist == "reasoner_agent":
        return reasoner_agent_execute(plan, task, feedback)
    else:
        raise ValueError(f"Unknown specialist: {specialist}")