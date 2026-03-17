import pytest

from simpy_cobot.models import (
    Entity,
    Event,
    RobotConfig,
    ScenarioConfig,
    Task,
    distance,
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
):
    cap = capacity if capacity is not None else count
    entities = [
        Entity("shelf_a", "shelf", shelf_a_pos, capacity=cap),
        Entity("shelf_b", "shelf", shelf_b_pos, capacity=0),
    ]
    robots = [RobotConfig("robot_1", speed, pick_time, place_time, robot_start)]
    if tasks is None:
        tasks = [Task("move_components", "shelf_a", "shelf_b", count, "robot_1")]
    return ScenarioConfig(
        name="test",
        floor_width=20.0,
        floor_height=10.0,
        entities=entities,
        robots=robots,
        tasks=tasks,
    )


def test_single_trip_timestamps():
    """1 component, robot starts at source (0,0), dest at (10,0), speed=1."""
    config = _make_scenario(count=1, speed=1.0, pick_time=2.0, place_time=2.0)
    log = run_simulation(config)

    # Robot starts at (0,0), source at (0,0) → 0 travel to source
    # depart(0) → arrive(0) → pick(0) → +pick_time → depart(2) → +10/1 → arrive(12) → place(12) → +place_time → 14
    types = [e.event_type for e in log]
    assert types == ["depart", "arrive", "pick", "depart", "arrive", "place"]

    assert log[0].timestamp == pytest.approx(0.0)   # depart to source (zero distance)
    assert log[1].timestamp == pytest.approx(0.0)   # arrive at source (instant)
    assert log[2].timestamp == pytest.approx(0.0)   # pick event logged
    assert log[3].timestamp == pytest.approx(2.0)   # depart to dest (after pick_time=2)
    assert log[4].timestamp == pytest.approx(12.0)  # arrive at dest (10/1 = 10)
    assert log[5].timestamp == pytest.approx(12.0)  # place event logged


def test_single_trip_total_time():
    """Total sim time = 0 (start=source) + pick + travel_to_dest + place."""
    config = _make_scenario(count=1, speed=2.0, pick_time=1.0, place_time=1.5)
    log = run_simulation(config)
    d = distance((0.0, 0.0), (10.0, 0.0))  # 10.0
    # Robot starts at source → 0 travel + pick(1) + travel(10/2=5) + place(1.5) = 7.5
    expected_total = 0 + 1.0 + d / 2.0 + 1.5  # 7.5
    last_place = [e for e in log if e.event_type == "place"][-1]
    assert last_place.timestamp + 1.5 == pytest.approx(expected_total)


def test_multiple_components_sequential():
    """n components: first trip from start, subsequent from dest back to source."""
    config = _make_scenario(count=3, speed=1.0, pick_time=1.0, place_time=1.0)
    log = run_simulation(config)

    d = 10.0  # distance between shelves
    # Trip 1: start at source (0,0) → source is at (0,0), distance=0 → pick(1) → travel(10) → place(1) = 12
    # Trip 2: at dest (10,0) → source (0,0), distance=10 → pick(1) → travel(10) → place(1) = 22
    # Trip 3: at dest (10,0) → source (0,0), distance=10 → pick(1) → travel(10) → place(1) = 22
    # Total = 0 + 1 + 10 + 1 + 10 + 1 + 10 + 1 + 10 + 1 + 10 + 1 = 12 + 22 + 22 = 56

    place_events = [e for e in log if e.event_type == "place"]
    assert len(place_events) == 3
    # Last place + place_time = total
    assert place_events[-1].timestamp + 1.0 == pytest.approx(56.0)


def test_zero_distance():
    """Source and dest at same position → travel time is 0."""
    config = _make_scenario(
        shelf_a_pos=(5.0, 5.0),
        shelf_b_pos=(5.0, 5.0),
        robot_start=(5.0, 5.0),
        speed=1.0,
        pick_time=3.0,
        place_time=2.0,
        count=4,
    )
    log = run_simulation(config)

    # Each trip: 0 travel + pick(3) + 0 travel + place(2) = 5 per component
    place_events = [e for e in log if e.event_type == "place"]
    assert len(place_events) == 4
    assert place_events[-1].timestamp + 2.0 == pytest.approx(20.0)

    # No travel time at all
    depart_arrive_pairs = [(log[i], log[i + 1]) for i in range(0, len(log), 1)
                           if i + 1 < len(log) and log[i].event_type == "depart" and log[i + 1].event_type == "arrive"]
    for depart, arrive in depart_arrive_pairs:
        assert arrive.timestamp == pytest.approx(depart.timestamp)


def test_asymmetric_first_trip():
    """Robot starts at (0,0), source at (3,0), dest at (10,0)."""
    config = _make_scenario(
        shelf_a_pos=(3.0, 0.0),
        shelf_b_pos=(10.0, 0.0),
        robot_start=(0.0, 0.0),
        speed=1.0,
        pick_time=1.0,
        place_time=1.0,
        count=2,
        capacity=2,
    )
    log = run_simulation(config)

    # Trip 1: start(0,0) → source(3,0)=3 + pick(1) + source(3,0)→dest(10,0)=7 + place(1) = 12
    # Trip 2: dest(10,0) → source(3,0)=7 + pick(1) + source(3,0)→dest(10,0)=7 + place(1) = 16
    # Total = 12 + 16 = 28
    place_events = [e for e in log if e.event_type == "place"]
    assert len(place_events) == 2
    assert place_events[0].timestamp + 1.0 == pytest.approx(12.0)
    assert place_events[1].timestamp + 1.0 == pytest.approx(28.0)


def test_empty_tasks():
    """No tasks → empty log, no error."""
    config = _make_scenario(count=0, tasks=[])
    log = run_simulation(config)
    assert log == []


def test_seeded_identical():
    """Same config produces identical logs."""
    config = _make_scenario(count=5, capacity=5)
    log1 = run_simulation(config)
    log2 = run_simulation(config)
    assert len(log1) == len(log2)
    for e1, e2 in zip(log1, log2):
        assert e1.timestamp == e2.timestamp
        assert e1.event_type == e2.event_type
        assert e1.robot_name == e2.robot_name
        assert e1.entity_name == e2.entity_name
        assert e1.component_id == e2.component_id
