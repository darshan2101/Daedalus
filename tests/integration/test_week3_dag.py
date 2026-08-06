"""
PHASE GATE — Week 3-4
Must pass before starting Week 5-6 implementation.
Uses mock KimiFlow pipeline — no real LLM calls.
"""
import pytest
import asyncio
from unittest.mock import patch, AsyncMock, MagicMock

from daedalus.coordinator import GlobalCoordinator


class TestWeek3DAGGate:

    @pytest.mark.asyncio
    async def test_topological_sort_produces_correct_waves(self):
        # Arrange: create a simple DAG
        # Agent A -> B -> C (linear chain)
        # Expect three waves: [A], [B], [C]
        agent_specs = [
            {"agent_id": "ag_a", "task": "A", "output_type": "code", "threshold": 0.8, "dependencies": [], "depth": 0, "parent_id": None, "specialist": "coder", "language": "python"},
            {"agent_id": "ag_b", "task": "B", "output_type": "code", "threshold": 0.8, "dependencies": ["ag_a"], "depth": 0, "parent_id": None, "specialist": "coder", "language": "python"},
            {"agent_id": "ag_c", "task": "C", "output_type": "code", "threshold": 0.8, "dependencies": ["ag_b"], "depth": 0, "parent_id": None, "specialist": "coder", "language": "python"},
        ]
        dep_graph = {
            "ag_a": [],
            "ag_b": ["ag_a"],
            "ag_c": ["ag_b"],
        }
        run_state = {
            "agent_specs": agent_specs,
            "dep_graph": dep_graph,
            "run_id": "test_run_123",
        }
        config = {}  # not used in get_execution_waves

        coordinator = GlobalCoordinator(run_state, config)
        waves = coordinator.get_execution_waves()

        # Assert
        assert len(waves) == 3
        assert [a["agent_id"] for a in waves[0]] == ["ag_a"]
        assert [a["agent_id"] for a in waves[1]] == ["ag_b"]
        assert [a["agent_id"] for a in waves[2]] == ["ag_c"]

    @pytest.mark.asyncio
    async def test_frozen_agents_are_skipped(self):
        # Arrange: create a simple DAG with one agent
        agent_specs = [
            {"agent_id": "ag_frozen", "task": "Frozen task", "output_type": "code", "threshold": 0.8, "dependencies": [], "depth": 0, "parent_id": None, "specialist": "coder", "language": "python"},
        ]
        dep_graph = {
            "ag_frozen": [],
        }
        run_state = {
                    "agent_specs": agent_specs,
                    "dep_graph": dep_graph,
                    "run_id": "test_run_frozen",
                }
        config = {}  # not used in get_execution_waves

        coordinator = GlobalCoordinator(run_state, config)

        # Mock is_frozen to return True for our agent
        with (patch('daedalus.coordinator.is_frozen', return_value=True) as mock_is_frozen,
              patch('daedalus.coordinator.update_run_status', new_callable=AsyncMock) as mock_update,
              patch('daedalus.major_agent.MajorAgent') as mock_major_agent,
              patch('daedalus.component_generator.ComponentGenerator') as mock_component_generator,
              patch('daedalus.evaluator.evaluate_run') as mock_evaluate,
              patch('daedalus.merger.detect_and_resolve_all', return_value=([], {}))):  # Mock the merger to avoid DB calls

            # Configure the MajorAgent mock to return an instance with an async run method
            mock_major_instance = AsyncMock()
            mock_major_instance.run = AsyncMock(return_value={"status": "done", "quality_score": 0.9})
            mock_major_agent.return_value = mock_major_instance

            # Configure ComponentGenerator mock similarly (though not called)
            mock_generator_instance = AsyncMock()
            mock_generator_instance.generate_module = AsyncMock(return_value={"status": "done", "quality_score": 0.9})
            mock_component_generator.return_value = mock_generator_instance

            # Mock evaluate_run to return a state with high system_score (so no repair loop)
            mock_evaluate.return_value = {"system_score": 0.9}

            # Act
            await coordinator.run()

            # Assert
            # Check that is_frozen was called at least once (may be called multiple times due to repair loops)
            assert mock_is_frozen.call_count >= 1
            # Since the agent is frozen, we expect that neither MajorAgent nor ComponentGenerator was instantiated
            mock_major_agent.assert_not_called()
            mock_component_generator.assert_not_called()

    @pytest.mark.asyncio
    async def test_parallel_agents_run_concurrently(self):
        # Arrange: create a simple DAG with three independent agents
        agent_specs = [
            {"agent_id": "ag_a", "task": "A", "output_type": "code", "threshold": 0.8, "dependencies": [], "depth": 0, "parent_id": None, "specialist": "coder", "language": "python"},
            {"agent_id": "ag_b", "task": "B", "output_type": "code", "threshold": 0.8, "dependencies": [], "depth": 0, "parent_id": None, "specialist": "coder", "language": "python"},
            {"agent_id": "ag_c", "task": "C", "output_type": "code", "threshold": 0.8, "dependencies": [], "depth": 0, "parent_id": None, "specialist": "coder", "language": "python"},
        ]
        dep_graph = {
            "ag_a": [],
            "ag_b": [],
            "ag_c": [],
        }
        run_state = {
            "agent_specs": agent_specs,
            "dep_graph": dep_graph,
            "run_id": "test_run_parallel",
        }
        config = {
            "runtime": {
                "max_parallel_major": 2,  # allow at most 2 concurrent agents
                "wave_delay_seconds": 0,
            }
        }

        coordinator = GlobalCoordinator(run_state, config)
        waves = coordinator.get_execution_waves()
        # Expect a single wave with all three agents
        assert len(waves) == 1
        assert len(waves[0]) == 3
        agent_ids = {a["agent_id"] for a in waves[0]}
        assert agent_ids == {"ag_a", "ag_b", "ag_c"}

        # Mock the agent execution to track start times
        start_times = {}
        end_times = {}
        lock = asyncio.Lock()

        async def mock_major_run(agent_id):
            async with lock:
                start_times[agent_id] = asyncio.get_event_loop().time()
            # Simulate some work with a small delay
            await asyncio.sleep(0.1)
            async with lock:
                end_times[agent_id] = asyncio.get_event_loop().time()
            return {"status": "done", "quality_score": 0.9}

        with (patch('daedalus.coordinator.is_frozen', return_value=False),
              patch('daedalus.coordinator.update_run_status', new_callable=AsyncMock),
              patch('daedalus.major_agent.MajorAgent') as mock_major_agent,
              patch('daedalus.component_generator.ComponentGenerator'),
              patch('daedalus.evaluator.evaluate_run', return_value={"system_score": 0.9}),
              patch('daedalus.merger.detect_and_resolve_all', return_value=([], {}))):  # Mock the merger to avoid DB calls

            # Configure MajorAgent to use our mock run method
            def mock_major_agent_constructor(agent, config, state):
                mock = AsyncMock()
                mock.run = lambda: mock_major_run(agent["agent_id"])
                return mock
            mock_major_agent.side_effect = mock_major_agent_constructor

            # Act
            await coordinator.run()

            # Assert: with max_parallel=2, we expect that not all three started at exactly the same time
            # but at least two should have overlapping execution.
            # We'll check that the second agent starts before the first finishes.
            starts = list(start_times.values())
            ends = list(end_times.values())
            sorted_starts = sorted(starts)
            sorted_ends = sorted(ends)
            # The second agent should start before the first finishes if there is concurrency
            assert sorted_starts[1] < sorted_ends[0], f"Expected concurrency: starts={sorted_starts}, ends={sorted_ends}"

    @pytest.mark.asyncio
    async def test_checkpoint_written_after_agent_completes(self):
        # Arrange: simple DAG with one agent
        agent_specs = [
            {"agent_id": "ag_cp", "task": "Checkpoint", "output_type": "code", "threshold": 0.8, "dependencies": [], "depth": 0, "parent_id": None, "specialist": "coder", "language": "python"},
        ]
        dep_graph = {
            "ag_cp": [],
        }
        run_state = {
            "agent_specs": agent_specs,
            "dep_graph": dep_graph,
            "run_id": "test_run_checkpoint",
        }
        config = {}

        coordinator = GlobalCoordinator(run_state, config)

        with (patch('daedalus.coordinator.is_frozen', return_value=False),
              patch('daedalus.coordinator.update_run_status', new_callable=AsyncMock) as mock_update,
              patch('daedalus.major_agent.MajorAgent') as mock_major_agent,
              patch('daedalus.component_generator.ComponentGenerator'),
              patch('daedalus.evaluator.evaluate_run', return_value={"system_score": 0.9}),
              patch('daedalus.merger.detect_and_resolve_all', return_value=([], {}))):  # Mock the merger to avoid DB calls

            mock_major_instance = AsyncMock()
            mock_major_instance.run = AsyncMock(return_value={"status": "done", "quality_score": 0.9})
            mock_major_agent.return_value = mock_major_instance

            # Act
            await coordinator.run()

            # Assert: update_run_status should have been called at least twice
            assert mock_update.call_count >= 2

    @pytest.mark.skip(reason="SubAgent not yet implemented (Week 3-4)")
    @pytest.mark.asyncio
    async def test_kimiflow_bridge_does_not_block_event_loop(self):
        pass