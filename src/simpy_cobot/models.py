from __future__ import annotations

import json
import logging
import math
from dataclasses import dataclass, field
from typing import Any

log = logging.getLogger(__name__)

Position = tuple[float, float]


def distance(a: Position, b: Position) -> float:
    return math.hypot(b[0] - a[0], b[1] - a[1])


def _aabb_reach(width: float, height: float, dx: float, dy: float) -> float:
    """AABB support function: half-extent projected onto direction (dx, dy) unit vector."""
    return abs(dx) * width / 2 + abs(dy) * height / 2


def effective_distance(
    from_pos: Position,
    to_pos: Position,
    to_entity: Entity,
    robot: RobotConfig,
    from_entity: Entity | None = None,
) -> float:
    """Travel distance accounting for physical dimensions.

    Subtracts entity and robot extents along the travel direction so the robot
    docks at the entity edge rather than traveling to center.

    from_entity=None means departing from free space (only subtract dest side).
    """
    cd = distance(from_pos, to_pos)
    if cd == 0:
        return 0.0

    dx = (to_pos[0] - from_pos[0]) / cd
    dy = (to_pos[1] - from_pos[1]) / cd

    to_reach = _aabb_reach(to_entity.width, to_entity.height, dx, dy)
    robot_reach = _aabb_reach(robot.width, robot.height, dx, dy)

    if from_entity is not None:
        from_reach = _aabb_reach(from_entity.width, from_entity.height, dx, dy)
        gap = cd - from_reach - robot_reach - to_reach - robot_reach
    else:
        # Free space: robot center IS at position, only subtract dest side
        gap = cd - to_reach - robot_reach

    return max(0.0, gap)


def depart_distance(
    from_pos: Position,
    to_pos: Position,
    from_entity: Entity,
    robot: RobotConfig,
) -> float:
    """Distance from an entity to a free-space point (waypoint).

    Subtracts only the departure-side extents (entity reach + robot reach).
    The destination is free space, so no arrival-side subtraction.
    """
    cd = distance(from_pos, to_pos)
    if cd == 0:
        return 0.0

    dx = (to_pos[0] - from_pos[0]) / cd
    dy = (to_pos[1] - from_pos[1]) / cd

    from_reach = _aabb_reach(from_entity.width, from_entity.height, dx, dy)
    robot_reach = _aabb_reach(robot.width, robot.height, dx, dy)

    return max(0.0, cd - from_reach - robot_reach)


def waypoint_path_distance(
    waypoints: list[Position],
    source_entity: Entity,
    dest_entity: Entity,
    robot: RobotConfig,
    from_entity: Entity | None = None,
) -> float:
    """Total travel distance through a waypoint chain.

    Segments:
    - First (entity/free-space → wp1): depart_distance if from_entity, else raw distance
    - Middle (wp → wp): raw Euclidean distance
    - Last (wp_n → dest entity): effective_distance with from_entity=None
    """
    if not waypoints:
        return effective_distance(
            source_entity.position, dest_entity.position,
            to_entity=dest_entity, robot=robot, from_entity=from_entity,
        )

    total = 0.0
    origin = source_entity.position

    # First segment: origin → waypoints[0]
    if from_entity is not None:
        total += depart_distance(origin, waypoints[0], from_entity, robot)
    else:
        total += distance(origin, waypoints[0])

    # Middle segments: wp[i] → wp[i+1]
    for i in range(len(waypoints) - 1):
        total += distance(waypoints[i], waypoints[i + 1])

    # Last segment: wp[-1] → dest entity (free-space arrival)
    total += effective_distance(
        waypoints[-1], dest_entity.position,
        to_entity=dest_entity, robot=robot, from_entity=None,
    )

    return total


def _aabb_overlaps(
    ax: float, ay: float, aw: float, ah: float,
    bx: float, by: float, bw: float, bh: float,
) -> bool:
    """Check if two axis-aligned bounding boxes overlap (exclusive edges)."""
    return (
        abs(ax - bx) < (aw / 2 + bw / 2)
        and abs(ay - by) < (ah / 2 + bh / 2)
    )


