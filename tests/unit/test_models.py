import json
import math
import os
import tempfile

import pytest

from simpy_cobot.models import (
    Entity,
    Event,
    Pipeline,
    RobotConfig,
    ScenarioConfig,
    Task,
    depart_distance,
    distance,
    effective_distance,
    load_config,
    waypoint_path_distance,
)

# --- distance ---

def test_distance_known_pair():
    assert distance((0.0, 0.0), (3.0, 4.0)) == 5.0


def test_distance_zero():
    assert distance((5.0, 5.0), (5.0, 5.0)) == 0.0


def test_distance_diagonal():
    d = distance((0.0, 0.0), (1.0, 1.0))
    assert d == pytest.approx(math.sqrt(2))


def test_distance_horizontal():
    assert distance((0.0, 0.0), (10.0, 0.0)) == 10.0


def test_distance_negative_coords():
    assert distance((-3.0, 0.0), (0.0, 4.0)) == 5.0


# --- effective_distance ---

def _shelf(pos, w=0.0, h=0.0, cap=0):
    return Entity("s", "shelf", pos, capacity=cap, width=w, height=h)


def _robot(w=0.0, h=0.0):
    return RobotConfig("r", 1.0, 1.0, 1.0, (0, 0), width=w, height=h)


def test_effective_distance_zero_sizes():
    """With all sizes 0, falls back to center-to-center distance."""
    src = _shelf((0.0, 0.0))
    dst = _shelf((10.0, 0.0))
    r = _robot()
    d = effective_distance((0.0, 0.0), (10.0, 0.0), dst, r, from_entity=src)
    assert d == pytest.approx(10.0)


def test_effective_distance_horizontal():
    """Two 2x1 shelves 10 apart (center-to-center), 0.5x0.5 robot.
    Horizontal dir=(1,0): shelf reach=|1|*2/2+|0|*1/2=1.0, robot reach=0.25
    gap = 10 - 1.0 - 0.25 - 1.0 - 0.25 = 7.5
    """
    src = _shelf((0.0, 0.0), w=2.0, h=1.0)
    dst = _shelf((10.0, 0.0), w=2.0, h=1.0)
    r = _robot(w=0.5, h=0.5)
    d = effective_distance((0.0, 0.0), (10.0, 0.0), dst, r, from_entity=src)
    assert d == pytest.approx(7.5)


def test_effective_distance_diagonal():
    """Diagonal travel: direction uses both components for reach calculation."""
    src = _shelf((0.0, 0.0), w=2.0, h=2.0)
    dst = _shelf((10.0, 10.0), w=2.0, h=2.0)
    r = _robot(w=1.0, h=1.0)
    cd = distance((0.0, 0.0), (10.0, 10.0))  # 14.142
    # dir = (1/sqrt2, 1/sqrt2), reach_entity = |1/√2|*1 + |1/√2|*1 = √2 ≈ 1.414
    # reach_robot = |1/√2|*0.5 + |1/√2|*0.5 = √2/2 ≈ 0.707
    # gap = 14.142 - 1.414 - 0.707 - 1.414 - 0.707 = 9.899
    inv_sqrt2 = 1 / math.sqrt(2)
    entity_reach = inv_sqrt2 * 1.0 + inv_sqrt2 * 1.0
    robot_reach = inv_sqrt2 * 0.5 + inv_sqrt2 * 0.5
    expected = cd - entity_reach - robot_reach - entity_reach - robot_reach
    d = effective_distance((0.0, 0.0), (10.0, 10.0), dst, r, from_entity=src)
    assert d == pytest.approx(expected)


def test_effective_distance_free_space():
    """From free space (no from_entity): only subtract dest side."""
    dst = _shelf((10.0, 0.0), w=2.0, h=1.0)
    r = _robot(w=0.5, h=0.5)
    # Horizontal: dst_reach=1.0, robot_reach=0.25
    # gap = 10 - 1.0 - 0.25 = 8.75  (only one robot_reach subtracted)
    d = effective_distance((0.0, 0.0), (10.0, 0.0), dst, r, from_entity=None)
    assert d == pytest.approx(8.75)


