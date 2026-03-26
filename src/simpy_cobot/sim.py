from __future__ import annotations

import logging
from dataclasses import dataclass

import simpy

from .models import (
    Entity,
    Event,
    EventLog,
    Pipeline,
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


def _do_trip(env: simpy.Environment, robot_state: RobotState,
             robot_config: RobotConfig, source_entity: Entity,
             dest_entity: Entity, fwd_waypoints: list[Position],
             ret_waypoints: list[Position], event_log: EventLog,
             prev_entity: Entity | None = None, component_id: int = 0):
    """Execute one pick-travel-place cycle.

    Moves to source (using ret_waypoints if prev_entity, fwd_waypoints
    for first-from-free-space), logs pick, waits pick_time, moves to dest
    (using fwd_waypoints), logs place, waits place_time.
    """
    # Move to source
    if fwd_waypoints and prev_entity is not None:
        yield from _move_via_waypoints(
            env, robot_state, ret_waypoints, source_entity, robot_config,
            robot_config.name, event_log, from_entity=prev_entity,
        )
    elif fwd_waypoints and prev_entity is None:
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
    if fwd_waypoints:
        yield from _move_via_waypoints(
            env, robot_state, fwd_waypoints, dest_entity, robot_config,
            robot_config.name, event_log, from_entity=source_entity,
        )
    else:
        yield from _move(env, robot_state, dest_entity, robot_config,
                         robot_config.name, event_log, from_entity=source_entity)
    # Place
    event_log.append(Event(env.now, robot_config.name, "place",
                           dest_entity.name, component_id))
    yield env.timeout(robot_config.place_time)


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
            yield from _do_trip(env, robot_state, robot_config,
                                source_entity, dest_entity,
                                fwd_wps, ret_wps, event_log,
                                prev_entity, component_id)
            prev_entity = dest_entity


def buffered_task_process(env: simpy.Environment, robot_resource: simpy.Resource,
                          robot_state: RobotState, robot_config: RobotConfig,
                          source_entity: Entity, dest_entity: Entity,
                          task: Task, event_log: EventLog,
                          source_buffer: simpy.Container | None = None,
                          dest_buffer: simpy.Container | None = None):
    """Like task_process but with SimPy Container synchronization.

    source_buffer: yield buffer.get(1) before pick (wait for upstream delivery).
    dest_buffer: yield buffer.put(1) after place (signal downstream can proceed).
    """
    fwd_wps = task.waypoints
    ret_wps = list(reversed(task.waypoints))

    with robot_resource.request() as req:
        yield req
        prev_entity: Entity | None = None
        for component_id in range(task.count):
            if source_buffer is not None:
                yield source_buffer.get(1)
            yield from _do_trip(env, robot_state, robot_config,
                                source_entity, dest_entity,
                                fwd_wps, ret_wps, event_log,
                                prev_entity, component_id)
            prev_entity = dest_entity
            if dest_buffer is not None:
                yield dest_buffer.put(1)


def pipeline_process(env: simpy.Environment, pipeline: Pipeline,
                     config: ScenarioConfig,
                     entity_by_name: dict[str, Entity],
                     robot_by_name: dict[str, RobotConfig],
                     robot_resources: dict[str, simpy.Resource],
                     robot_states: dict[str, RobotState],
                     event_log: EventLog) -> None:
    """Orchestrate a sequential pipeline using SimPy Containers.

    Creates containers for intermediate stages and spawns buffered task
    processes for each stage's tasks. This is a regular function, not a
    generator -- it calls env.process() internally.
    """
    buffers: dict[str, simpy.Container] = {}
    for stage_name in pipeline.stages[1:-1]:
        entity = entity_by_name[stage_name]
        buffers[stage_name] = simpy.Container(env, capacity=entity.capacity)

    pipeline_tasks = [t for t in config.tasks if t.pipeline == pipeline.name]

    for task in pipeline_tasks:
        src = entity_by_name[task.source]
        dst = entity_by_name[task.destination]
        rc = robot_by_name[task.robot]

        source_buf = buffers.get(task.source)
        dest_buf = buffers.get(task.destination)

        env.process(buffered_task_process(
            env, robot_resources[task.robot], robot_states[task.robot],
            rc, src, dst, task, event_log,
            source_buffer=source_buf, dest_buffer=dest_buf,
        ))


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

    pipeline_names = {p.name for p in config.pipelines}
    standalone_tasks = [t for t in config.tasks if t.pipeline not in pipeline_names]

    for task in standalone_tasks:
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

    for pipeline in config.pipelines:
        pipeline_process(env, pipeline, config, entity_by_name, robot_by_name,
                         robot_resources, robot_states, event_log)

    if config.run_duration is not None:
        env.run(until=config.run_duration)
    else:
        env.run()

    if len(event_log) > _EVENT_WARN_THRESHOLD:
        log.warning("Event log has %d entries (threshold: %d)", len(event_log), _EVENT_WARN_THRESHOLD)

    return event_log
