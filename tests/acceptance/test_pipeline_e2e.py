"""Acceptance test: full 3-stage pipeline scenario end-to-end."""

import pytest

from simpy_cobot.metrics import PipelineMetrics, compute_metrics
from simpy_cobot.models import load_config
from simpy_cobot.sim import run_simulation


def test_three_stage_pipeline_metrics():
    """Load three_stage.json, run simulation, verify pipeline metrics."""
    cfg = load_config("configs/three_stage.json")
    log = run_simulation(cfg)
    metrics = compute_metrics(log, cfg)

    # Basic scenario metrics
    assert metrics.components_moved == 40  # 20 placed at assembly + 20 placed at packaging
    assert metrics.total_time > 0
    assert metrics.throughput > 0

    # Pipeline metrics must exist for main_line
    assert "main_line" in metrics.pipeline_metrics
    pm = metrics.pipeline_metrics["main_line"]

    # Two stage pairs: raw_materials->assembly, assembly->packaging
    assert len(pm.stage_names) == 2
    assert pm.stage_names[0] == "raw_materials->assembly"
    assert pm.stage_names[1] == "assembly->packaging"

    # Per-stage throughputs are positive
    assert len(pm.stage_throughputs) == 2
    assert all(t > 0 for t in pm.stage_throughputs)

    # End-to-end throughput matches last stage
    assert pm.total_throughput == pytest.approx(pm.stage_throughputs[-1])

    # Bottleneck is identified (one of the two stages)
    assert pm.bottleneck_stage in pm.stage_names


def test_three_stage_pipeline_component_flow():
    """Verify correct number of items reach each stage."""
    cfg = load_config("configs/three_stage.json")
    log = run_simulation(cfg)

    # Count place events by destination
    place_by_dest: dict[str, int] = {}
    for event in log:
        if event.event_type == "place":
            place_by_dest[event.entity_name] = place_by_dest.get(event.entity_name, 0) + 1

    # 20 items placed at assembly (stage 0 output)
    assert place_by_dest.get("assembly", 0) == 20
    # 20 items placed at packaging (stage 1 output)
    assert place_by_dest.get("packaging", 0) == 20


def test_three_stage_pipeline_bottleneck_correctness():
    """Bottleneck stage has the lowest throughput."""
    cfg = load_config("configs/three_stage.json")
    log = run_simulation(cfg)
    metrics = compute_metrics(log, cfg)
    pm = metrics.pipeline_metrics["main_line"]

    min_throughput = min(pm.stage_throughputs)
    bottleneck_idx = pm.stage_names.index(pm.bottleneck_stage)
    assert pm.stage_throughputs[bottleneck_idx] == pytest.approx(min_throughput)


def test_pipeline_metrics_absent_for_standalone():
    """Configs without pipelines have no pipeline_metrics."""
    cfg = load_config("configs/two_shelves.json")
    log = run_simulation(cfg)
    metrics = compute_metrics(log, cfg)

    assert metrics.pipeline_metrics == {}
