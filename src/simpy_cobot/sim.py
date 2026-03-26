from __future__ import annotations

import logging
from dataclasses import dataclass

import simpy

from .models import (
    Entity,
    Event,
    EventLog,
    Position,
    RobotConfig,
    ScenarioConfig,
    Task,
    depart_distance,
    distance,
    effective_distance,
)

log = logging.getLogger(__name__)

_EVENT_WARN_THRESHOLD = 100_000


@dataclass
class RobotState:
    current_position: tuple[float, float]


def _move(env: simpy.Environment, state: RobotState, target_entity: Entity,
          robot_config: RobotConfig, robot_name: str, event_log: EventLog,
          from_entity: Entity | None = None):
    d = effective_distance(
        state.current_position, target_entity.position,
        to_entity=target_entity, robot=robot_config, from_entity=from_entity,
    )
    travel_time = d / robot_config.speed if d > 0 else 0.0
    event_log.append(Event(env.now, robot_name, "depart", target_entity.name))
    if travel_time > 0:
        yield env.timeout(travel_time)
    state.current_position = target_entity.position
    event_log.append(Event(env.now, robot_name, "arrive", target_entity.name))


def _move_via_waypoints(
    env: simpy.Environment,
    state: RobotState,
    waypoints: list[Position],
    target_entity: Entity,
    robot_config: RobotConfig,
    robot_name: str,
    event_log: EventLog,
    from_entity: Entity | None = None,
):
    """Travel through waypoints to target entity. Standalone generator.

    Emits exactly one depart event at start and one arrive event at end.
    Intermediate waypoints affect only travel time, not the event log.

    Segment distance rules:
    - First (entity/free-space → wp1): depart_distance if from_entity, else raw distance
    - Middle (wp → wp): raw Euclidean distance
    - Last (wp_n → target entity): effective_distance with from_entity=None
    """
    event_log.append(Event(env.now, robot_name, "depart", target_entity.name))

    origin = state.current_position
    speed = robot_config.speed

    # First segment: origin → waypoints[0]
    if from_entity is not None:
        d = depart_distance(origin, waypoints[0], from_entity, robot_config)
    else:
        d = distance(origin, waypoints[0])
    if d > 0:
        yield env.timeout(d / speed)
    state.current_position = waypoints[0]

    # Middle segments: wp[i] → wp[i+1]
    for i in range(len(waypoints) - 1):
        d = distance(waypoints[i], waypoints[i + 1])
        if d > 0:
            yield env.timeout(d / speed)
        state.current_position = waypoints[i + 1]

    # Last segment: wp[-1] → target entity
    d = effective_distance(
        waypoints[-1], target_entity.position,
        to_entity=target_entity, robot=robot_config, from_entity=None,
    )
    if d > 0:
        yield env.timeout(d / speed)
    state.current_position = target_entity.position

    event_log.append(Event(env.now, robot_name, "arrive", target_entity.name))


def task_process(env: simpy.Environment, robot_resource: simpy.Resource,
                 robot_state: RobotState, robot_config: RobotConfig,
                 source_entity: Entity, dest_entity: Entity,
                 task: Task, event_log: EventLog):
    fwd_wps = task.waypoints
    ret_wps = list(reversed(task.waypoints))

    with robot_resource.request() as req:
        yield req
        prev_entity: Entity | None = None
        for component_id in range(task.count):
            # Move to source
            if fwd_wps and prev_entity is not None:
                # Return trip: dest → source via reversed waypoints
                yield from _move_via_waypoints(
                    env, robot_state, ret_wps, source_entity, robot_config,
                    robot_config.name, event_log, from_entity=prev_entity,
                )
            elif fwd_wps and prev_entity is None:
                # First trip to source from free space — no waypoints for this leg
                yield from _move(env, robot_state, source_entity, robot_config,
                                 robot_config.name, event_log, from_entity=None)
            else:
                yield from _move(env, robot_state, source_entity, robot_config,
                                 robot_config.name, event_log, from_entity=prev_entity)
            # Pick
            event_log.append(Event(env.now, robot_config.name, "pick",
                                   source_entity.name, component_id))
            yield env.timeout(robot_config.pick_time)
            # Move to destination
            if fwd_wps:
                yield from _move_via_waypoints(
                    env, robot_state, fwd_wps, dest_entity, robot_config,
                    robot_config.name, event_log, from_entity=source_entity,
                )
            else:
                yield from _move(env, robot_state, dest_entity, robot_config,
                                 robot_config.name, event_log, from_entity=source_entity)
            # Place
            event_log.append(Event(env.now, robot_config.name, "place",
                                   dest_entity.name, component_id))
            yield env.timeout(robot_config.place_time)
            prev_entity = dest_entity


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
            robot_config=rc,
            source_entity=source,
            dest_entity=dest,
            task=task,
            event_log=event_log,
        ))

    if config.run_duration is not None:
        env.run(until=config.run_duration)
    else:
        env.run()

    if len(event_log) > _EVENT_WARN_THRESHOLD:
        log.warning("Event log has %d entries (threshold: %d)", len(event_log), _EVENT_WARN_THRESHOLD)

    return event_log
