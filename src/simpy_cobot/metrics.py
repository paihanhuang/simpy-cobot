from __future__ import annotations

from dataclasses import dataclass, field

from .models import EventLog, Pipeline, ScenarioConfig


@dataclass
class RobotMetrics:
    total_travel_time: float = 0.0
    total_pick_time: float = 0.0
    total_place_time: float = 0.0
    total_idle_time: float = 0.0
    utilization: float = 0.0
    distance_traveled: float = 0.0
    trip_count: int = 0
    avg_trip_time: float = 0.0


@dataclass
class PipelineMetrics:
    total_throughput: float = 0.0
    stage_throughputs: list[float] = field(default_factory=list)
    bottleneck_stage: str = ""
    stage_names: list[str] = field(default_factory=list)


@dataclass
class ScenarioMetrics:
    total_time: float = 0.0
    throughput: float = 0.0
    components_moved: int = 0
    robot_metrics: dict[str, RobotMetrics] = field(default_factory=dict)
    pipeline_metrics: dict[str, PipelineMetrics] = field(default_factory=dict)


def _compute_pipeline_metrics(
    log: EventLog, config: ScenarioConfig, total_time: float,
) -> dict[str, PipelineMetrics]:
    """Compute per-stage throughput and bottleneck for each pipeline."""
    if not config.pipelines or total_time <= 0:
        return {}

    # Count place events by destination entity
    place_counts: dict[str, int] = {}
    for event in log:
        if event.event_type == "place":
            place_counts[event.entity_name] = place_counts.get(event.entity_name, 0) + 1

    result: dict[str, PipelineMetrics] = {}
    for pipeline in config.pipelines:
        stage_names: list[str] = []
        stage_throughputs: list[float] = []

        for i in range(len(pipeline.stages) - 1):
            src = pipeline.stages[i]
            dst = pipeline.stages[i + 1]
            pair_name = f"{src}->{dst}"
            stage_names.append(pair_name)

            placed = place_counts.get(dst, 0)
            stage_throughputs.append(placed / total_time)

        # End-to-end throughput = throughput of last stage (items reaching final dest)
        end_throughput = stage_throughputs[-1] if stage_throughputs else 0.0

        # Bottleneck = stage with lowest throughput
        bottleneck = ""
        if stage_throughputs:
            min_idx = stage_throughputs.index(min(stage_throughputs))
            bottleneck = stage_names[min_idx]

        result[pipeline.name] = PipelineMetrics(
            total_throughput=end_throughput,
            stage_throughputs=stage_throughputs,
            bottleneck_stage=bottleneck,
            stage_names=stage_names,
        )

    return result


def compute_metrics(log: EventLog, config: ScenarioConfig) -> ScenarioMetrics:
    if not log:
        return ScenarioMetrics(
            robot_metrics={r.name: RobotMetrics() for r in config.robots},
        )

    robot_cfg = {r.name: r for r in config.robots}

    # Per-robot state accumulators
    travel_time: dict[str, float] = {r.name: 0.0 for r in config.robots}
    pick_time: dict[str, float] = {r.name: 0.0 for r in config.robots}
    place_time: dict[str, float] = {r.name: 0.0 for r in config.robots}
    trip_count: dict[str, int] = {r.name: 0 for r in config.robots}
    components_moved = 0

    # Track timestamps for duration computation
    last_depart: dict[str, float] = {}

    for event in log:
        r = event.robot_name
        if event.event_type == "depart":
            last_depart[r] = event.timestamp
        elif event.event_type == "arrive":
            if r in last_depart:
                travel_time[r] += event.timestamp - last_depart[r]
        elif event.event_type == "pick":
            pick_time[r] += robot_cfg[r].pick_time
        elif event.event_type == "place":
            place_time[r] += robot_cfg[r].place_time
            components_moved += 1
            trip_count[r] += 1

    total_time = max(e.timestamp for e in log)
    # Add the last place_time since place event is logged at start of place action
    last_place_events = {}
    for event in log:
        if event.event_type == "place":
            last_place_events[event.robot_name] = event.timestamp
    if last_place_events:
        total_time = max(ts + robot_cfg[r].place_time for r, ts in last_place_events.items())

    robot_metrics = {}
    for r in robot_cfg:
        busy = travel_time[r] + pick_time[r] + place_time[r]
        idle = total_time - busy if total_time > 0 else 0.0
        util = busy / total_time if total_time > 0 else 0.0
        avg_trip = busy / trip_count[r] if trip_count[r] > 0 else 0.0
        robot_metrics[r] = RobotMetrics(
            total_travel_time=travel_time[r],
            total_pick_time=pick_time[r],
            total_place_time=place_time[r],
            total_idle_time=idle,
            utilization=util,
            distance_traveled=travel_time[r] * robot_cfg[r].speed,
            trip_count=trip_count[r],
            avg_trip_time=avg_trip,
        )

    throughput = components_moved / total_time if total_time > 0 else 0.0

    pipeline_metrics = _compute_pipeline_metrics(log, config, total_time)

    return ScenarioMetrics(
        total_time=total_time,
        throughput=throughput,
        components_moved=components_moved,
        robot_metrics=robot_metrics,
        pipeline_metrics=pipeline_metrics,
    )