@dataclass
class Entity:
    name: str
    type: str
    position: Position
    capacity: int = 0
    width: float = 0.0
    height: float = 0.0

    def __post_init__(self) -> None:
        if self.capacity < 0:
            raise ValueError(f"Entity '{self.name}' capacity must be >= 0, got {self.capacity}")
        if self.width < 0:
            raise ValueError(f"Entity '{self.name}' width must be >= 0, got {self.width}")
        if self.height < 0:
            raise ValueError(f"Entity '{self.name}' height must be >= 0, got {self.height}")


@dataclass
class RobotConfig:
    name: str
    speed: float
    pick_time: float
    place_time: float
    start_position: Position
    width: float = 0.0
    height: float = 0.0

    def __post_init__(self) -> None:
        if self.speed <= 0:
            raise ValueError(f"Robot '{self.name}' speed must be > 0, got {self.speed}")
        if self.pick_time < 0:
            raise ValueError(f"Robot '{self.name}' pick_time must be >= 0, got {self.pick_time}")
        if self.place_time < 0:
            raise ValueError(f"Robot '{self.name}' place_time must be >= 0, got {self.place_time}")
        if self.width < 0:
            raise ValueError(f"Robot '{self.name}' width must be >= 0, got {self.width}")
        if self.height < 0:
            raise ValueError(f"Robot '{self.name}' height must be >= 0, got {self.height}")


@dataclass
class Pipeline:
    name: str
    stages: list[str]  # ordered entity names: [A, B, C]


@dataclass
class Task:
    type: str
    source: str
    destination: str
    count: int
    robot: str
    waypoints: list[Position] = field(default_factory=list)
    pipeline: str = ""
    stage_index: int = 0

    def __post_init__(self) -> None:
        if self.count < 0:
            raise ValueError(f"Task count must be >= 0, got {self.count}")


