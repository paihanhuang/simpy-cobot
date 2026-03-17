import json
import math
import os
import tempfile

import pytest

from simpy_cobot.models import (
    Entity,
    Event,
    RobotConfig,
    ScenarioConfig,
    Task,
    distance,
    load_config,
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


# --- Entity validation ---

def test_entity_negative_capacity():
    with pytest.raises(ValueError, match="capacity must be >= 0"):
        Entity(name="s", type="shelf", position=(0.0, 0.0), capacity=-1)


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
            Entity("shelf_a", "shelf", (2.0, 5.0), capacity=20),
            Entity("shelf_b", "shelf", (12.0, 5.0), capacity=0),
        ],
        robots=[RobotConfig("robot_1", 1.0, 2.0, 2.0, (2.0, 5.0))],
        tasks=[Task("move_components", "shelf_a", "shelf_b", 10, "robot_1")],
    )
    defaults.update(overrides)
    return ScenarioConfig(**defaults)


def test_scenario_valid():
    config = _make_config()
    assert config.name == "test"
    assert len(config.entities) == 2


def test_scenario_entity_out_of_bounds():
    with pytest.raises(ValueError, match="outside floor bounds"):
        _make_config(entities=[Entity("s", "shelf", (25.0, 5.0), 10)])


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
            {"name": "a", "type": "shelf", "position": [1.0, 1.0], "capacity": 5},
            {"name": "b", "type": "shelf", "position": [10.0, 1.0], "capacity": 0},
        ],
        "robots": [
            {"name": "r1", "speed": 2.0, "pick_time": 1.0, "place_time": 1.0, "start_position": [1.0, 1.0]}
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
        assert config.seed == 99
        assert len(config.entities) == 2
        assert config.entities[0].position == (1.0, 1.0)
        assert config.robots[0].speed == 2.0
        assert config.tasks[0].robot == "r1"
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
        with pytest.raises(ValueError, match="outside floor bounds"):
            load_config(path)
    finally:
        os.unlink(path)
