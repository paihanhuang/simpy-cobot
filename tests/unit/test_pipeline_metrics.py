"""Unit tests for PipelineMetrics computation."""

import pytest

from simpy_cobot.metrics import PipelineMetrics, compute_metrics
from simpy_cobot.models import (
    Entity,
    Event,
    Pipeline,
    RobotConfig,
    ScenarioConfig,
    Task,
)


def _three_stage_config():
    return ScenarioConfig(
        name="test_pipeline",
        floor_width=30.0,
        floor_height=10.0,
        entities=[
            Entity("a", "shelf", (3.0, 5.0), capacity=5, width=2.0, height=1.0),
            Entity("b", "shelf", (15.0, 5.0), capacity=5, width=2.0, height=1.0),
            Entity("c", "shelf", (27.0, 5.0), capacity=0, width=2.0, height=1.0),
        ],
        robots=[
            RobotConfig("r1", 1.0, 1.0, 1.0, (8.0, 3.0), 0.5, 0.5),
            RobotConfig("r2", 1.0, 1.0, 1.0, (20.0, 3.0), 0.5, 0.5),
        ],
        pipelines=[Pipeline("pipe", ["a", "b", "c"])],
        tasks=[
            Task("move_components", "a", "b", 5, "r1", pipeline="pipe", stage_index=0),
            Task("move_components", "b", "c", 5, "r2", pipeline="pipe", stage_index=1),
        ],
    )


def test_pipeline_metrics_stage_names():
    """Stage names are derived from consecutive pipeline stages."""
    config = _three_stage_config()
    # Craft minimal log: 5 places at b, 5 places at c
    log = []
    t = 0.0
    for i in range(5):
        log.append(Event(t, "r1", "depart", "a"))
        log.append(Event(t + 1, "r1", "arrive", "a"))
        log.append(Event(t + 1, "r1", "pick", "a", i))
        log.append(Event(t + 2, "r1", "depart", "b"))
        log.append(Event(t + 10, "r1", "arrive", "b"))
        log.append(Event(t + 10, "r1", "place", "b", i))
        t += 12
    t = 5.0  # r2 starts slightly delayed (waiting for buffer)
    for i in range(5):
        log.append(Event(t, "r2", "depart", "b"))
        log.append(Event(t + 1, "r2", "arrive", "b"))
        log.append(Event(t + 1, "r2", "pick", "b", i))
        log.append(Event(t + 2, "r2", "depart", "c"))
        log.append(Event(t + 10, "r2", "arrive", "c"))
        log.append(Event(t + 10, "r2", "place", "c", i))
        t += 12

    metrics = compute_metrics(log, config)
    pm = metrics.pipeline_metrics["pipe"]

    assert pm.stage_names == ["a->b", "b->c"]
    assert len(pm.stage_throughputs) == 2
    assert all(t > 0 for t in pm.stage_throughputs)
    assert pm.bottleneck_stage in pm.stage_names


def test_pipeline_metrics_bottleneck_is_minimum():
    """Bottleneck stage has the minimum throughput."""
    config = _three_stage_config()
    # Log where stage a->b has 5 places, b->c has only 3 (lower throughput)
    log = []
    total_time = 100.0
    for i in range(5):
        log.append(Event(float(i), "r1", "place", "b", i))
    for i in range(3):
        log.append(Event(float(i), "r2", "place", "c", i))
    # Need depart/arrive for total_time computation
    log.append(Event(0.0, "r1", "depart", "a"))
    log.append(Event(total_time, "r1", "arrive", "a"))

    metrics = compute_metrics(log, config)
    pm = metrics.pipeline_metrics["pipe"]

    # b->c has fewer placed items, so lower throughput
    assert pm.bottleneck_stage == "b->c"
    assert pm.stage_throughputs[1] < pm.stage_throughputs[0]


def test_pipeline_metrics_empty_log():
    """Empty log produces no pipeline metrics."""
    config = _three_stage_config()
    metrics = compute_metrics([], config)
    assert metrics.pipeline_metrics == {}


def test_no_pipelines_no_pipeline_metrics():
    """Config without pipelines produces empty pipeline_metrics."""
    config = ScenarioConfig(
        name="no_pipe",
        floor_width=20.0,
        floor_height=10.0,
        entities=[
            Entity("a", "shelf", (0.0, 0.0), capacity=5),
            Entity("b", "shelf", (10.0, 0.0), capacity=0),
        ],
        robots=[RobotConfig("r1", 1.0, 1.0, 1.0, (0.0, 0.0))],
        tasks=[Task("move_components", "a", "b", 5, "r1")],
    )
    log = [
        Event(0.0, "r1", "depart", "a"),
        Event(10.0, "r1", "arrive", "b"),
        Event(10.0, "r1", "place", "b", 0),
    ]
    metrics = compute_metrics(log, config)
    assert metrics.pipeline_metrics == {}
