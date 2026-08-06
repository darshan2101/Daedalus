"""Unit tests for GlobalCoordinator — topological sort only, no I/O."""
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from daedalus.coordinator import GlobalCoordinator

class TestTopologicalSort:
    def test_no_deps_is_single_wave(self):
        state = {
            "run_id": "test",
            "agent_specs": [
                {"agent_id": "ag_1", "task": "t1"},
                {"agent_id": "ag_2", "task": "t2"}
            ],
            "dep_graph": {}
        }
        coord = GlobalCoordinator(state, {})
        waves = coord.get_execution_waves()
        assert len(waves) == 1
        assert len(waves[0]) == 2

    def test_linear_chain_is_sequential_waves(self):
        state = {
            "run_id": "test",
            "agent_specs": [
                {"agent_id": "ag_1", "task": "t1"},
                {"agent_id": "ag_2", "task": "t2"}
            ],
            "dep_graph": {"ag_2": ["ag_1"]} # ag_2 depends on ag_1
        }
        coord = GlobalCoordinator(state, {})
        waves = coord.get_execution_waves()
        assert len(waves) == 2
        assert waves[0][0]["agent_id"] == "ag_1"
        assert waves[1][0]["agent_id"] == "ag_2"

    def test_saas_pattern_produces_three_waves(self):
        # schema -> auth -> (backend, frontend) -> docs
        state = {
            "run_id": "test",
            "agent_specs": [
                {"agent_id": "ag_sc", "task": "schema"},
                {"agent_id": "ag_au", "task": "auth"},
                {"agent_id": "ag_be", "task": "backend"},
                {"agent_id": "ag_fe", "task": "frontend"},
                {"agent_id": "ag_dc", "task": "docs"}
            ],
            "dep_graph": {
                "ag_au": ["ag_sc"],
                "ag_be": ["ag_au"],
                "ag_fe": ["ag_au"],
                "ag_dc": ["ag_be", "ag_fe"]
            }
        }
        coord = GlobalCoordinator(state, {})
        waves = coord.get_execution_waves()
        assert len(waves) == 4
        assert waves[0][0]["agent_id"] == "ag_sc"
        assert waves[1][0]["agent_id"] == "ag_au"
        assert len(waves[2]) == 2
        assert waves[3][0]["agent_id"] == "ag_dc"

    def test_empty_graph_returns_empty_waves(self):
        state = {"run_id": "test", "agent_specs": [], "dep_graph": {}}
        coord = GlobalCoordinator(state, {})
        waves = coord.get_execution_waves()
        assert waves == []


@pytest.mark.asyncio
async def test_coordinator_preserves_previous_good_result_on_error(monkeypatch):
    """C2 fix: agent errors should not overwrite previously successful outputs."""
    # Setup state with existing good result
    state = {
        "run_id": "test",
        "agent_results": {
            "ag_1": {"agent_id": "ag_1", "status": "done", "result": "good output", "quality_score": 0.95}
        },
        "agent_specs": [{"agent_id": "ag_1", "task": "t1"}],
        "dep_graph": {}
    }

    # Mock MajorAgent to return an error unconditionally
    class MockMajorAgent:
        def __init__(self, *args, **kwargs): pass
        async def run(self):
            return {"agent_id": "ag_1", "status": "error", "result": "", "quality_score": 0.0}

    # Patch all external dependencies where they are actually imported/used
    monkeypatch.setattr("daedalus.coordinator.update_run_status", AsyncMock())
    monkeypatch.setattr("daedalus.coordinator.is_frozen", lambda *args: False)
    monkeypatch.setattr("daedalus.coordinator.freeze_agent", lambda *args: None)
    monkeypatch.setattr("daedalus.major_agent.MajorAgent", MockMajorAgent)
    monkeypatch.setattr("daedalus.merger.detect_and_resolve_all", AsyncMock(return_value=([], state["agent_results"])))
    monkeypatch.setattr("daedalus.aggregator.aggregate", lambda r, s, c: s)
    monkeypatch.setattr("daedalus.evaluator.evaluate_run", lambda r, s, c: s)
    monkeypatch.setattr("daedalus.repair.repair_if_needed", lambda r, s, c: (False, s))

    coord = GlobalCoordinator(state, {})
    await coord.run()

    # Assert previous good result is preserved
    assert state["agent_results"]["ag_1"]["status"] == "done"
    assert state["agent_results"]["ag_1"]["result"] == "good output"