@dataclass
class ScenarioConfig:
    name: str
    floor_width: float
    floor_height: float
    entities: list[Entity]
    robots: list[RobotConfig]
    tasks: list[Task]
    seed: int = 42
    run_duration: float | None = None
    pipelines: list[Pipeline] = field(default_factory=list)

    def __post_init__(self) -> None:
        entity_names = {e.name for e in self.entities}
        robot_names = {r.name for r in self.robots}

        # Entity bbox within floor bounds (inclusive edges)
        for entity in self.entities:
            x, y = entity.position
            hw, hh = entity.width / 2, entity.height / 2
            if not (hw <= x <= self.floor_width - hw
                    and hh <= y <= self.floor_height - hh):
                raise ValueError(
                    f"Entity '{entity.name}' bounding box exceeds floor bounds "
                    f"(pos=({x}, {y}), size=({entity.width}, {entity.height}), "
                    f"floor={self.floor_width}x{self.floor_height})"
                )

        # No entity-entity overlap (O(n^2), acceptable at current entity counts)
        for i, a in enumerate(self.entities):
            for b in self.entities[i + 1:]:
                if a.width > 0 and a.height > 0 and b.width > 0 and b.height > 0:
                    if _aabb_overlaps(
                        a.position[0], a.position[1], a.width, a.height,
                        b.position[0], b.position[1], b.width, b.height,
                    ):
                        raise ValueError(
                            f"Entities '{a.name}' and '{b.name}' bounding boxes overlap"
                        )

        # Robot start bbox within floor and not overlapping any entity
        for robot in self.robots:
            rx, ry = robot.start_position
            rhw, rhh = robot.width / 2, robot.height / 2
            if not (rhw <= rx <= self.floor_width - rhw
                    and rhh <= ry <= self.floor_height - rhh):
                raise ValueError(
                    f"Robot '{robot.name}' start bounding box exceeds floor bounds "
                    f"(pos=({rx}, {ry}), size=({robot.width}, {robot.height}))"
                )
            if robot.width > 0 and robot.height > 0:
                for entity in self.entities:
                    if entity.width > 0 and entity.height > 0:
                        if _aabb_overlaps(
                            rx, ry, robot.width, robot.height,
                            entity.position[0], entity.position[1],
                            entity.width, entity.height,
                        ):
                            raise ValueError(
                                f"Robot '{robot.name}' start position overlaps "
                                f"entity '{entity.name}'"
                            )

        # Task reference and waypoint validation
        robot_by_name = {r.name: r for r in self.robots}
        source_demand: dict[str, int] = {}
        for task in self.tasks:
            if task.source not in entity_names:
                raise ValueError(f"Task source '{task.source}' references nonexistent entity")
            if task.destination not in entity_names:
                raise ValueError(f"Task destination '{task.destination}' references nonexistent entity")
            if task.robot not in robot_names:
                raise ValueError(f"Task robot '{task.robot}' references nonexistent robot")
            source_demand[task.source] = source_demand.get(task.source, 0) + task.count
            # Waypoint validation: must fit robot within floor bounds
            if task.waypoints and task.robot in robot_by_name:
                tr = robot_by_name[task.robot]
                rhw, rhh = tr.width / 2, tr.height / 2
                for wi, wp in enumerate(task.waypoints):
                    wx, wy = wp
                    if not (rhw <= wx <= self.floor_width - rhw
                            and rhh <= wy <= self.floor_height - rhh):
                        raise ValueError(
                            f"Task waypoint {wi} ({wx}, {wy}) with robot '{task.robot}' "
                            f"(size {tr.width}x{tr.height}) exceeds floor bounds"
                        )

        # Determine intermediate entities (middle stages of pipelines)
        intermediate_entities: set[str] = set()
        for pipeline in self.pipelines:
            for stage_name in pipeline.stages[1:-1]:
                intermediate_entities.add(stage_name)

        entity_by_name = {e.name: e for e in self.entities}
        for source_name, total_count in source_demand.items():
            if source_name in intermediate_entities:
                continue
            cap = entity_by_name[source_name].capacity
            if total_count > cap:
                raise ValueError(
                    f"Tasks demand {total_count} components from '{source_name}' "
                    f"but it has capacity {cap}"
                )

        self._validate_pipelines(entity_names, entity_by_name)

    def _validate_pipelines(
        self,
        entity_names: set[str],
        entity_by_name: dict[str, Entity],
    ) -> None:
        seen_entities: set[str] = set()

        for pipeline in self.pipelines:
            # Rule 4: >= 2 stages
            if len(pipeline.stages) < 2:
                raise ValueError(
                    f"Pipeline '{pipeline.name}' must have >= 2 stages, "
                    f"got {len(pipeline.stages)}"
                )

            # Rule 1: stages reference existing entities
            for stage_name in pipeline.stages:
                if stage_name not in entity_names:
                    raise ValueError(
                        f"Pipeline '{pipeline.name}' references nonexistent "
                        f"entity '{stage_name}'"
                    )

            # Rule 2: no duplicate within same pipeline
            stage_set = set(pipeline.stages)
            if len(stage_set) != len(pipeline.stages):
                raise ValueError(
                    f"Pipeline '{pipeline.name}' contains duplicate entities"
                )

            # Rule 3: entity in at most one pipeline
            overlap = stage_set & seen_entities
            if overlap:
                raise ValueError(
                    f"Entity '{next(iter(overlap))}' appears in multiple pipelines"
                )
            seen_entities |= stage_set

            # Rule 8: intermediate entities must have capacity > 0
            for stage_name in pipeline.stages[1:-1]:
                if entity_by_name[stage_name].capacity <= 0:
                    raise ValueError(
                        f"Intermediate entity '{stage_name}' in pipeline "
                        f"'{pipeline.name}' must have capacity > 0"
                    )

            # Collect tasks assigned to this pipeline
            pipeline_tasks = [t for t in self.tasks if t.pipeline == pipeline.name]

            # Build tasks per stage pair
            stage_pair_counts: dict[int, int] = {}
            for i in range(len(pipeline.stages) - 1):
                stage_pair_counts[i] = 0

            for task in pipeline_tasks:
                idx = task.stage_index

                # Rule 6: source/dest must match pipeline stages
                if idx < 0 or idx >= len(pipeline.stages) - 1:
                    raise ValueError(
                        f"Task (source='{task.source}', dest='{task.destination}') "
                        f"has stage_index {idx} out of range for pipeline "
                        f"'{pipeline.name}' with {len(pipeline.stages)} stages"
                    )
                expected_src = pipeline.stages[idx]
                expected_dst = pipeline.stages[idx + 1]
                if task.source != expected_src or task.destination != expected_dst:
                    raise ValueError(
                        f"Task source/destination ('{task.source}'->'{task.destination}') "
                        f"does not match pipeline '{pipeline.name}' stage_index {idx} "
                        f"(expected '{expected_src}'->'{expected_dst}')"
                    )

                stage_pair_counts[idx] += task.count

            # Rule 5: every consecutive pair needs >= 1 task
            for i in range(len(pipeline.stages) - 1):
                if stage_pair_counts[i] == 0:
                    raise ValueError(
                        f"Pipeline '{pipeline.name}' has no tasks for stage pair "
                        f"'{pipeline.stages[i]}'->'{pipeline.stages[i + 1]}'"
                    )

            # Rule 7: counts must match across all stage pairs
            counts = list(stage_pair_counts.values())
            if len(set(counts)) > 1:
                raise ValueError(
                    f"Pipeline '{pipeline.name}' has mismatched counts across "
                    f"stage pairs: {dict(enumerate(counts))}"
                )


