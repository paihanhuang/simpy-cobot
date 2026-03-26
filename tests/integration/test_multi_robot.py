import pytest

from simpy_cobot.metrics import compute_metrics
from simpy_cobot.models import (
    Entity,
    RobotConfig,
    ScenarioConfig,
    Task,
    load_config,
)
from simpy_cobot.sim import run_simulation


def _one_robot_config(count=20):
    return ScenarioConfig(
        name="one_robot", floor_width=20.0, floor_height=10.0,
        entities=[
            Entity("a", "shelf", (5.0, 5.0), capacity=count),
            Entity("b", "shelf", (15.0, 5.0), capacity=0),
        ],
        robots=[RobotConfig("r1", 1.0, 0.0, 0.0, (5.0, 3.0))],
        tasks=[Task("move_components", "a", "b", count, "r1")],
    )


def _two_robot_config(count=20):
    half = count // 2
    return ScenarioConfig(
        name="two_robots", floor_width=20.0, floor_height=10.0,
        entities=[
            Entity("a", "shelf", (5.0, 5.0), capacity=count),
            Entity("b", "shelf", (15.0, 5.0), capacity=0),
        ],
        robots=[
            RobotConfig("r1", 1.0, 0.0, 0.0, (5.0, 3.0)),
            RobotConfig("r2", 1.0, 0.0, 0.0, (5.0, 7.0)),
        ],
        tasks=[
            Task("move_components", "a", "b", half, "r1"),
            Task("move_components", "a", "b", count - half, "r2"),
        ],
    )


def test_two_robots_faster():
    """Two robots on same route → strictly less total time than one robot."""
    m1 = compute_metrics(run_simulation(_one_robot_config()), _one_robot_config())
    m2 = compute_metrics(run_simulation(_two_robot_config()), _two_robot_config())
    assert m2.total_time < m1.total_time


def test_multi_robot_metrics():
    """Both robots have metrics in output."""
    cfg = _two_robot_config()
    m = compute_metrics(run_simulation(cfg), cfg)
    assert "r1" in m.robot_metrics
    assert "r2" in m.robot_metrics
    assert m.components_moved == 20
    assert m.robot_metrics["r1"].trip_count == 10
    assert m.robot_metrics["r2"].trip_count == 10


def test_multi_robot_throughput():
    """Two robots → throughput > 1.5x single robot (travel-dominated, pick=0 place=0)."""
    m1 = compute_metrics(run_simulation(_one_robot_config()), _one_robot_config())
    m2 = compute_metrics(run_simulation(_two_robot_config()), _two_robot_config())
    assert m2.throughput > m1.throughput * 1.5


def test_multi_robot_cli():
    """Multi-robot config loads and runs via load_config."""
    cfg = load_config("configs/two_robots.json")
    assert len(cfg.robots) == 2
    assert len(cfg.tasks) == 2
    log = run_simulation(cfg)
    m = compute_metrics(log, cfg)
    assert m.components_moved == 20


def test_capacity_validation_multi_task():
    """Two tasks exceeding source capacity → rejected."""
    with pytest.raises(ValueError, match="demand 25.*capacity 20"):
        ScenarioConfig(
            name="over", floor_width=20.0, floor_height=10.0,
            entities=[
                Entity("a", "shelf", (5.0, 5.0), capacity=20),
                Entity("b", "shelf", (15.0, 5.0), capacity=0),
            ],
            robots=[
                RobotConfig("r1", 1.0, 0.0, 0.0, (5.0, 3.0)),
                RobotConfig("r2", 1.0, 0.0, 0.0, (5.0, 7.0)),
            ],
            tasks=[
                Task("move_components", "a", "b", 15, "r1"),
                Task("move_components", "a", "b", 10, "r2"),
            ],
        )