def format_report(metrics: ScenarioMetrics) -> str:
    lines = [
        "=== Scenario Metrics ===",
        f"Total Time:        {metrics.total_time:.2f}",
        f"Throughput:         {metrics.throughput:.4f} components/time",
        f"Components Moved:   {metrics.components_moved}",
        "",
    ]
    for name, rm in metrics.robot_metrics.items():
        lines.extend([
            f"--- Robot: {name} ---",
            f"  Travel Time:      {rm.total_travel_time:.2f}",
            f"  Pick Time:        {rm.total_pick_time:.2f}",
            f"  Place Time:       {rm.total_place_time:.2f}",
            f"  Idle Time:        {rm.total_idle_time:.2f}",
            f"  Utilization:      {rm.utilization:.2%}",
            f"  Distance:         {rm.distance_traveled:.2f}",
            f"  Trips:            {rm.trip_count}",
            f"  Avg Trip Time:    {rm.avg_trip_time:.2f}",
            "",
        ])

    for pname, pm in metrics.pipeline_metrics.items():
        lines.extend([
            f"--- Pipeline: {pname} ---",
            f"  End-to-End Throughput: {pm.total_throughput:.4f} components/time",
            f"  Bottleneck Stage:     {pm.bottleneck_stage}",
        ])
        for sname, stp in zip(pm.stage_names, pm.stage_throughputs):
            lines.append(f"  {sname}: {stp:.4f} components/time")
        lines.append("")

    return "\n".join(lines)


def format_comparison(metrics_list: list[tuple[str, ScenarioMetrics]]) -> str:
    if not metrics_list:
        return "No scenarios to compare."

    names = [name for name, _ in metrics_list]
    col_width = max(16, max(len(n) for n in names) + 2)

    header = f"{'Metric':<24}" + "".join(f"{n:>{col_width}}" for n in names)
    sep = "-" * len(header)

    rows = [header, sep]

    row_defs = [
        ("Total Time", lambda m: f"{m.total_time:.2f}"),
        ("Throughput", lambda m: f"{m.throughput:.4f}"),
        ("Components Moved", lambda m: f"{m.components_moved}"),
    ]

    for label, fmt in row_defs:
        row = f"{label:<24}" + "".join(f"{fmt(m):>{col_width}}" for _, m in metrics_list)
        rows.append(row)

    # Per-robot rows (use first scenario's robots as reference)
    all_robots = list(metrics_list[0][1].robot_metrics.keys())
    for robot_name in all_robots:
        rows.append(f"  {robot_name} Utilization   " + "".join(
            f"{m.robot_metrics.get(robot_name, RobotMetrics()).utilization:>{col_width}.2%}"
            for _, m in metrics_list
        ))
        rows.append(f"  {robot_name} Distance      " + "".join(
            f"{m.robot_metrics.get(robot_name, RobotMetrics()).distance_traveled:>{col_width}.2f}"
            for _, m in metrics_list
        ))

    return "\n".join(rows)