def test_effective_distance_touching():
    """Returns 0 when extents >= center distance."""
    src = _shelf((0.0, 0.0), w=6.0, h=1.0)
    dst = _shelf((5.0, 0.0), w=6.0, h=1.0)
    r = _robot(w=1.0, h=1.0)
    d = effective_distance((0.0, 0.0), (5.0, 0.0), dst, r, from_entity=src)
    assert d == 0.0


def test_effective_distance_zero_center_dist():
    """Same position returns 0."""
    dst = _shelf((5.0, 5.0), w=2.0, h=2.0)
    r = _robot(w=1.0, h=1.0)
    d = effective_distance((5.0, 5.0), (5.0, 5.0), dst, r)
    assert d == 0.0


# --- Entity validation ---

def test_entity_negative_capacity():
    with pytest.raises(ValueError, match="capacity must be >= 0"):
        Entity(name="s", type="shelf", position=(0.0, 0.0), capacity=-1)


def test_entity_negative_width():
    with pytest.raises(ValueError, match="width must be >= 0"):
        Entity(name="s", type="shelf", position=(0.0, 0.0), width=-1.0)


def test_entity_negative_height():
    with pytest.raises(ValueError, match="height must be >= 0"):
        Entity(name="s", type="shelf", position=(0.0, 0.0), height=-1.0)


# --- RobotConfig validation ---

def test_robot_zero_speed():
    with pytest.raises(ValueError, match="speed must be > 0"):
        RobotConfig(name="r", speed=0, pick_time=1, place_time=1, start_position=(0, 0))


def test_robot_negative_speed():
    with pytest.raises(ValueError, match="speed must be > 0"):
        RobotConfig(name="r", speed=-1, pick_time=1, place_time=1, start_position=(0, 0))


def test_robot_negative_pick_time():
    with pytest.raises(ValueError, match="pick_time must be >= 0"):
        RobotConfig(name="r", speed=1, pick_time=-1, place_time=1, start_position=(0, 0))


def test_robot_negative_place_time():
    with pytest.raises(ValueError, match="place_time must be >= 0"):
        RobotConfig(name="r", speed=1, pick_time=1, place_time=-1, start_position=(0, 0))


def test_robot_negative_dimensions():
    with pytest.raises(ValueError, match="width must be >= 0"):
        RobotConfig(name="r", speed=1, pick_time=1, place_time=1, start_position=(5, 5), width=-1)


# --- Task validation ---

def test_task_negative_count():
    with pytest.raises(ValueError, match="count must be >= 0"):
        Task(type="move_components", source="a", destination="b", count=-1, robot="r")


# --- ScenarioConfig validation ---

def _make_config(**overrides):
    defaults = dict(
        name="test",
        floor_width=20.0,
        floor_height=10.0,
        entities=[
            Entity("shelf_a", "shelf", (5.0, 5.0), capacity=20),
            Entity("shelf_b", "shelf", (15.0, 5.0), capacity=0),
        ],
        robots=[RobotConfig("robot_1", 1.0, 2.0, 2.0, (10.0, 5.0))],
        tasks=[Task("move_components", "shelf_a", "shelf_b", 10, "robot_1")],
    )
    defaults.update(overrides)
    return ScenarioConfig(**defaults)


def test_scenario_valid():
    config = _make_config()
    assert config.name == "test"
    assert len(config.entities) == 2


def test_scenario_entity_bbox_outside_floor():
    with pytest.raises(ValueError, match="bounding box exceeds floor bounds"):
        _make_config(entities=[
            Entity("s", "shelf", (1.0, 5.0), 10, width=4.0, height=1.0),  # left edge at -1.0
        ])


def test_scenario_entity_center_out_of_bounds():
    with pytest.raises(ValueError, match="bounding box exceeds floor bounds"):
        _make_config(entities=[Entity("s", "shelf", (25.0, 5.0), 10)])


