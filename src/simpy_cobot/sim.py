from __future__ import annotations

import logging
import random
from dataclasses import dataclass

import simpy

from .models import Event, EventLog, ScenarioConfig, distance

log = logging.getLogger(__name__)

_EVENT_WARN_THRESHOLD = 100_000


@dataclass
class RobotState:
    current_position: tuple[float, float]


def _move(env: simpy.Environment, state: RobotState, target: tuple[float, float],
           speed: float, robot_name: str, entity_name: str, event_log: EventLog):
    d = distance(state.current_position, target)
    travel_time = d / speed if d > 0 else 0.0
    event_log.append(Event(env.now, robot_name, "depart", entity_name))
    if travel_time > 0:
        yield env.timeout(travel_time)
    state.current_position = target
    event_log.append(Event(env.now, robot_name, "arrive", entity_name))


def task_process(env: simpy.Environment, robot_resource: simpy.Resource,
                 robot_state: RobotState, speed: float, pick_time: float,
                 place_time: float, source_name: str, source_pos: tuple[float, float],
                 dest_name: str, dest_pos: tuple[float, float],
                 count: int, event_log: EventLog, robot_name: str):
    with robot_resource.request() as req:
        yield req
        for component_id in range(count):
            # Move to source
            yield from _move(env, robot_state, source_pos, speed, robot_name, source_name, event_log)
            # Pick
            event_log.append(Event(env.now, robot_name, "pick", source_name, component_id))
            yield env.timeout(pick_time)
            # Move to destination
            yield from _move(env, robot_state, dest_pos, speed, robot_name, dest_name, event_log)
            # Place
            event_log.append(Event(env.now, robot_name, "place", dest_name, component_id))
            yield env.timeout(place_time)


def run_simulation(config: ScenarioConfig) -> EventLog:
    env = simpy.Environment()
    event_log: EventLog = []

    entity_by_name = {e.name: e for e in config.entities}
    robot_by_name = {r.name: r for r in config.robots}

    robot_resources: dict[str, simpy.Resource] = {}
    robot_states: dict[str, RobotState] = {}
    for r in config.robots:
        robot_resources[r.name] = simpy.Resource(env, capacity=1)
        robot_states[r.name] = RobotState(current_position=r.start_position)

    for task in config.tasks:
        source = entity_by_name[task.source]
        dest = entity_by_name[task.destination]
        rc = robot_by_name[task.robot]
        env.process(task_process(
            env=env,
            robot_resource=robot_resources[task.robot],
            robot_state=robot_states[task.robot],
            speed=rc.speed,
            pick_time=rc.pick_time,
            place_time=rc.place_time,
            source_name=source.name,
            source_pos=source.position,
            dest_name=dest.name,
            dest_pos=dest.position,
            count=task.count,
            event_log=event_log,
            robot_name=rc.name,
        ))

    if config.run_duration is not None:
        env.run(until=config.run_duration)
    else:
        env.run()

    if len(event_log) > _EVENT_WARN_THRESHOLD:
        log.warning("Event log has %d entries (threshold: %d)", len(event_log), _EVENT_WARN_THRESHOLD)

    return event_log
