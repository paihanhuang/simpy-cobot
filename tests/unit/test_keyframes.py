"""Unit tests for multi-robot keyframe generation."""
import pytest

from simpy_cobot.models import Entity, Event, RobotConfig, ScenarioConfig, Task
from simpy_cobot.gui.keyframes import build_keyframes
from simpy_cobot.sim import run_simulation


def _two_robot_cfg():
    return ScenarioConfig(
        name="test", floor_width=20.0, floor_height=10.0,
        entities=[
            Entity("a", "shelf", (5.0, 5.0), capacity=4),
            Entity("b", "shelf", (15.0, 5.0), capacity=0),
        ],
        robots=[
            RobotConfig("r1", 1.0, 0.0, 0.0, (5.0, 3.0)),
            RobotConfig("r2", 1.0, 0.0, 0.0, (5.0, 7.0)),
        ],
        tasks=[
            Task("move_components", "a", "b", 2, "r1"),
            Task("move_components", "a", "b", 2, "r2"),
        ],
    )


def test_keyframes_multi_robot_two_tracks():
    """Two robots produce two independent keyframe tracks."""
    cfg = _two_robot_cfg()
    log = run_simulation(cfg)
    tracks = build_keyframes(log, cfg)

    assert "r1" in tracks
    assert "r2" in tracks
    assert len(tracks["r1"]) > 1
    assert len(tracks["r2"]) > 1


def test_keyframes_multi_robot_independent_positions():
    """Each robot track starts at its own start position."""
    cfg = _two_robot_cfg()
    log = run_simulation(cfg)
    tracks = build_keyframes(log, cfg)

    # r1 starts at (5, 3), r2 starts at (5, 7)
    r1_start = tracks["r1"][0]
    r2_start = tracks["r2"][0]
    assert r1_start[1] == pytest.approx(5.0)
    assert r1_start[2] == pytest.approx(3.0)
    assert r2_start[1] == pytest.approx(5.0)
    assert r2_start[2] == pytest.approx(7.0)


def test_keyframes_single_robot_backward_compat():
    """Single robot config produces one track matching old behavior."""
    cfg = ScenarioConfig(
        name="test", floor_width=20.0, floor_height=10.0,
        entities=[
            Entity("a", "shelf", (5.0, 5.0), capacity=2),
            Entity("b", "shelf", (15.0, 5.0), capacity=0),
        ],
        robots=[RobotConfig("r1", 1.0, 1.0, 1.0, (5.0, 5.0))],
        tasks=[Task("move_components", "a", "b", 2, "r1")],
    )
    log = run_simulation(cfg)
    tracks = build_keyframes(log, cfg)

    assert "r1" in tracks
    assert len(tracks) == 1
    # Should have traveling, picking, placed keyframes
    states = set(kf[3] for kf in tracks["r1"])
    assert "traveling" in states or "picking" in states