def test_scenario_entity_overlap():
    with pytest.raises(ValueError, match="bounding boxes overlap"):
        _make_config(entities=[
            Entity("a", "shelf", (5.0, 5.0), 10, width=4.0, height=2.0),
            Entity("b", "shelf", (7.0, 5.0), 0, width=4.0, height=2.0),
        ])


def test_scenario_robot_start_overlaps_entity():
    with pytest.raises(ValueError, match="overlaps entity"):
        _make_config(
            entities=[Entity("a", "shelf", (5.0, 5.0), 10, width=2.0, height=2.0)],
            robots=[RobotConfig("r", 1.0, 1.0, 1.0, (5.0, 5.0), width=0.5, height=0.5)],
            tasks=[],
        )


def test_scenario_robot_start_bbox_outside_floor():
    with pytest.raises(ValueError, match="start bounding box exceeds floor bounds"):
        _make_config(
            robots=[RobotConfig("r", 1.0, 1.0, 1.0, (0.1, 5.0), width=1.0, height=1.0)],
            tasks=[],
        )


def test_scenario_task_references_missing_source():
    with pytest.raises(ValueError, match="source 'missing'.*nonexistent"):
        _make_config(tasks=[Task("move_components", "missing", "shelf_b", 5, "robot_1")])


def test_scenario_task_references_missing_destination():
    with pytest.raises(ValueError, match="destination 'missing'.*nonexistent"):
        _make_config(tasks=[Task("move_components", "shelf_a", "missing", 5, "robot_1")])


def test_scenario_task_references_missing_robot():
    with pytest.raises(ValueError, match="robot 'missing'.*nonexistent"):
        _make_config(tasks=[Task("move_components", "shelf_a", "shelf_b", 5, "missing")])


def test_scenario_source_capacity_exceeded():
    with pytest.raises(ValueError, match="demand 25.*capacity 20"):
        _make_config(tasks=[Task("move_components", "shelf_a", "shelf_b", 25, "robot_1")])


def test_scenario_multiple_tasks_exceed_source_capacity():
    with pytest.raises(ValueError, match="demand 22.*capacity 20"):
        _make_config(tasks=[
            Task("move_components", "shelf_a", "shelf_b", 12, "robot_1"),
            Task("move_components", "shelf_a", "shelf_b", 10, "robot_1"),
        ])


def test_scenario_empty_tasks():
    config = _make_config(tasks=[])
    assert len(config.tasks) == 0


# --- load_config ---

def _write_json(data):
    fd, path = tempfile.mkstemp(suffix=".json")
    with os.fdopen(fd, "w") as f:
        json.dump(data, f)
    return path


def test_load_config_valid():
    data = {
        "name": "test",
        "floor_width": 20.0,
        "floor_height": 10.0,
        "entities": [
            {"name": "a", "type": "shelf", "position": [5.0, 5.0], "capacity": 5, "width": 2.0, "height": 1.0},
            {"name": "b", "type": "shelf", "position": [15.0, 5.0], "capacity": 0},
        ],
        "robots": [
            {"name": "r1", "speed": 2.0, "pick_time": 1.0, "place_time": 1.0,
             "start_position": [10.0, 5.0], "width": 0.5, "height": 0.5}
        ],
        "tasks": [
            {"type": "move_components", "source": "a", "destination": "b", "count": 5, "robot": "r1"}
        ],
        "seed": 99,
    }
    path = _write_json(data)
    try:
        config = load_config(path)
        assert config.name == "test"
        assert config.entities[0].width == 2.0
        assert config.robots[0].width == 0.5
        assert config.entities[1].width == 0.0  # default
    finally:
        os.unlink(path)


def test_load_config_default_seed():
    data = {
        "name": "test",
        "floor_width": 10.0,
        "floor_height": 10.0,
        "entities": [],
        "robots": [],
        "tasks": [],
    }
    path = _write_json(data)
    try:
        config = load_config(path)
        assert config.seed == 42
    finally:
        os.unlink(path)


