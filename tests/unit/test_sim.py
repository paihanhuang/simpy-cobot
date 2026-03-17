import pytest

from simpy_cobot.models import (
    Entity,
    RobotConfig,
    ScenarioConfig,
    Task,
)
from simpy_cobot.sim import run_simulation


def _make_scenario(
    shelf_a_pos=(0.0, 0.0),
    shelf_b_pos=(10.0, 0.0),
    robot_start=(0.0, 0.0),
    speed=1.0,
    pick_time=2.0,
    place_time=2.0,
    count=1,
    capacity=None,
    tasks=None,
    shelf_w=0.0,
    shelf_h=0.0,
    robot_w=0.0,
    robot_h=0.0,
):
    cap = capacity if capacity is not None else max(count, 1)
    entities = [
        Entity("shelf_a", "shelf", shelf_a_pos, capacity=cap, width=shelf_w, height=shelf_h),
        Entity("shelf_b", "shelf", shelf_b_pos, capacity=0, width=shelf_w, height=shelf_h),
    ]
    robots = [RobotConfig("robot_1", speed, pick_time, place_time, robot_start,
                          width=robot_w, height=robot_h)]
    if tasks is None:
        if count > 0:
            tasks = [Task("move_components", "shelf_a", "shelf_b", count, "robot_1")]
        else:
            tasks = []
    return ScenarioConfig(
        name="test",
        floor_width=20.0,
        floor_height=10.0,
        entities=entities,
        robots=robots,
        tasks=tasks,
    )


# --- Point-robot tests (backward compat, all dims=0) ---

def test_single_trip_timestamps():
    """1 component, robot starts at source (0,0), dest at (10,0), speed=1, no dimensions."""
    config = _make_scenario(count=1, speed=1.0, pick_time=2.0, place_time=2.0)
    log = run_simulation(config)

    types = [e.event_type for e in log]
    assert types == ["depart", "arrive", "pick", "depart", "arrive", "place"]

    assert log[0].timestamp == pytest.approx(0.0)
    assert log[1].timestamp == pytest.approx(0.0)   # zero dist (start=source)
    assert log[2].timestamp == pytest.approx(0.0)   # pick logged
    assert log[3].timestamp == pytest.approx(2.0)   # depart after pick_time
    assert log[4].timestamp == pytest.approx(12.0)  # arrive after 10/1
    assert log[5].timestamp == pytest.approx(12.0)  # place logged


def test_single_trip_total_time():
    config = _make_scenario(count=1, speed=2.0, pick_time=1.0, place_time=1.5)
    log = run_simulation(config)
    # 0 travel to source + pick(1) + 10/2 travel + place(1.5) = 7.5
    last_place = [e for e in log if e.event_type == "place"][-1]
    assert last_place.timestamp + 1.5 == pytest.approx(7.5)


def test_multiple_components_sequential():
    config = _make_scenario(count=3, speed=1.0, pick_time=1.0, place_time=1.0, capacity=3)
    log = run_simulation(config)
    # Trip1: 0+1+10+1=12, Trip2: 10+1+10+1=22, Trip3: 22 → total=56
    place_events = [e for e in log if e.event_type == "place"]
    assert len(place_events) == 3
    assert place_events[-1].timestamp + 1.0 == pytest.approx(56.0)


def test_zero_distance():
    config = _make_scenario(
        shelf_a_pos=(5.0, 5.0), shelf_b_pos=(5.0, 5.0), robot_start=(5.0, 5.0),
        speed=1.0, pick_time=3.0, place_time=2.0, count=4, capacity=4,
    )
    log = run_simulation(config)
    place_events = [e for e in log if e.event_type == "place"]
    assert len(place_events) == 4
    assert place_events[-1].timestamp + 2.0 == pytest.approx(20.0)


def test_asymmetric_first_trip():
    config = _make_scenario(
        shelf_a_pos=(3.0, 0.0), shelf_b_pos=(10.0, 0.0), robot_start=(0.0, 0.0),
        speed=1.0, pick_time=1.0, place_time=1.0, count=2, capacity=2,
    )
    log = run_simulation(config)
    # Trip1: 3+1+7+1=12, Trip2: 7+1+7+1=16 → total=28
    place_events = [e for e in log if e.event_type == "place"]
    assert place_events[0].timestamp + 1.0 == pytest.approx(12.0)
    assert place_events[1].timestamp + 1.0 == pytest.approx(28.0)


