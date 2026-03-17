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


@dataclass
class Entity:
    name: str
    type: str
    position: Position
    capacity: int = 0

    def __post_init__(self) -> None:
        if self.capacity < 0:
            raise ValueError(f"Entity '{self.name}' capacity must be >= 0, got {self.capacity}")


@dataclass
class RobotConfig:
    name: str
    speed: float
    pick_time: float
    place_time: float
    start_position: Position

    def __post_init__(self) -> None:
        if self.speed <= 0:
            raise ValueError(f"Robot '{self.name}' speed must be > 0, got {self.speed}")
        if self.pick_time < 0:
            raise ValueError(f"Robot '{self.name}' pick_time must be >= 0, got {self.pick_time}")
        if self.place_time < 0:
            raise ValueError(f"Robot '{self.name}' place_time must be >= 0, got {self.place_time}")


@dataclass
class Task:
    type: str
    source: str
    destination: str
    count: int
    robot: str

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

    def __post_init__(self) -> None:
        entity_names = {e.name for e in self.entities}
        robot_names = {r.name for r in self.robots}

        for entity in self.entities:
            x, y = entity.position
            if not (0 <= x <= self.floor_width and 0 <= y <= self.floor_height):
                raise ValueError(
                    f"Entity '{entity.name}' position ({x}, {y}) "
                    f"is outside floor bounds ({self.floor_width} x {self.floor_height})"
                )

        source_demand: dict[str, int] = {}
        for task in self.tasks:
            if task.source not in entity_names:
                raise ValueError(f"Task source '{task.source}' references nonexistent entity")
            if task.destination not in entity_names:
                raise ValueError(f"Task destination '{task.destination}' references nonexistent entity")
            if task.robot not in robot_names:
                raise ValueError(f"Task robot '{task.robot}' references nonexistent robot")
            source_demand[task.source] = source_demand.get(task.source, 0) + task.count

        entity_by_name = {e.name: e for e in self.entities}
        for source_name, total_count in source_demand.items():
            cap = entity_by_name[source_name].capacity
            if total_count > cap:
                raise ValueError(
                    f"Tasks demand {total_count} components from '{source_name}' "
                    f"but it has capacity {cap}"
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
    )


def _parse_robot(data: dict[str, Any]) -> RobotConfig:
    return RobotConfig(
        name=data["name"],
        speed=data["speed"],
        pick_time=data["pick_time"],
        place_time=data["place_time"],
        start_position=tuple(data["start_position"]),
    )


def _parse_task(data: dict[str, Any]) -> Task:
    return Task(
        type=data["type"],
        source=data["source"],
        destination=data["destination"],
        count=data["count"],
        robot=data["robot"],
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
    )
