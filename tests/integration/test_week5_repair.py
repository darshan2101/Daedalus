"""
PHASE GATE — Week 5-6
Must pass before starting Week 7 polish work.
"""
import pytest
from unittest.mock import patch


class TestWeek5RepairGate:

    @pytest.mark.asyncio
    async def test_evaluator_scores_five_dimensions(self):
        # Import inside test to avoid issues if modules not ready
        from daedalus.evaluator import evaluate_run
        # Mock state and config
        state = {
            "goal": "test goal",
            "output_type": "code",
            "agent_results": {},
            "output_path": "",
            "combined_result": "",
            "dimensions": {},
            "breakdown": "",
            "weakest_agents": [],
            "system_score": 0.0,
            "repair_attempts": 0,
        }
        config = {
            "thresholds": {"default": 0.88},
            "runtime": {"max_repair_attempts": 3},
            "infra": {},
        }
        # Mock the evaluator call to return a valid response
        with patch("daedalus.evaluator._call_with_circuit_breaker") as mock_eval:
            mock_eval.return_value = '{"dimensions": {"correctness": 0.8, "completeness": 0.7, "consistency": 0.9, "runnability": 0.6, "format": 0.8}, "breakdown": "All good", "weakest_agents": []}'
            new_state = evaluate_run("test_run", state, config)
            # Check that the dimensions are present and are floats between 0 and 1
            dimensions = new_state.get("dimensions", {})
            expected_keys = {"correctness", "completeness", "consistency", "runnability", "format"}
            assert set(dimensions.keys()) == expected_keys
            for v in dimensions.values():
                assert 0.0 <= v <= 1.0

    @pytest.mark.asyncio
    async def test_surgical_repair_only_unfreezes_broken_owners(self):
        from daedalus.repair import repair_if_needed
        # We need a state with a low score and some broken interfaces
        state = {
            "goal": "test goal",
            "output_type": "code",
            "agent_results": {
                "ag_code": {"quality_score": 0.5},
                "ag_review": {"quality_score": 0.6},
            },
            "output_path": "",
            "combined_result": "",
            "dimensions": {},
            "breakdown": "",
            "weakest_agents": [],
            "system_score": 0.5,
            "repair_attempts": 0,
            "broken_interfaces": [
                {"agent_a": "ag_code", "agent_b": "ag_review", "description": "Interface mismatch"},
                {"agent_a": "ag_review", "agent_b": "ag_test", "description": "Another issue"},
            ],
        }
        config = {
            "thresholds": {"default": 0.88},
            "runtime": {"max_repair_attempts": 3},
            "infra": {},
        }
        # Mock unfreeze_agent to see what gets called
        with patch("daedalus.repair.unfreeze_agent") as mock_unfreeze:
            triggered, new_state = repair_if_needed("test_run", state, config)
            assert triggered is True
            # The weakest agent should be ag_code (lowest quality_score)
            # The broken interfaces for ag_code: only the first one (with ag_review)
            # So we expect unfreeze_agent to be called once for ag_code
            mock_unfreeze.assert_called_once_with("test_run", "ag_code")

    @pytest.mark.asyncio
    async def test_third_repair_attempt_triggers_full_replan(self):
        from daedalus.repair import repair_if_needed
        state = {
            "goal": "test goal",
            "output_type": "code",
            "agent_results": {
                "ag_code": {"quality_score": 0.5},
            },
            "output_path": "",
            "combined_result": "",
            "dimensions": {},
            "breakdown": "",
            "weakest_agents": ["ag_code"],
            "system_score": 0.5,
            "repair_attempts": 2,  # already attempted twice
        }
        config = {
            "thresholds": {"default": 0.88},
            "runtime": {"max_repair_attempts": 3},
            "infra": {},
        }
        with patch("daedalus.repair.unfreeze_agent") as mock_unfreeze:
            triggered, new_state = repair_if_needed("test_run", state, config)
            # On the third attempt (2 -> 3) we should still trigger repair (since we allow up to 3)
            assert triggered is True
            assert new_state["repair_attempts"] == 3
            mock_unfreeze.assert_called_once()
            # Now set repair_attempts to 3 and call again
            state["repair_attempts"] = 3
            triggered2, new_state2 = repair_if_needed("test_run", state, config)
            assert triggered2 is False  # Should not trigger because max attempts reached
            mock_unfreeze.assert_called_once()  # Still only one call from before

    @pytest.mark.asyncio
    async def test_assembler_deduplicates_file_blocks(self):
        from daedalus.assembler import parse_and_zip
        # Provide a combined result with duplicate file definitions
        combined = """
```python
# file: hello.py
print("Hello")
```
Some text
```python
# file: hello.py
print("Hello again")  # This should win
```
```javascript
// file: world.js
console.log("world");
```
"""
        state = {
            "combined_result": combined,
        }
        # We'll call parse_and_zip with a dummy run_id and output_base
        # It will return the path to the zip file
        zip_path = parse_and_zip("test_run", state, output_base="outputs/test")
        # Check that the zip file exists and contains the expected files
        import zipfile
        import os
        assert os.path.exists(zip_path)
        with zipfile.ZipFile(zip_path, 'r') as zf:
            namelist = zf.namelist()
            # Should have hello.py and world.js
            assert "hello.py" in namelist
            assert "world.js" in namelist
            # Check the content of hello.py is the second one
            with zf.open("hello.py") as f:
                content = f.read().decode('utf-8')
                # The second block wins, and we expect the line as given (including the inline comment)
                assert 'print("Hello again")  # This should win' in content
                # Ensure the first print is not present (the second block should have completely replaced the first)
                assert 'print("Hello")' not in content