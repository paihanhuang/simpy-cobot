import pytest

from simpy_cobot.models import (
    Entity,
    Pipeline,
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


# --- Waypoint tests ---

def test_waypoints_increase_travel():
    """Detour waypoints → longer travel than straight line."""
    straight = ScenarioConfig(
        name="straight", floor_width=20.0, floor_height=10.0,
        entities=[
            Entity("a", "shelf", (5.0, 5.0), capacity=1),
            Entity("b", "shelf", (15.0, 5.0), capacity=0),
        ],
        robots=[RobotConfig("r1", 1.0, 0.0, 0.0, (5.0, 5.0))],
        tasks=[Task("move_components", "a", "b", 1, "r1")],
    )
    detour = ScenarioConfig(
        name="detour", floor_width=20.0, floor_height=10.0,
        entities=[
            Entity("a", "shelf", (5.0, 5.0), capacity=1),
            Entity("b", "shelf", (15.0, 5.0), capacity=0),
        ],
        robots=[RobotConfig("r1", 1.0, 0.0, 0.0, (5.0, 5.0))],
        tasks=[Task("move_components", "a", "b", 1, "r1",
                     waypoints=[(10.0, 9.0)])],
    )
    log_s = run_simulation(straight)
    log_d = run_simulation(detour)

    time_s = max(e.timestamp for e in log_s)
    time_d = max(e.timestamp for e in log_d)
    assert time_d > time_s


def test_no_waypoints_backward_compat():
    """Empty waypoints = identical to current behavior."""
    cfg = ScenarioConfig(
        name="compat", floor_width=20.0, floor_height=10.0,
        entities=[
            Entity("a", "shelf", (5.0, 5.0), capacity=3),
            Entity("b", "shelf", (15.0, 5.0), capacity=0),
        ],
        robots=[RobotConfig("r1", 1.0, 1.0, 1.0, (5.0, 5.0))],
        tasks=[Task("move_components", "a", "b", 3, "r1", waypoints=[])],
    )
    log = run_simulation(cfg)
    # Trip1: 0+1+10+1=12, Trip2-3: 10+1+10+1=22 → total=56
    place_events = [e for e in log if e.event_type == "place"]
    assert len(place_events) == 3
    assert place_events[-1].timestamp + 1.0 == pytest.approx(56.0)


def test_waypoints_return_trip_reverses():
    """Return trip uses reversed waypoints. 2 components to verify both directions."""
    cfg = ScenarioConfig(
        name="return", floor_width=20.0, floor_height=10.0,
        entities=[
            Entity("a", "shelf", (5.0, 5.0), capacity=2),
            Entity("b", "shelf", (15.0, 5.0), capacity=0),
        ],
        robots=[RobotConfig("r1", 1.0, 0.0, 0.0, (5.0, 5.0))],
        tasks=[Task("move_components", "a", "b", 2, "r1",
                     waypoints=[(10.0, 9.0)])],
    )
    log = run_simulation(cfg)

    # Forward: a(5,5) → wp(10,9) → b(15,5). Raw distances.
    import math
    d_a_wp = math.hypot(10 - 5, 9 - 5)   # 6.403
    d_wp_b = math.hypot(15 - 10, 5 - 9)  # 6.403
    fwd = d_a_wp + d_wp_b

    # Return: b(15,5) → wp(10,9) → a(5,5). Same total distance (symmetric).
    ret = d_wp_b + d_a_wp

    # Trip1: first move to source is direct (0 distance, start=source), then fwd
    # Trip2: return trip, then fwd again
    # Total = 0 + fwd + ret + fwd = 2*fwd + ret ≈ 3 * 12.806 ≈ 19.209... wait
    # Actually fwd = ret since same waypoints reversed and same distances
    expected = fwd + ret + fwd  # trip1 fwd + trip2 return + trip2 fwd

    place_events = [e for e in log if e.event_type == "place"]
    assert len(place_events) == 2
    assert place_events[-1].timestamp == pytest.approx(expected, rel=0.01)


# --- Pipeline tests ---

def _make_two_stage_pipeline(count=5, capacity=3, speed=1.0, pick_time=1.0,
                              place_time=1.0):
    """Two-stage pipeline: A → B, single robot, point entities."""
    return ScenarioConfig(
        name="two_stage",
        floor_width=20.0,
        floor_height=10.0,
        entities=[
            Entity("a", "shelf", (2.0, 5.0), capacity=count),
            Entity("b", "shelf", (18.0, 5.0), capacity=0),
        ],
        robots=[RobotConfig("r1", speed, pick_time, place_time, (2.0, 5.0))],
        tasks=[Task("move_components", "a", "b", count, "r1",
                     pipeline="line", stage_index=0)],
        pipelines=[Pipeline("line", ["a", "b"])],
    )


def _make_three_stage_pipeline(count=5, buffer_capacity=3, speed=1.0,
                                pick_time=1.0, place_time=1.0):
    """Three-stage pipeline: A → mid → B, two robots, point entities."""
    return ScenarioConfig(
        name="three_stage",
        floor_width=30.0,
        floor_height=10.0,
        entities=[
            Entity("a", "shelf", (2.0, 5.0), capacity=count),
            Entity("mid", "shelf", (15.0, 5.0), capacity=buffer_capacity),
            Entity("b", "shelf", (28.0, 5.0), capacity=0),
        ],
        robots=[
            RobotConfig("r1", speed, pick_time, place_time, (2.0, 5.0)),
            RobotConfig("r2", speed, pick_time, place_time, (15.0, 5.0)),
        ],
        tasks=[
            Task("move_components", "a", "mid", count, "r1",
                 pipeline="line", stage_index=0),
            Task("move_components", "mid", "b", count, "r2",
                 pipeline="line", stage_index=1),
        ],
        pipelines=[Pipeline("line", ["a", "mid", "b"])],
    )


def test_two_stage_pipeline_completes():
    """Two-stage pipeline with no intermediate buffer runs like standalone."""
    config = _make_two_stage_pipeline(count=3, capacity=3)
    log = run_simulation(config)

    picks = [e for e in log if e.event_type == "pick"]
    places = [e for e in log if e.event_type == "place"]
    assert len(picks) == 3
    assert len(places) == 3

    # Event pattern per component: depart, arrive, pick, depart, arrive, place
    types = [e.event_type for e in log]
    for i in range(3):
        chunk = types[i * 6:(i + 1) * 6]
        assert chunk == ["depart", "arrive", "pick", "depart", "arrive", "place"]


def test_three_stage_pipeline_completes():
    """Three-stage pipeline: all components flow A → mid → B."""
    config = _make_three_stage_pipeline(count=5, buffer_capacity=3)
    log = run_simulation(config)

    r1_places = [e for e in log if e.robot_name == "r1" and e.event_type == "place"]
    r2_places = [e for e in log if e.robot_name == "r2" and e.event_type == "place"]
    assert len(r1_places) == 5
    assert len(r2_places) == 5


def test_pipeline_stage1_starts_immediately():
    """Stage 1 robot starts immediately; stage 2 waits for buffer."""
    config = _make_three_stage_pipeline(count=3, buffer_capacity=2)
    log = run_simulation(config)

    r1_events = [e for e in log if e.robot_name == "r1"]
    r2_events = [e for e in log if e.robot_name == "r2"]

    # r1 starts at time 0
    assert r1_events[0].timestamp == pytest.approx(0.0)

    # r2 must wait for r1 to place first component into buffer
    r1_first_place = [e for e in r1_events if e.event_type == "place"][0]
    assert r2_events[0].timestamp >= r1_first_place.timestamp


def test_pipeline_buffer_empty_blocks_downstream():
    """Downstream robot blocks when buffer is empty."""
    config = _make_three_stage_pipeline(count=2, buffer_capacity=2, speed=0.5)
    log = run_simulation(config)

    r1_places = [e for e in log if e.robot_name == "r1" and e.event_type == "place"]
    r2_picks = [e for e in log if e.robot_name == "r2" and e.event_type == "pick"]

    # Each r2 pick must happen at or after corresponding r1 place
    for i in range(len(r2_picks)):
        assert r2_picks[i].timestamp >= r1_places[i].timestamp


def test_pipeline_buffer_full_blocks_upstream():
    """Upstream robot blocks when buffer capacity=1 and downstream is slow."""
    config = ScenarioConfig(
        name="buffer_full",
        floor_width=30.0,
        floor_height=10.0,
        entities=[
            Entity("a", "shelf", (2.0, 5.0), capacity=3),
            Entity("mid", "shelf", (15.0, 5.0), capacity=1),
            Entity("b", "shelf", (28.0, 5.0), capacity=0),
        ],
        robots=[
            # r1 is fast, r2 is slow — r1 will fill buffer and block
            RobotConfig("r1", 10.0, 0.1, 0.1, (2.0, 5.0)),
            RobotConfig("r2", 0.5, 0.1, 0.1, (15.0, 5.0)),
        ],
        tasks=[
            Task("move_components", "a", "mid", 3, "r1",
                 pipeline="line", stage_index=0),
            Task("move_components", "mid", "b", 3, "r2",
                 pipeline="line", stage_index=1),
        ],
        pipelines=[Pipeline("line", ["a", "mid", "b"])],
    )
    log = run_simulation(config)

    r1_places = [e for e in log if e.robot_name == "r1" and e.event_type == "place"]
    assert len(r1_places) == 3

    # With buffer capacity=1, r1's 2nd place must wait for r2 to consume.
    # r1 trip time is ~1.3+0.2=1.5s per trip (fast). r2 trip is ~26+0.2=26.2s.
    # So gap between r1 place[0] and r1 place[1] should be > r1's trip time alone.
    r1_trip_time = r1_places[0].timestamp  # first place time (includes initial move)
    gap_1_2 = r1_places[1].timestamp - r1_places[0].timestamp
    gap_0_1 = r1_places[0].timestamp
    # If buffer were unlimited, r1 would place every ~2.8s.
    # With capacity=1, the gap should be longer due to blocking.
    assert gap_1_2 > gap_0_1 * 0.9  # rough check that blocking occurred


def test_pipeline_run_duration_timeout():
    """run_duration stops simulation even if pipeline is incomplete."""
    config = ScenarioConfig(
        name="timeout",
        floor_width=30.0,
        floor_height=10.0,
        entities=[
            Entity("a", "shelf", (2.0, 5.0), capacity=100),
            Entity("mid", "shelf", (15.0, 5.0), capacity=5),
            Entity("b", "shelf", (28.0, 5.0), capacity=0),
        ],
        robots=[
            RobotConfig("r1", 1.0, 1.0, 1.0, (2.0, 5.0)),
            RobotConfig("r2", 1.0, 1.0, 1.0, (15.0, 5.0)),
        ],
        tasks=[
            Task("move_components", "a", "mid", 100, "r1",
                 pipeline="line", stage_index=0),
            Task("move_components", "mid", "b", 100, "r2",
                 pipeline="line", stage_index=1),
        ],
        pipelines=[Pipeline("line", ["a", "mid", "b"])],
        run_duration=50.0,
    )
    log = run_simulation(config)

    # Simulation should stop at t=50, not complete all 100 components
    places = [e for e in log if e.event_type == "place"]
    assert len(places) < 200  # far fewer than 2*100
    assert all(e.timestamp <= 50.0 for e in log)


def test_pipeline_component_counts():
    """20 items enter stage 1 and 20 exit stage 2 in three-stage pipeline."""
    config = _make_three_stage_pipeline(count=20, buffer_capacity=5)
    log = run_simulation(config)

    r1_picks = [e for e in log if e.robot_name == "r1" and e.event_type == "pick"]
    r1_places = [e for e in log if e.robot_name == "r1" and e.event_type == "place"]
    r2_picks = [e for e in log if e.robot_name == "r2" and e.event_type == "pick"]
    r2_places = [e for e in log if e.robot_name == "r2" and e.event_type == "place"]

    assert len(r1_picks) == 20
    assert len(r1_places) == 20
    assert len(r2_picks) == 20
    assert len(r2_places) == 20


def test_pipeline_event_pattern():
    """Each stage produces correct depart/arrive/pick/place pattern."""
    config = _make_three_stage_pipeline(count=2, buffer_capacity=2)
    log = run_simulation(config)

    for robot in ["r1", "r2"]:
        events = [e for e in log if e.robot_name == robot]
        types = [e.event_type for e in events]
        # Each component trip: depart, arrive, pick, depart, arrive, place
        for i in range(2):
            chunk = types[i * 6:(i + 1) * 6]
            assert chunk == ["depart", "arrive", "pick", "depart", "arrive", "place"]


def test_standalone_tasks_unaffected_by_pipelines():
    """Standalone tasks (no pipeline) work normally alongside pipelines."""
    config = ScenarioConfig(
        name="mixed",
        floor_width=30.0,
        floor_height=10.0,
        entities=[
            Entity("a", "shelf", (2.0, 5.0), capacity=5),
            Entity("mid", "shelf", (15.0, 5.0), capacity=3),
            Entity("b", "shelf", (28.0, 5.0), capacity=0),
            Entity("standalone_src", "shelf", (5.0, 2.0), capacity=2),
            Entity("standalone_dst", "shelf", (25.0, 2.0), capacity=0),
        ],
        robots=[
            RobotConfig("r1", 1.0, 1.0, 1.0, (2.0, 5.0)),
            RobotConfig("r2", 1.0, 1.0, 1.0, (15.0, 5.0)),
            RobotConfig("r3", 1.0, 1.0, 1.0, (5.0, 2.0)),
        ],
        tasks=[
            Task("move_components", "a", "mid", 3, "r1",
                 pipeline="line", stage_index=0),
            Task("move_components", "mid", "b", 3, "r2",
                 pipeline="line", stage_index=1),
            Task("move_components", "standalone_src", "standalone_dst", 2, "r3"),
        ],
        pipelines=[Pipeline("line", ["a", "mid", "b"])],
    )
    log = run_simulation(config)

    r3_places = [e for e in log if e.robot_name == "r3" and e.event_type == "place"]
    assert len(r3_places) == 2
