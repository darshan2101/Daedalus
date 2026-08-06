# Test Run 1 — Hello World FastAPI App

## Command
```bash
./.venv/Scripts/python.exe main.py "Create a hello world FastAPI app with a single /health endpoint" --max-depth 1
```

## Result: ✅ SUCCESS

**Run ID**: `run_aa383823`
**System Score**: `0.93` (threshold for code: 0.88 — **PASS**)
**Build Package**: `outputs/builds/run_aa383823.zip`

---

## Execution Trace

### Phase 1: Strategic Planning
- **Planner Model**: Ollama `nemotron-3-super` (success)
- **Output Type**: `code`
- **Plan**: Minimal FastAPI app with `/health` endpoint returning JSON
- **DAG**: Single agent (Wave 0)
  - `ag_0001` (coder): Write FastAPI app in Python (main.py)

### Phase 2: LangGraph Orchestration
- **Executor**: LangGraph (config: `use_langgraph: true`)
- **Wave 0**: 1 agent, parallel cap = 3

#### Agent `ag_0001` (coder)
- **Orchestrator**: Groq `llama-3.3-70b-versatile` → assigned `coder`
- **Coder**: Cerebras `gpt-oss-120b` (success, 2849 chars)
- **Evaluator**: NVIDIA `nemotron-3-super-120b-a12b:free`
- **Score**: 1.00 → Router: "Score 1.00 ≥ 0.9 and evaluator says done — finishing"
- **Status**: PASSED

### Phase 3: Merge
- No conflicts (single agent)

### Phase 4: Aggregate
- Output: `F:\Darshan-New\Daedalus\outputs\workspace\run_aa383823\final_code\`
- Files: `main.py`, `requirements.txt`, `README.md`

### Phase 5: System Evaluation
- **Real Runnability Check**: 0.70 (imports OK, no tests found)
- **LLM Evaluator**: NVIDIA `nemotron-3-super-120b-a12b:free`
- **Dimensions**:
  | Dimension | Score | Weight |
  |-----------|-------|--------|
  | Correctness | 1.0 | 0.3 |
  | Completeness | 1.0 | 0.2 |
  | Consistency | 0.95 | 0.2 |
  | Runnability | 0.7 | 0.2 |
  | Format | 1.0 | 0.1 |
- **Weighted Score**: 0.93
- **Breakdown**: "Correctly implements FastAPI app with /health endpoint returning {\"status\": \"ok\"}. All requested features present. Minor over-engineering (global exception handler, extra imports) slightly affects consistency."

### Phase 6: Assembly
- **ZIP**: `outputs/builds/run_aa383823.zip` (2 files: main.py, requirements.txt)

---

## Generated Code

### main.py
```python
# file: main.py
"""FastAPI application entry point..."""
from __future__ import annotations
import logging
from typing import Any, Dict
import uvicorn
from fastapi import FastAPI, HTTPException, Request, Response, status

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s - %(message)s")
logger = logging.getLogger(__name__)

def create_app() -> FastAPI:
    app = FastAPI(title="Health Check Service", version="1.0.0")
    
    @app.get("/health", response_model=Dict[str, str], status_code=status.HTTP_200_OK, summary="Health check endpoint", tags=["Health"])
    async def health_check() -> Dict[str, str]:
        logger.info("Health check requested")
        return {"status": "ok"}
    
    @app.exception_handler(Exception)
    async def generic_exception_handler(request: Request, exc: Exception) -> Response:
        logger.error("Unhandled exception: %s", exc, exc_info=True)
        return Response(content='{"detail":"Internal server error"}', media_type="application/json", status_code=status.HTTP_500_INTERNAL_SERVER_ERROR)
    
    return app

app: FastAPI = create_app()

if __name__ == "__main__":
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=False, log_level="info")
```

### requirements.txt
```
fastapi>=0.95.0
uvicorn[standard]>=0.22.0
```

---

## Runtime Verification

```bash
# Install deps
/f/Darshan-New/Daedalus/.venv/Scripts/python.exe -m pip install -r requirements.txt

# Run server (background)
/f/Darshan-New/Daedalus/.venv/Scripts/python.exe main.py
# → Uvicorn running on http://0.0.0.0:8000

# Test endpoint
curl http://localhost:8000/health
# → {"status":"ok"} ✅
```

**App runs successfully. Endpoint returns expected JSON.**

---

## Key Observations

1. **Planner used Ollama Cloud** (nemotron-3-super) — first provider in waterfall for planner role
2. **Coder used Cerebras** (gpt-oss-120b) — direct provider, fast
3. **Evaluator used NVIDIA NIM** (nemotron-3-super-120b-a12b:free) — OpenRouter free tier
4. **Runnability score 0.7** — no tests generated, only import check passed
5. **System score 0.93 > 0.88 threshold** — run completes without repair loop
6. **Single wave, single agent** — `--max-depth 1` prevents fragmentation
7. **Output includes factory pattern + global exception handler** — more than minimal but functional

---

## Files Created

- `outputs/workspace/run_aa383823/final_code/main.py`
- `outputs/workspace/run_aa383823/final_code/requirements.txt`
- `outputs/workspace/run_aa383823/final_code/README.md`
- `outputs/builds/run_aa383823.zip`