def test_load_config_invalid_entity_triggers_validation():
    data = {
        "name": "test",
        "floor_width": 5.0,
        "floor_height": 5.0,
        "entities": [
            {"name": "a", "type": "shelf", "position": [10.0, 10.0], "capacity": 0}
        ],
        "robots": [],
        "tasks": [],
    }
    path = _write_json(data)
    try:
        with pytest.raises(ValueError, match="bounding box exceeds floor bounds"):
            load_config(path)
    finally:
        os.unlink(path)


# --- depart_distance ---

def test_depart_distance_horizontal():
    """Entity→waypoint: subtract only departure-side extents."""
    src = _shelf((5.0, 5.0), w=2.0, h=1.0)
    r = _robot(w=0.5, h=0.5)
    # Horizontal dir: src_reach=1.0, robot_reach=0.25
    # gap = 10 - 1.0 - 0.25 = 8.75  (no arrival-side subtraction)
    d = depart_distance((5.0, 5.0), (15.0, 5.0), src, r)
    assert d == pytest.approx(8.75)


def test_depart_distance_zero():
    d = depart_distance((5.0, 5.0), (5.0, 5.0), _shelf((5.0, 5.0)), _robot())
    assert d == 0.0


# --- waypoint_path_distance ---

def test_waypoint_path_distance_no_waypoints():
    """No waypoints = same as effective_distance."""
    src = _shelf((5.0, 5.0), w=2.0, h=1.0)
    dst = _shelf((15.0, 5.0), w=2.0, h=1.0)
    r = _robot(w=0.5, h=0.5)
    d_wp = waypoint_path_distance([], src, dst, r, from_entity=src)
    d_eff = effective_distance((5.0, 5.0), (15.0, 5.0), dst, r, from_entity=src)
    assert d_wp == pytest.approx(d_eff)


def test_waypoint_path_distance_detour():
    """Waypoint detour is longer than straight line."""
    src = _shelf((5.0, 5.0))
    dst = _shelf((15.0, 5.0))
    r = _robot()
    straight = waypoint_path_distance([], src, dst, r, from_entity=src)
    detour = waypoint_path_distance([(10.0, 9.0)], src, dst, r, from_entity=src)
    assert detour > straight


# --- Waypoint validation ---

def test_waypoint_validation_robot_padded():
    """Waypoint too close to wall for robot size → error."""
    with pytest.raises(ValueError, match="waypoint.*exceeds floor bounds"):
        ScenarioConfig(
            name="test", floor_width=20.0, floor_height=10.0,
            entities=[
                Entity("a", "shelf", (5.0, 5.0), capacity=1),
                Entity("b", "shelf", (15.0, 5.0), capacity=0),
            ],
            robots=[RobotConfig("r1", 1.0, 0.0, 0.0, (10.0, 5.0), width=2.0, height=2.0)],
            tasks=[Task("move_components", "a", "b", 1, "r1",
                         waypoints=[(0.5, 5.0)])],  # too close to left wall for 2.0-wide robot
        )


def test_waypoints_parsed_from_json():
    data = {
        "name": "test", "floor_width": 20.0, "floor_height": 10.0,
        "entities": [
            {"name": "a", "type": "shelf", "position": [5.0, 5.0], "capacity": 1},
            {"name": "b", "type": "shelf", "position": [15.0, 5.0], "capacity": 0},
        ],
        "robots": [{"name": "r1", "speed": 1.0, "pick_time": 0, "place_time": 0, "start_position": [10.0, 5.0]}],
        "tasks": [{"type": "move_components", "source": "a", "destination": "b",
                    "count": 1, "robot": "r1", "waypoints": [[10.0, 8.0], [12.0, 8.0]]}],
    }
    path = _write_json(data)
    try:
        config = load_config(path)
        assert len(config.tasks[0].waypoints) == 2
        assert config.tasks[0].waypoints[0] == (10.0, 8.0)
    finally:
        os.unlink(path)


def test_waypoints_default_empty():
    data = {
        "name": "test", "floor_width": 20.0, "floor_height": 10.0,
        "entities": [], "robots": [], "tasks": [],
    }
    path = _write_json(data)
    try:
        config = load_config(path)
        # no tasks, but verify parser doesn't crash without waypoints field
        assert len(config.tasks) == 0
    finally:
        os.unlink(path)


