"""Acceptance tests: end-to-end scenario validation against requirements R1-R5."""

import pytest

from simpy_cobot.metrics import compute_metrics
from simpy_cobot.models import (
    Entity,
    RobotConfig,
    ScenarioConfig,
    Task,
    distance,
    load_config,
)
from simpy_cobot.sim import run_simulation


# R1: Ease of use — config-only layout changes produce valid, different results
def test_config_only_layout_change():
    """Two configs differing only in shelf position → both run, different metrics."""
    cfg_far = load_config("configs/two_shelves.json")
    cfg_close = load_config("configs/two_shelves_closer.json")

    log_far = run_simulation(cfg_far)
    log_close = run_simulation(cfg_close)

    m_far = compute_metrics(log_far, cfg_far)
    m_close = compute_metrics(log_close, cfg_close)

    # Both produce valid results
    assert m_far.components_moved == 20
    assert m_close.components_moved == 20

    # Different shelf positions → different metrics
    assert m_far.total_time != m_close.total_time
    assert m_far.throughput != m_close.throughput


# R2: Feasibility — baseline scenario completes with valid KPIs
def test_baseline_feasibility():
    config = load_config("configs/two_shelves.json")
    log = run_simulation(config)
    m = compute_metrics(log, config)

    assert m.throughput > 0
    assert m.components_moved == 20
    assert m.total_time > 0

    for rm in m.robot_metrics.values():
        assert 0.0 <= rm.utilization <= 1.0
        assert rm.trip_count > 0


# R3: Comparison — closer shelves → higher throughput
def test_closer_shelves_faster():
    cfg_far = load_config("configs/two_shelves.json")
    cfg_close = load_config("configs/two_shelves_closer.json")

    m_far = compute_metrics(run_simulation(cfg_far), cfg_far)
    m_close = compute_metrics(run_simulation(cfg_close), cfg_close)

    assert m_close.throughput > m_far.throughput


# R4: Reproducibility — same config + same seed = identical metrics
def test_reproducibility():
    config = load_config("configs/two_shelves.json")

    log1 = run_simulation(config)
    log2 = run_simulation(config)

    m1 = compute_metrics(log1, config)
    m2 = compute_metrics(log2, config)

    assert m1.total_time == m2.total_time
    assert m1.throughput == m2.throughput
    assert m1.components_moved == m2.components_moved

    for robot_name in m1.robot_metrics:
        r1 = m1.robot_metrics[robot_name]
        r2 = m2.robot_metrics[robot_name]
        assert r1.utilization == r2.utilization
        assert r1.total_travel_time == r2.total_travel_time
        assert r1.trip_count == r2.trip_count


# R5: Analytical correctness — total_time matches hand calculation
def test_analytical_total_time():
    """1 robot, 2 shelves at known distance, fixed times.
    Robot starts at source → first trip has 0 initial travel.
    Trip 1: 0 + pick + travel_to_dest + place
    Trips 2-n: return_travel + pick + travel_to_dest + place
    """
    config = ScenarioConfig(
        name="analytical",
        floor_width=20.0,
        floor_height=10.0,
        entities=[
            Entity("a", "shelf", (0.0, 0.0), capacity=5),
            Entity("b", "shelf", (6.0, 8.0), capacity=0),
        ],
        robots=[RobotConfig("r1", 2.0, 1.5, 1.0, (0.0, 0.0))],
        tasks=[Task("move_components", "a", "b", 5, "r1")],
    )

    d = distance((0.0, 0.0), (6.0, 8.0))  # 10.0
    travel_one_way = d / 2.0  # 5.0
    pick = 1.5
    place = 1.0

    trip_1 = 0 + pick + travel_one_way + place  # 0 + 1.5 + 5 + 1 = 7.5
    trip_n = travel_one_way + pick + travel_one_way + place  # 5 + 1.5 + 5 + 1 = 12.5
    expected = trip_1 + 4 * trip_n  # 7.5 + 50 = 57.5

    log = run_simulation(config)
    m = compute_metrics(log, config)

    assert m.total_time == pytest.approx(expected, rel=0.01)
    assert m.components_moved == 5


# R6: Dimensions — larger robot docks further, shorter effective travel → higher throughput
def test_larger_robot_shorter_travel():
    small = ScenarioConfig(
        name="small_robot", floor_width=20.0, floor_height=10.0,
        entities=[
            Entity("a", "shelf", (5.0, 5.0), capacity=10, width=2.0, height=1.0),
            Entity("b", "shelf", (15.0, 5.0), capacity=0, width=2.0, height=1.0),
        ],
        robots=[RobotConfig("r1", 1.0, 1.0, 1.0, (5.0, 3.0), width=0.5, height=0.5)],
        tasks=[Task("move_components", "a", "b", 10, "r1")],
    )
    large = ScenarioConfig(
        name="large_robot", floor_width=20.0, floor_height=10.0,
        entities=[
            Entity("a", "shelf", (5.0, 5.0), capacity=10, width=2.0, height=1.0),
            Entity("b", "shelf", (15.0, 5.0), capacity=0, width=2.0, height=1.0),
        ],
        robots=[RobotConfig("r1", 1.0, 1.0, 1.0, (5.0, 3.0), width=1.5, height=1.5)],
        tasks=[Task("move_components", "a", "b", 10, "r1")],
    )

    m_small = compute_metrics(run_simulation(small), small)
    m_large = compute_metrics(run_simulation(large), large)

    assert m_large.throughput > m_small.throughput
    assert m_large.total_time < m_small.total_time