@pytest.mark.asyncio
async def test_wave_delay_stagger_execution(monkeypatch):
    """Verify wave_delay_seconds calls asyncio.sleep between agent creations within a wave."""
    state = {
        "run_id": "test_run",
        "dep_graph": {
            "ag_1": [],
            "ag_2": [],
            "ag_3": []
        },
        "agent_specs": [
            {"agent_id": "ag_1", "task": "Task 1", "role": "coder"},
            {"agent_id": "ag_2", "task": "Task 2", "role": "coder"},
            {"agent_id": "ag_3", "task": "Task 3", "role": "coder"}
        ]
    }

    config = {
        "runtime": {"wave_delay_seconds": 5}
    }

    monkeypatch.setattr("daedalus.coordinator.update_run_status", AsyncMock())
    monkeypatch.setattr("daedalus.coordinator.is_frozen", lambda *args: False)
    monkeypatch.setattr("daedalus.coordinator.freeze_agent", lambda *args: None)
    monkeypatch.setattr("daedalus.major_agent.MajorAgent", MagicMock())
    monkeypatch.setattr("daedalus.merger.detect_and_resolve_all", AsyncMock(return_value=([], {})))
    monkeypatch.setattr("daedalus.aggregator.aggregate", lambda r, s, c: s)
    monkeypatch.setattr("daedalus.evaluator.evaluate_run", lambda r, s, c: s)
    monkeypatch.setattr("daedalus.repair.repair_if_needed", lambda r, s, c: (False, s))

    mock_major_instance = MagicMock()
    mock_major_instance.run = AsyncMock(return_value={"status": "done", "quality_score": 1.0, "result": "mock"})
    monkeypatch.setattr("daedalus.major_agent.MajorAgent", MagicMock(return_value=mock_major_instance))

    from daedalus.coordinator import GlobalCoordinator
    coord = GlobalCoordinator(state, config)

    # We patch inside coordinator so we intercept exactly its sleep calls
    with patch("daedalus.coordinator.asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
        await coord.run()
        # 1 wave of 3 agents.
        # Index 0 gets no sleep. Index 1 gets sleep(5). Index 2 gets sleep(5).
        assert mock_sleep.call_count == 2
        mock_sleep.assert_called_with(5)


@pytest.mark.asyncio
async def test_coordinator_modular_injection(monkeypatch):
    """Coordinator branches to ComponentGenerator for modular-enabled config."""
    state = {
        "run_id": "test",
        "agent_specs": [{"agent_id": "ag_1", "task": "t1", "output_type": "modular"}],
        "dep_graph": {}
    }

    config = {}

    monkeypatch.setattr("daedalus.coordinator.update_run_status", AsyncMock())
    monkeypatch.setattr("daedalus.coordinator.is_frozen", lambda *args: False)
    monkeypatch.setattr("daedalus.coordinator.freeze_agent", lambda *args: None)
    monkeypatch.setattr("daedalus.major_agent.MajorAgent", MagicMock())
    monkeypatch.setattr("daedalus.component_generator.ComponentGenerator", MagicMock())
    monkeypatch.setattr("daedalus.merger.detect_and_resolve_all", AsyncMock(return_value=([], {})))
    monkeypatch.setattr("daedalus.aggregator.aggregate", lambda r, s, c: s)
    monkeypatch.setattr("daedalus.evaluator.evaluate_run", lambda r, s, c: s)
    monkeypatch.setattr("daedalus.repair.repair_if_needed", lambda r, s, c: (False, s))

    from daedalus.coordinator import GlobalCoordinator
    coord = GlobalCoordinator(state, config)

    with patch("daedalus.component_generator.ComponentGenerator") as MockCG:
        with patch("daedalus.major_agent.MajorAgent") as MockMA:
            # We explicitly define the run mock for MajorAgent to avoid un-awaitable TypeErrors in case of failure fallback
            MockMA.return_value.run = AsyncMock(return_value={"status": "complete", "quality_score": 0.95})

            mock_cg_instance = MockCG.return_value
            mock_cg_instance.generate_module = AsyncMock(return_value={"status": "complete", "quality_score": 0.95})

            await coord.run()

            assert MockCG.called, "ComponentGenerator should be instantiated instead of MajorAgent"
            assert mock_cg_instance.generate_module.called, "generate_module should be invoked"
            assert not MockMA.called, "MajorAgent must be bypassed entirely"


@pytest.mark.asyncio
async def test_coordinator_code_output_type_uses_major_agent(monkeypatch):
    """output_type='code' must route to MajorAgent, NOT ComponentGenerator."""
    state = {
        "run_id": "test",
        "agent_specs": [{"agent_id": "ag_1", "task": "t1", "output_type": "code"}],
        "dep_graph": {}
    }

    config = {}

    monkeypatch.setattr("daedalus.coordinator.update_run_status", AsyncMock())
    monkeypatch.setattr("daedalus.coordinator.is_frozen", lambda *args: False)
    monkeypatch.setattr("daedalus.coordinator.freeze_agent", lambda *args: None)
    monkeypatch.setattr("daedalus.major_agent.MajorAgent", MagicMock())
    monkeypatch.setattr("daedalus.component_generator.ComponentGenerator", MagicMock())
    monkeypatch.setattr("daedalus.merger.detect_and_resolve_all", AsyncMock(return_value=([], {})))
    monkeypatch.setattr("daedalus.aggregator.aggregate", lambda r, s, c: s)
    monkeypatch.setattr("daedalus.evaluator.evaluate_run", lambda r, s, c: s)
    monkeypatch.setattr("daedalus.repair.repair_if_needed", lambda r, s, c: (False, s))

    from daedalus.coordinator import GlobalCoordinator
    coord = GlobalCoordinator(state, config)

    with patch("daedalus.component_generator.ComponentGenerator") as MockCG:
        with patch("daedalus.major_agent.MajorAgent") as MockMA:
            MockMA.return_value.run = AsyncMock(return_value={"status": "complete", "quality_score": 0.9})

            await coord.run()

            assert MockMA.called, "MajorAgent should be used for output_type='code'"
            assert not MockCG.called, "ComponentGenerator must NOT be used for output_type='code'"