# --- Pipeline validation ---

def _make_pipeline_config(**overrides):
    """Helper for pipeline validation tests: 3-stage pipeline by default."""
    defaults = dict(
        name="test",
        floor_width=30.0,
        floor_height=10.0,
        entities=[
            Entity("src", "shelf", (3.0, 5.0), capacity=20, width=2.0, height=1.0),
            Entity("mid", "shelf", (15.0, 5.0), capacity=5, width=2.0, height=1.0),
            Entity("dst", "shelf", (27.0, 5.0), capacity=0, width=2.0, height=1.0),
        ],
        robots=[
            RobotConfig("r1", 1.0, 1.0, 1.0, (8.0, 3.0), width=0.5, height=0.5),
            RobotConfig("r2", 1.0, 1.0, 1.0, (20.0, 3.0), width=0.5, height=0.5),
        ],
        tasks=[
            Task("move_components", "src", "mid", 10, "r1", pipeline="line", stage_index=0),
            Task("move_components", "mid", "dst", 10, "r2", pipeline="line", stage_index=1),
        ],
        pipelines=[Pipeline("line", ["src", "mid", "dst"])],
    )
    defaults.update(overrides)
    return ScenarioConfig(**defaults)


def test_pipeline_valid_three_stage():
    config = _make_pipeline_config()
    assert len(config.pipelines) == 1
    assert config.pipelines[0].stages == ["src", "mid", "dst"]


def test_pipeline_nonexistent_entity():
    with pytest.raises(ValueError, match="nonexistent entity 'ghost'"):
        _make_pipeline_config(
            pipelines=[Pipeline("line", ["src", "ghost", "dst"])],
            tasks=[],
        )


def test_pipeline_fewer_than_two_stages():
    with pytest.raises(ValueError, match="must have >= 2 stages"):
        _make_pipeline_config(
            pipelines=[Pipeline("line", ["src"])],
            tasks=[],
        )


def test_pipeline_duplicate_entity():
    with pytest.raises(ValueError, match="duplicate entities"):
        _make_pipeline_config(
            pipelines=[Pipeline("line", ["src", "mid", "src"])],
        )


def test_entity_in_two_pipelines():
    with pytest.raises(ValueError, match="appears in multiple pipelines"):
        _make_pipeline_config(
            entities=[
                Entity("a", "shelf", (3.0, 5.0), capacity=20, width=2.0, height=1.0),
                Entity("b", "shelf", (10.0, 5.0), capacity=5, width=2.0, height=1.0),
                Entity("c", "shelf", (17.0, 5.0), capacity=0, width=2.0, height=1.0),
                Entity("d", "shelf", (24.0, 5.0), capacity=0, width=2.0, height=1.0),
            ],
            pipelines=[
                Pipeline("p1", ["a", "b"]),
                Pipeline("p2", ["b", "c"]),
            ],
            tasks=[
                Task("move_components", "a", "b", 5, "r1", pipeline="p1", stage_index=0),
                Task("move_components", "b", "c", 5, "r2", pipeline="p2", stage_index=0),
            ],
        )


def test_pipeline_missing_task_for_stage_pair():
    with pytest.raises(ValueError, match="no tasks for stage pair"):
        _make_pipeline_config(
            tasks=[
                Task("move_components", "src", "mid", 10, "r1", pipeline="line", stage_index=0),
                # missing stage_index=1 task for mid->dst
            ],
        )


def test_pipeline_task_source_dest_mismatch():
    with pytest.raises(ValueError, match="does not match pipeline"):
        _make_pipeline_config(
            tasks=[
                Task("move_components", "src", "mid", 10, "r1", pipeline="line", stage_index=0),
                Task("move_components", "src", "dst", 10, "r2", pipeline="line", stage_index=1),
            ],
        )


def test_pipeline_mismatched_counts():
    with pytest.raises(ValueError, match="mismatched counts"):
        _make_pipeline_config(
            tasks=[
                Task("move_components", "src", "mid", 10, "r1", pipeline="line", stage_index=0),
                Task("move_components", "mid", "dst", 5, "r2", pipeline="line", stage_index=1),
            ],
        )


