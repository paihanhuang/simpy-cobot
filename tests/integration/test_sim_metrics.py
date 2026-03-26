import pytest

from simpy_cobot.metrics import compute_metrics
from simpy_cobot.models import (
    Entity,
    RobotConfig,
    ScenarioConfig,
    Task,
    effective_distance,
)
from simpy_cobot.sim import run_simulation


def test_known_geometry_throughput():
    """Point-robot backward compat: no dimensions, same results as before."""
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

    # Trip1: 0+2+10+2=14, Trips2-20: 10+2+10+2=24 each → 14 + 19*24 = 470
    assert m.total_time == pytest.approx(470.0, rel=0.01)
    assert m.throughput == pytest.approx(20.0 / 470.0, rel=0.01)
    assert m.components_moved == 20

    rm = m.robot_metrics["r1"]
    assert 0.0 <= rm.utilization <= 1.0


def test_closer_shelves_higher_throughput():
    far = ScenarioConfig(
        name="far", floor_width=20.0, floor_height=10.0,
        entities=[
            Entity("a", "shelf", (0.0, 0.0), capacity=10),
            Entity("b", "shelf", (10.0, 0.0), capacity=0),
        ],
        robots=[RobotConfig("r1", 1.0, 1.0, 1.0, (0.0, 0.0))],
        tasks=[Task("move_components", "a", "b", 10, "r1")],
    )
    close = ScenarioConfig(
        name="close", floor_width=20.0, floor_height=10.0,
        entities=[
            Entity("a", "shelf", (0.0, 0.0), capacity=10),
            Entity("b", "shelf", (5.0, 0.0), capacity=0),
        ],
        robots=[RobotConfig("r1", 1.0, 1.0, 1.0, (0.0, 0.0))],
        tasks=[Task("move_components", "a", "b", 10, "r1")],
    )
    m_far = compute_metrics(run_simulation(far), far)
    m_close = compute_metrics(run_simulation(close), close)

    assert m_close.throughput > m_far.throughput


def test_known_geometry_with_dimensions():
    """With dimensions, effective distances are shorter → faster completion."""
    src = Entity("a", "shelf", (5.0, 5.0), capacity=5, width=2.0, height=1.0)
    dst = Entity("b", "shelf", (15.0, 5.0), capacity=0, width=2.0, height=1.0)
    robot = RobotConfig("r1", 1.0, 1.0, 1.0, (5.0, 3.0), width=0.5, height=0.5)

    config = ScenarioConfig(
        name="dims", floor_width=20.0, floor_height=10.0,
        entities=[src, dst], robots=[robot],
        tasks=[Task("move_components", "a", "b", 5, "r1")],
    )

    # First trip: free_space(5,3) → src(5,5): vertical, eff_dist = 2 - 0.5 - 0.25 = 1.25
    # src → dst: horizontal, eff_dist = 10 - 1.0 - 0.25 - 1.0 - 0.25 = 7.5
    # Trips 2-5: dst → src: horizontal, eff_dist = 7.5; src → dst: 7.5
    # Trip1: 1.25 + 1.0 + 7.5 + 1.0 = 10.75
    # Trips 2-5: 7.5 + 1.0 + 7.5 + 1.0 = 17.0 each
    # Total: 10.75 + 4*17.0 = 78.75
    log = run_simulation(config)
    m = compute_metrics(log, config)

    assert m.total_time == pytest.approx(78.75, rel=0.01)
    assert m.components_moved == 5

    # distance_traveled derived from travel_time * speed
    rm = m.robot_metrics["r1"]
    assert rm.distance_traveled == pytest.approx(rm.total_travel_time * robot.speed)


def test_backward_compat_no_dimensions():
    """Configs without dimensions produce same results as before (dims default to 0)."""
    config = ScenarioConfig(
        name="compat", floor_width=20.0, floor_height=10.0,
        entities=[
            Entity("a", "shelf", (0.0, 0.0), capacity=3),
            Entity("b", "shelf", (6.0, 0.0), capacity=0),
        ],
        robots=[RobotConfig("r1", 2.0, 1.0, 1.0, (0.0, 0.0))],
        tasks=[Task("move_components", "a", "b", 3, "r1")],
    )
    log = run_simulation(config)
    m = compute_metrics(log, config)

    # Trip1: 0+1+3+1=5, Trip2-3: 3+1+3+1=8 → total=5+2*8=21
    assert m.total_time == pytest.approx(21.0, rel=0.01)
