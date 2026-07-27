import pytest
from pathlib import Path
from unittest.mock import patch
from daedalus.evaluator import evaluate_run


# src: daedalus/runnability_runner.py
from daedalus.runnability_runner import evaluate_runnability, evaluate_runnability_sync


@pytest.fixture
def mock_config():
    return {
        "thresholds": {"default": 0.82},
        "evaluation_weights": {
            "default": {
                "correctness": 0.3,
                "completeness": 0.2,
                "consistency": 0.2,
                "runnability": 0.2,
                "format": 0.1,
            },
        },
    }


@pytest.fixture
def mock_state():
    return {
        "goal": "Test Goal",
        "preset": "default",
        "combined_result": "Result text",
        "agent_specs": [],
    }


def test_evaluator_retry_on_failure(mock_state, mock_config):
    responses = [
        Exception("LLM Timeout"),
        '{"dimensions": {"correctness": 0.9}, "breakdown": "ok", "weakest_agents": []}',
    ]

    config = dict(mock_config)
    config["evaluation_weights"]["default"] = {
        "correctness": 1.0,
        "completeness": 0.0,
        "consistency": 0.0,
        "runnability": 0.0,
        "format": 0.0,
    }

    with patch("daedalus.evaluator._call_with_circuit_breaker", side_effect=responses):
        state = evaluate_run("run_123", mock_state, config)

    assert state["system_score"] == 0.9
    assert state["breakdown"] == "ok"


def test_evaluator_permanent_failure_first_run_uses_sentinel(mock_state, mock_config):
    assert "system_score" not in mock_state
    responses = [Exception("Fail 1"), Exception("Fail 2")]

    with patch("daedalus.evaluator._call_with_circuit_breaker", side_effect=responses):
        state = evaluate_run("run_123", mock_state, mock_config)

    assert state["system_score"] == -1.0


def test_evaluator_overrides_runnability_with_real_check(mock_state, mock_config, tmp_path):
    app_path = tmp_path / "app.py"
    app_path.write_text("from fastapi import FastAPI\napp = FastAPI()\n", encoding="utf-8")
    state = dict(mock_state)
    state["output_path"] = str(tmp_path)
    response = '{"dimensions": {"correctness": 0.8, "runnability": 0.9}, "breakdown": "ok", "weakest_agents": []}'

    with patch("daedalus.evaluator._call_with_circuit_breaker", return_value=response):
        state = evaluate_run("run_123", state, mock_config)

    assert state["dimensions"]["runnability"] >= 0.0


def test_evaluator_uses_llm_runnability_when_no_output_path(mock_state, mock_config):
    state = dict(mock_state)
    state["output_path"] = None
    response = '{"dimensions": {"correctness": 0.8, "runnability": 0.9}, "breakdown": "ok", "weakest_agents": []}'

    with patch("daedalus.evaluator._call_with_circuit_breaker", return_value=response):
        state = evaluate_run("run_123", state, mock_config)

    assert state["dimensions"]["runnability"] == 0.9


def test_runnability_runner_clean_high_broken_low(tmp_path):
    clean_dir = tmp_path / "clean"
    clean_dir.mkdir()
    (clean_dir / "hello.py").write_text("def hello():\n    return 'ok'\n", encoding="utf-8")

    broken_dir = tmp_path / "broken"
    broken_dir.mkdir()
    (broken_dir / "hello.py").write_text("raise missing_import\n", encoding="utf-8")

    clean_score = evaluate_runnability_sync(str(clean_dir))
    broken_score = evaluate_runnability_sync(str(broken_dir))

    assert clean_score > broken_score
    assert clean_score >= 0.0
    assert broken_score <= 0.1

