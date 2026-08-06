"""
Custom Agent Demo: Code Security Reviewer

A standalone agent that demonstrates the Daedalus/KimiFlow agent pattern
without modifying core files. Uses existing infrastructure (models, circuit breaker, etc.).

Run: python custom_security_reviewer.py "code to review"
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from kimiflow.agents import _call_with_circuit_breaker, _parse_json
from models import REASONER_MODELS  # Reuse reasoner models for security analysis


SECURITY_SYSTEM_PROMPT = """You are a Senior Security Engineer reviewing code for vulnerabilities.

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


def security_review(code: str, context: str = "") -> dict:
    """
    Review code for security issues.
    
    Args:
        code: The code to review
        context: Optional context (framework, purpose, etc.)
    
    Returns:
        Parsed JSON with issues, summary, risk_score
    """
    user_msg = f"""Code to review:
```python
{code}
```

Context: {context or 'General purpose Python code'}

Identify all security issues. Be thorough but practical - flag real risks, not theoretical ones."""
    
    raw = _call_with_circuit_breaker(
        REASONER_MODELS,
        SECURITY_SYSTEM_PROMPT,
        user_msg,
        temperature=0.1
    )
    
    return _parse_json(raw)


def main():
    if len(sys.argv) < 2:
        print("Usage: python custom_security_reviewer.py \"code to review\" [context]")
        print("\nExample:")
        print('  python custom_security_reviewer.py "import os; os.system(user_input)" "CLI tool"')
        sys.exit(1)
    
    code = sys.argv[1]
    context = sys.argv[2] if len(sys.argv) > 2 else ""
    
    print(f"\n[Security Reviewer] Analyzing code ({len(code)} chars)...")
    print(f"[Security Reviewer] Context: {context or 'None'}\n")
    
    result = security_review(code, context)
    
    print(f"Summary: {result.get('summary', 'unknown')}")
    print(f"Risk Score: {result.get('risk_score', 0.0):.2f}")
    print(f"Issues Found: {len(result.get('issues', []))}\n")
    
    for i, issue in enumerate(result.get('issues', []), 1):
        print(f"  {i}. [{issue.get('severity', '?').upper()}] {issue.get('type', '?')}")
        print(f"     Location: {issue.get('location', 'unknown')}")
        print(f"     Issue: {issue.get('description', 'N/A')}")
        print(f"     Fix: {issue.get('recommendation', 'N/A')}")
        print()


if __name__ == "__main__":
    main()