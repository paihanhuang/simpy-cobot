"""Keyframe generation for animation — pure logic, no GUI dependency."""
from __future__ import annotations

from ..models import ScenarioConfig, EventLog, Position, distance


def build_keyframes(
    log: EventLog,
    cfg: ScenarioConfig,
    waypoints_by_task: dict[str, list[Position]] | None = None,
) -> dict[str, list]:
    """Build per-robot keyframe tracks from an event log.

    Returns dict[robot_name, list of (time, x, y, state, src_count, dst_count, comp_id)].

    waypoints_by_task: maps "source->destination" to waypoint list for interpolation.
    If None, all travel is straight-line.
    """
    if waypoints_by_task is None:
        waypoints_by_task = {}
        for task in cfg.tasks:
            key = f"{task.source}->{task.destination}"
            if task.waypoints:
                waypoints_by_task[key] = list(task.waypoints)

    entity_pos = {e.name: e.position for e in cfg.entities}
    entity_cap = {e.name: e.capacity for e in cfg.entities}

    # Shared inventory counters (across all robots)
    src_counts: dict[str, int] = {}
    dst_counts: dict[str, int] = {}
    for e in cfg.entities:
        if e.capacity > 0:
            src_counts[e.name] = e.capacity
        else:
            dst_counts[e.name] = 0

    # Partition events by robot
    robot_events: dict[str, list] = {r.name: [] for r in cfg.robots}
    for event in log:
        if event.robot_name in robot_events:
            robot_events[event.robot_name].append(event)

    # Robot configs
    robot_cfg = {r.name: r for r in cfg.robots}

    # Task routing: which source-dest does each robot serve?
    robot_tasks: dict[str, list] = {r.name: [] for r in cfg.robots}
    for task in cfg.tasks:
        robot_tasks[task.robot].append(task)

    tracks: dict[str, list] = {}

    # Process events in global time order for correct inventory tracking
    sorted_events = sorted(log, key=lambda e: (e.timestamp, log.index(e)))

    # Pre-compute per-robot keyframes
    for robot_name, events in robot_events.items():
        rc = robot_cfg[robot_name]
        rx, ry = rc.start_position
        keyframes = [(0.0, rx, ry, "idle", 0, 0, None)]

        # Determine this robot's route waypoints
        tasks = robot_tasks.get(robot_name, [])
        fwd_wps_map: dict[str, list] = {}
        ret_wps_map: dict[str, list] = {}
        for t in tasks:
            key_fwd = f"{t.source}->{t.destination}"
            key_ret = f"{t.destination}->{t.source}"
            fwd_wps_map[key_fwd] = waypoints_by_task.get(key_fwd, [])
            ret_wps_map[key_ret] = list(reversed(fwd_wps_map[key_fwd]))

        i = 0
        while i < len(events):
            e = events[i]
            if e.event_type == "depart":
                if i + 1 < len(events) and events[i + 1].event_type == "arrive":
                    arrive = events[i + 1]
                    t_start = e.timestamp
                    t_end = arrive.timestamp
                    start_pos = keyframes[-1][1:3]
                    target = entity_pos[arrive.entity_name]

                    # Find waypoints for this leg
                    # Determine direction by depart entity name vs arrive entity name
                    key = f"{e.entity_name}->{arrive.entity_name}"
                    # depart logs the target entity, so both depart and arrive have same entity_name
                    # We need to figure out direction from context
                    wps = []
                    for fwd_key, fwd_wps in fwd_wps_map.items():
                        dst_name = fwd_key.split("->")[1]
                        if arrive.entity_name == dst_name and fwd_wps:
                            wps = fwd_wps
                            break
                    else:
                        for ret_key, ret_wps in ret_wps_map.items():
                            dst_name = ret_key.split("->")[1]
                            if arrive.entity_name == dst_name and ret_wps:
                                wps = ret_wps
                                break

                    _interpolate_travel(keyframes, start_pos, target, wps,
                                        t_start, t_end, e.component_id)
                    i += 2
                    continue
            elif e.event_type == "pick":
                pos = keyframes[-1][1:3]
                keyframes.append((e.timestamp, pos[0], pos[1], "picking", 0, 0, e.component_id))
                keyframes.append((e.timestamp + rc.pick_time, pos[0], pos[1], "picked", 0, 0, e.component_id))
            elif e.event_type == "place":
                pos = keyframes[-1][1:3]
                keyframes.append((e.timestamp, pos[0], pos[1], "placing", 0, 0, e.component_id))
                keyframes.append((e.timestamp + rc.place_time, pos[0], pos[1], "placed", 0, 0, e.component_id))
            i += 1

        tracks[robot_name] = keyframes

    # Second pass: fill in inventory counts by processing events in time order
    src_counts_live = {name: cap for name, cap in src_counts.items()}
    dst_counts_live = dict(dst_counts)

    for event in sorted_events:
        if event.event_type == "pick":
            if event.entity_name in src_counts_live:
                src_counts_live[event.entity_name] -= 1
        elif event.event_type == "place":
            if event.entity_name in dst_counts_live:
                dst_counts_live[event.entity_name] += 1

    # For simplicity in animation, we don't update per-keyframe inventory
    # (the animation uses the global count from the keyframe tuple positions 4,5
    #  but multi-robot makes this ambiguous — we'll compute it in the animator)

    return tracks


def _interpolate_travel(keyframes, start_pos, target, waypoints,
                         t_start, t_end, component_id):
    """Add interpolated keyframes for a travel segment."""
    if t_end <= t_start:
        keyframes.append((t_start, target[0], target[1], "traveling", 0, 0, component_id))
        return

    if waypoints:
        chain = [start_pos] + waypoints + [target]
        seg_dists = [distance(chain[j], chain[j + 1]) for j in range(len(chain) - 1)]
        total_d = sum(seg_dists)

        if total_d > 0:
            steps = max(2, int((t_end - t_start) * 2))
            for s in range(steps + 1):
                frac = s / steps
                t = t_start + frac * (t_end - t_start)
                target_d = frac * total_d
                cum = 0.0
                x, y = start_pos
                for j in range(len(seg_dists)):
                    if cum + seg_dists[j] >= target_d:
                        sf = (target_d - cum) / seg_dists[j] if seg_dists[j] > 0 else 1.0
                        x = chain[j][0] + sf * (chain[j + 1][0] - chain[j][0])
                        y = chain[j][1] + sf * (chain[j + 1][1] - chain[j][1])
                        break
                    cum += seg_dists[j]
                else:
                    x, y = target
                keyframes.append((t, x, y, "traveling", 0, 0, component_id))
        else:
            keyframes.append((t_start, target[0], target[1], "traveling", 0, 0, component_id))
    else:
        steps = max(2, int((t_end - t_start) * 2))
        for s in range(steps + 1):
            frac = s / steps
            t = t_start + frac * (t_end - t_start)
            x = start_pos[0] + frac * (target[0] - start_pos[0])
            y = start_pos[1] + frac * (target[1] - start_pos[1])
            keyframes.append((t, x, y, "traveling", 0, 0, component_id))