def test_empty_tasks():
    config = _make_scenario(count=0, tasks=[])
    log = run_simulation(config)
    assert log == []


def test_seeded_identical():
    config = _make_scenario(count=5, capacity=5)
    log1 = run_simulation(config)
    log2 = run_simulation(config)
    assert len(log1) == len(log2)
    for e1, e2 in zip(log1, log2):
        assert e1.timestamp == e2.timestamp
        assert e1.event_type == e2.event_type


# --- Dimension-aware tests ---

def test_dimensions_reduce_travel():
    """With dimensions, effective travel < center-to-center → shorter total time."""
    cfg_point = _make_scenario(
        shelf_a_pos=(5.0, 5.0), shelf_b_pos=(15.0, 5.0), robot_start=(5.0, 5.0),
        count=1, speed=1.0, pick_time=1.0, place_time=1.0,
    )
    cfg_dims = _make_scenario(
        shelf_a_pos=(5.0, 5.0), shelf_b_pos=(15.0, 5.0), robot_start=(5.0, 3.0),
        count=1, speed=1.0, pick_time=1.0, place_time=1.0,
        shelf_w=2.0, shelf_h=1.0, robot_w=0.5, robot_h=0.5,
    )
    log_point = run_simulation(cfg_point)
    log_dims = run_simulation(cfg_dims)

    point_place = [e for e in log_point if e.event_type == "place"][-1]
    dims_place = [e for e in log_dims if e.event_type == "place"][-1]

    point_total = point_place.timestamp + 1.0
    dims_total = dims_place.timestamp + 1.0
    assert dims_total < point_total


def test_first_trip_free_space_vs_entity():
    """First trip (free space) subtracts less than subsequent trips (from entity)."""
    config = _make_scenario(
        shelf_a_pos=(5.0, 5.0), shelf_b_pos=(15.0, 5.0),
        robot_start=(5.0, 3.0),  # below shelf_a, not overlapping
        speed=1.0, pick_time=0.0, place_time=0.0,
        count=2, capacity=2,
        shelf_w=2.0, shelf_h=1.0, robot_w=0.5, robot_h=0.5,
    )
    log = run_simulation(config)

    # Collect arrive times to measure travel durations
    depart_times = [e.timestamp for e in log if e.event_type == "depart"]
    arrive_times = [e.timestamp for e in log if e.event_type == "arrive"]

    # First move: free space (5,3) → shelf_a (5,5), dist=2, vertical
    # free-space: effective = 2 - shelf_h/2 - robot_h/2 = 2 - 0.5 - 0.25 = 1.25
    first_travel = arrive_times[0] - depart_times[0]
    assert first_travel == pytest.approx(1.25)


def test_larger_robot_shorter_travel():
    """Larger robot docks further from center → shorter effective travel."""
    cfg_small = _make_scenario(
        shelf_a_pos=(5.0, 5.0), shelf_b_pos=(15.0, 5.0), robot_start=(5.0, 3.0),
        count=1, speed=1.0, pick_time=0.0, place_time=0.0,
        shelf_w=2.0, shelf_h=1.0, robot_w=0.5, robot_h=0.5,
    )
    cfg_large = _make_scenario(
        shelf_a_pos=(5.0, 5.0), shelf_b_pos=(15.0, 5.0), robot_start=(5.0, 2.0),
        count=1, speed=1.0, pick_time=0.0, place_time=0.0,
        shelf_w=2.0, shelf_h=1.0, robot_w=2.0, robot_h=2.0,
    )
    log_small = run_simulation(cfg_small)
    log_large = run_simulation(cfg_large)

    # Total travel time (sum of depart→arrive deltas)
    def total_travel(log):
        t = 0.0
        for i in range(len(log)):
            if log[i].event_type == "depart" and i + 1 < len(log) and log[i + 1].event_type == "arrive":
                t += log[i + 1].timestamp - log[i].timestamp
        return t

    assert total_travel(log_large) < total_travel(log_small)