def test_pipeline_intermediate_zero_capacity():
    with pytest.raises(ValueError, match="must have capacity > 0"):
        _make_pipeline_config(
            entities=[
                Entity("src", "shelf", (3.0, 5.0), capacity=20, width=2.0, height=1.0),
                Entity("mid", "shelf", (15.0, 5.0), capacity=0, width=2.0, height=1.0),
                Entity("dst", "shelf", (27.0, 5.0), capacity=0, width=2.0, height=1.0),
            ],
        )


def test_standalone_tasks_unaffected_by_pipeline():
    """Standalone tasks (no pipeline field) work alongside pipelines."""
    config = _make_pipeline_config(
        entities=[
            Entity("src", "shelf", (3.0, 5.0), capacity=20, width=2.0, height=1.0),
            Entity("mid", "shelf", (15.0, 5.0), capacity=5, width=2.0, height=1.0),
            Entity("dst", "shelf", (27.0, 5.0), capacity=0, width=2.0, height=1.0),
            Entity("standalone_src", "shelf", (3.0, 8.0), capacity=5, width=2.0, height=1.0),
            Entity("standalone_dst", "shelf", (27.0, 8.0), capacity=0, width=2.0, height=1.0),
        ],
        tasks=[
            Task("move_components", "src", "mid", 10, "r1", pipeline="line", stage_index=0),
            Task("move_components", "mid", "dst", 10, "r2", pipeline="line", stage_index=1),
            Task("move_components", "standalone_src", "standalone_dst", 5, "r1"),
        ],
    )
    assert len(config.tasks) == 3


def test_pipeline_intermediate_exempt_from_source_demand():
    """Intermediate entities in a pipeline are exempt from source capacity check.

    mid has capacity=5 but 10 components flow through it -- this is valid because
    capacity is buffer size, not total stock.
    """
    config = _make_pipeline_config()
    # mid capacity=5 but 10 items flow through -- should not raise
    assert config.pipelines[0].stages[1] == "mid"


def test_load_config_three_stage():
    config = load_config("configs/three_stage.json")
    assert config.name == "three_stage_line"
    assert len(config.pipelines) == 1
    assert config.pipelines[0].name == "main_line"
    assert config.pipelines[0].stages == ["raw_materials", "assembly", "packaging"]
    assert config.tasks[0].pipeline == "main_line"
    assert config.tasks[0].stage_index == 0
    assert config.tasks[1].stage_index == 1


def test_load_config_existing_configs_no_pipelines():
    """Existing configs without pipelines load with empty pipeline list."""
    for name in ["two_shelves", "two_shelves_closer", "fast_robot", "two_robots"]:
        config = load_config(f"configs/{name}.json")
        assert config.pipelines == []
        assert config.tasks[0].pipeline == ""


def test_pipeline_parsed_from_json():
    data = {
        "name": "test", "floor_width": 30.0, "floor_height": 10.0,
        "entities": [
            {"name": "a", "type": "shelf", "position": [3.0, 5.0], "capacity": 10, "width": 2.0, "height": 1.0},
            {"name": "b", "type": "shelf", "position": [27.0, 5.0], "capacity": 0, "width": 2.0, "height": 1.0},
        ],
        "robots": [{"name": "r1", "speed": 1.0, "pick_time": 0, "place_time": 0, "start_position": [15.0, 5.0]}],
        "tasks": [
            {"type": "move_components", "source": "a", "destination": "b",
             "count": 10, "robot": "r1", "pipeline": "p1", "stage_index": 0}
        ],
        "pipelines": [{"name": "p1", "stages": ["a", "b"]}],
    }
    path = _write_json(data)
    try:
        config = load_config(path)
        assert len(config.pipelines) == 1
        assert config.pipelines[0].name == "p1"
        assert config.tasks[0].pipeline == "p1"
        assert config.tasks[0].stage_index == 0
    finally:
        os.unlink(path)
