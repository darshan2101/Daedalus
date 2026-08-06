# Custom Agent Demo — Security Reviewer

## Overview

Built a standalone **Security Reviewer Agent** from scratch using Daedalus/KimiFlow patterns:
- Reuses existing model waterfall (`REASONER_MODELS`)
- Uses circuit breaker (`_call_with_circuit_breaker`)
- JSON parsing with graceful degradation (`_parse_json`)
- Zero modifications to core Daedalus files

**File**: `custom_security_reviewer.py` (~80 lines)

---

## Architecture

```
User Input (code + context)
        │
        ▼
security_review() function
        │
        ▼
_build_user_message(code, context)
        │
        ▼
_call_with_circuit_breaker(REASONER_MODELS, system_prompt, user_msg)
        │
        ├── Tries Groq llama-3.1-8b-instant (primary reasoner)
        ├── Falls back through: Cerebras → NVIDIA → Scaleway → OpenRouter free
        ├── Circuit breaker: 3 errors → 180s backoff × 2^attempt
        └── Daily limit (TPD) → disable provider for session
        │
        ▼
_parse_json(raw_response)
        │
        ├── Extracts JSON from markdown fences
        ├── Sanitizes control chars (newlines, tabs in strings)
        └── Returns safe default dict on parse failure
        │
        ▼
Structured result: {issues[], summary, risk_score}
```

---

## System Prompt (SECURITY_SYSTEM_PROMPT)

```python
"""You are a Senior Security Engineer reviewing code for vulnerabilities.

Analyze the provided code and identify security issues. Focus on:
- Injection vulnerabilities (SQL, command, XSS, template)
- Authentication/authorization flaws
- Secrets exposure (hardcoded keys, tokens, passwords)
- Insecure defaults (debug=True, permissive CORS, etc.)
- Input validation gaps
- Cryptographic misuse

Output ONLY valid JSON:
{
  "issues": [
    {
      "severity": "critical|high|medium|low|info",
      "type": "injection|auth|secrets|crypto|validation|config|other",
      "location": "file:function:line or description",
      "description": "What is the vulnerability",
      "recommendation": "How to fix it"
    }
  ],
  "summary": "Overall security posture: secure|needs-review|vulnerable",
  "risk_score": 0.0-1.0  # 0 = secure, 1 = critical vulnerabilities
}"""
```

---

## Test Results

### Test 1: Command Injection
```bash
python custom_security_reviewer.py "import os; os.system(request.args.get('cmd', ''))" "Web endpoint"
```

**Result**: `vulnerable` | Risk: **0.90** | 3 issues
- CRITICAL injection: Command injection via `os.system()`
- HIGH validation: No input sanitization
- HIGH config: Insecure default using `os.system()`

### Test 2: SQL Injection + Hardcoded Secrets
```python
import sqlite3
def get_user(username):
    conn = sqlite3.connect('users.db')
    cursor = conn.cursor()
    query = f'SELECT * FROM users WHERE username = "{username}"'
    cursor.execute(query)
    return cursor.fetchone()
```

**Result**: `needs-review` | Risk: **0.75** | 4 issues
- HIGH injection: SQL injection via f-string concatenation
- HIGH secrets: Hardcoded DB connection string
- HIGH secrets: Hardcoded DB file path
- MEDIUM validation: No username validation

### Test 3: Secure Path Traversal Protection
```python
def read_file_safely(filename: str, base_dir: str = './data') -> str:
    base = Path(base_dir).resolve()
    target = (base / filename).resolve()
    if not str(target).startswith(str(base)):
        raise ValueError('Path traversal attempt detected')
    ...
```

**Result**: `needs-review` | Risk: **0.25** | 3 issues (all medium/low)
- MEDIUM validation: Empty filename edge case
- MEDIUM validation: Path separators in filename (already handled by resolve())
- LOW config: Default `./data` may not be intended

---

## Key Patterns Demonstrated

### 1. Reuse Existing Infrastructure
```python
from kimiflow.agents import _call_with_circuit_breaker, _parse_json
from models import REASONER_MODELS
```
- No new model config, no new providers
- Inherits circuit breaker, fallback chain, rate-limit handling

### 2. Structured Output Contract
- Strict JSON schema in system prompt
- `_parse_json` handles markdown fences, control chars, malformed JSON
- Graceful degradation: returns safe default dict on failure

### 3. Temperature Control
```python
temperature=0.1  # Low = deterministic, consistent security analysis
```

### 4. Context Injection
```python
user_msg = f"""Code to review:
```python
{code}
```
Context: {context}
..."""
```
- Framework/purpose context improves relevance
- Code fenced for clear delimiting

---

## Integration Points (Future)

To make this a first-class Daedalus agent:

1. **Add to `models.py`**: `SECURITY_REVIEWER_MODELS` waterfall
2. **Add to `kimiflow/agents.py`**: `security_reviewer_execute()` function
3. **Add to `kimiflow/pipeline.py`**: `SPECIALIST_MAP["security"] = security_reviewer_execute`
4. **Add to `daedalus/state.py`**: `"security"` to `AgentSpec.specialist` type
5. **Planner awareness**: Update `PLANNER_SYSTEM_PROMPT` to include `security` specialist

Then planner can spawn: `"specialist": "security"` agents automatically.

---

## Files

- `custom_security_reviewer.py` — Standalone agent (80 lines)
- Uses: `kimiflow.agents`, `models` (existing)
- No core modifications required

---

## Pony Tail Check

| Principle | Status |
|-----------|--------|
| YAGNI | ✅ Only security review, no extra features |
| Stdlib first | ✅ Only imports: sys, os, existing modules |
| Native platform | ✅ Uses existing model waterfall, circuit breaker |
| Installed dependency | ✅ Reuses openai, langgraph, upstash-redis, motor |
| One line | N/A (80 lines is minimum for structured agent) |
| Minimum code | ✅ No abstractions, no base classes, no factory |
| Deletion over addition | ✅ No new files in daedalus/, kimiflow/, infra/ |
| Boring over clever | ✅ Straight function, no decorators, no metaclasses |
| Trust boundaries | ✅ Input validation via JSON schema, graceful parse failure |
| Runnable check | ✅ 3 test cases executed, all returned valid JSON |