@dataclass
class Event:
    timestamp: float
    robot_name: str
    event_type: str  # depart, arrive, pick, place
    entity_name: str
    component_id: int | None = None


EventLog = list[Event]


def _parse_entity(data: dict[str, Any]) -> Entity:
    return Entity(
        name=data["name"],
        type=data["type"],
        position=tuple(data["position"]),
        capacity=data.get("capacity", 0),
        width=data.get("width", 0.0),
        height=data.get("height", 0.0),
    )


def _parse_robot(data: dict[str, Any]) -> RobotConfig:
    return RobotConfig(
        name=data["name"],
        speed=data["speed"],
        pick_time=data["pick_time"],
        place_time=data["place_time"],
        start_position=tuple(data["start_position"]),
        width=data.get("width", 0.0),
        height=data.get("height", 0.0),
    )


def _parse_task(data: dict[str, Any]) -> Task:
    waypoints = [tuple(wp) for wp in data.get("waypoints", [])]
    return Task(
        type=data["type"],
        source=data["source"],
        destination=data["destination"],
        count=data["count"],
        robot=data["robot"],
        waypoints=waypoints,
        pipeline=data.get("pipeline", ""),
        stage_index=data.get("stage_index", 0),
    )


def _parse_pipeline(data: dict[str, Any]) -> Pipeline:
    return Pipeline(
        name=data["name"],
        stages=data["stages"],
    )


def load_config(path: str) -> ScenarioConfig:
    with open(path) as f:
        data = json.load(f)

    return ScenarioConfig(
        name=data["name"],
        floor_width=data["floor_width"],
        floor_height=data["floor_height"],
        entities=[_parse_entity(e) for e in data["entities"]],
        robots=[_parse_robot(r) for r in data["robots"]],
        tasks=[_parse_task(t) for t in data["tasks"]],
        seed=data.get("seed", 42),
        run_duration=data.get("run_duration"),
        pipelines=[_parse_pipeline(p) for p in data.get("pipelines", [])],
    )
