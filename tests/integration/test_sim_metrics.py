import pytest

from simpy_cobot.metrics import compute_metrics
from simpy_cobot.models import (
    Entity,
    RobotConfig,
    ScenarioConfig,
    Task,
    distance,
)
from simpy_cobot.sim import run_simulation


def test_known_geometry_throughput():
    """Two shelves 10 apart, speed=1, pick=2, place=2, 20 components.
    Trip 1: 0 (start=source) + pick(2) + travel(10) + place(2) = 14
    Trips 2-20: return(10) + pick(2) + travel(10) + place(2) = 24 each
    Total = 14 + 19*24 = 14 + 456 = 470
    Throughput = 20/470 ≈ 0.04255
    """
    config = ScenarioConfig(
        name="known_geometry",
        floor_width=20.0,
        floor_height=10.0,
        entities=[
            Entity("a", "shelf", (0.0, 0.0), capacity=20),
            Entity("b", "shelf", (10.0, 0.0), capacity=0),
        ],
        robots=[RobotConfig("r1", 1.0, 2.0, 2.0, (0.0, 0.0))],
        tasks=[Task("move_components", "a", "b", 20, "r1")],
    )
    log = run_simulation(config)
    m = compute_metrics(log, config)

    expected_total = 14.0 + 19 * 24.0  # 470
    assert m.total_time == pytest.approx(expected_total, rel=0.01)
    assert m.throughput == pytest.approx(20.0 / expected_total, rel=0.01)
    assert m.components_moved == 20

    rm = m.robot_metrics["r1"]
    assert 0.0 <= rm.utilization <= 1.0


def test_closer_shelves_higher_throughput():
    """Shelves 5 apart should have higher throughput than 10 apart."""
    far = ScenarioConfig(
        name="far",
        floor_width=20.0,
        floor_height=10.0,
        entities=[
            Entity("a", "shelf", (0.0, 0.0), capacity=10),
            Entity("b", "shelf", (10.0, 0.0), capacity=0),
        ],
        robots=[RobotConfig("r1", 1.0, 1.0, 1.0, (0.0, 0.0))],
        tasks=[Task("move_components", "a", "b", 10, "r1")],
    )
    close = ScenarioConfig(
        name="close",
        floor_width=20.0,
        floor_height=10.0,
        entities=[
            Entity("a", "shelf", (0.0, 0.0), capacity=10),
            Entity("b", "shelf", (5.0, 0.0), capacity=0),
        ],
        robots=[RobotConfig("r1", 1.0, 1.0, 1.0, (0.0, 0.0))],
        tasks=[Task("move_components", "a", "b", 10, "r1")],
    )
    log_far = run_simulation(far)
    log_close = run_simulation(close)
    m_far = compute_metrics(log_far, far)
    m_close = compute_metrics(log_close, close)

    assert m_close.throughput > m_far.throughput
    assert m_close.total_time < m_far.total_time
