"""Multi-robot animation playback."""
from __future__ import annotations

import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation

from ..models import ScenarioConfig, distance
from ..sim import run_simulation
from ..metrics import compute_metrics
from .keyframes import build_keyframes
from . import ROBOT_COLORS


STATE_COLORS = {
    "idle": "#95a5a6", "traveling": "{color}",
    "picking": "#f1c40f", "picked": "#f1c40f",
    "placing": "#e67e22", "placed": "#e67e22",
}


def play_animation(fig, ax, cfg: ScenarioConfig, total_text, help_text,
                   speed_multiplier: float = 10.0, on_done=None):
    """Run simulation and animate all robots concurrently.

    Returns a callable that stops the animation when invoked.
    *on_done* is called (no args) when the animation finishes naturally.
    """
    log = run_simulation(cfg)
    metrics = compute_metrics(log, cfg)

    tracks = build_keyframes(log, cfg)
    total_time = metrics.total_time
    fps = 30
    frame_dt = speed_multiplier / fps

    # Draw static waypoint paths
    for i, task in enumerate(cfg.tasks):
        if task.waypoints:
            src = next(e for e in cfg.entities if e.name == task.source)
            dst = next(e for e in cfg.entities if e.name == task.destination)
            path_pts = [src.position] + task.waypoints + [dst.position]
            robot_idx = next((j for j, r in enumerate(cfg.robots) if r.name == task.robot), 0)
            color = ROBOT_COLORS[robot_idx % len(ROBOT_COLORS)]
            ax.plot([p[0] for p in path_pts], [p[1] for p in path_pts],
                    "o--", color=color, alpha=0.2, markersize=4, linewidth=1, zorder=1)

    # Per-robot visual elements
    robot_visuals = {}
    for i, robot in enumerate(cfg.robots):
        color = ROBOT_COLORS[i % len(ROBOT_COLORS)]
        rw = robot.width if robot.width > 0 else 0.6
        rh = robot.height if robot.height > 0 else 0.6

        patch = plt.Rectangle((0, 0), rw, rh, facecolor=color, edgecolor="white",
                               linewidth=2, alpha=0.9, zorder=5)
        ax.add_patch(patch)
        label = ax.text(0, 0, f"R{i+1}", ha="center", va="center",
                         fontsize=8, color="white", fontweight="bold", zorder=6)
        trail_x, trail_y = [], []
        trail, = ax.plot([], [], "-", color=color, alpha=0.3, linewidth=1, zorder=1)

        robot_visuals[robot.name] = {
            "patch": patch, "label": label, "trail": trail,
            "trail_x": trail_x, "trail_y": trail_y,
            "rw": rw, "rh": rh, "color": color,
        }

    # Shared UI
    entity_cap = {e.name: e.capacity for e in cfg.entities}
    total_components = sum(t.count for t in cfg.tasks)

    time_text = ax.text(0.02, 0.97, "", transform=ax.transAxes,
                         fontsize=11, color="#ecf0f1", fontweight="bold",
                         verticalalignment="top", fontfamily="monospace")
    progress_text = ax.text(0.98, 0.97, "", transform=ax.transAxes,
                             fontsize=10, color="#ecf0f1",
                             verticalalignment="top", ha="right", fontfamily="monospace")

    tp_bar_bg = plt.Rectangle((0.0, -2.5), cfg.floor_width, 0.6,
                                facecolor="#333333", edgecolor="#555555", linewidth=1, zorder=2)
    ax.add_patch(tp_bar_bg)
    tp_bar = plt.Rectangle((0.0, -2.5), 0, 0.6,
                             facecolor="#2ecc71", edgecolor=None, alpha=0.8, zorder=3)
    ax.add_patch(tp_bar)

    # Metrics summary
    info_parts = [f"Time: {metrics.total_time:.0f}", f"Throughput: {metrics.throughput:.4f}"]
    for rname, rm in metrics.robot_metrics.items():
        info_parts.append(f"{rname}: util={rm.utilization:.0%}")
    for pname, pm in metrics.pipeline_metrics.items():
        info_parts.append(f"{pname}: bottleneck={pm.bottleneck_stage}")
        for sname, stp in zip(pm.stage_names, pm.stage_throughputs):
            info_parts.append(f"{sname}={stp:.4f}")
    total_text.set_text("  |  ".join(info_parts))
    help_text.set_text("PLAYING — Press Q to quit")

    # Count place events for progress
    place_events_sorted = sorted(
        [e for e in log if e.event_type == "place"],
        key=lambda e: e.timestamp
    )
    place_times = [e.timestamp for e in place_events_sorted]

    def get_state_at(keyframes, t):
        if not keyframes:
            return (0, 0, "idle")
        if t <= keyframes[0][0]:
            return keyframes[0][1], keyframes[0][2], keyframes[0][3]
        if t >= keyframes[-1][0]:
            return keyframes[-1][1], keyframes[-1][2], keyframes[-1][3]
        lo, hi = 0, len(keyframes) - 1
        while lo < hi - 1:
            mid = (lo + hi) // 2
            if keyframes[mid][0] <= t:
                lo = mid
            else:
                hi = mid
        kf0 = keyframes[lo]
        kf1 = keyframes[hi]
        if kf1[0] == kf0[0]:
            return kf1[1], kf1[2], kf1[3]
        frac = (t - kf0[0]) / (kf1[0] - kf0[0])
        x = kf0[1] + frac * (kf1[1] - kf0[1])
        y = kf0[2] + frac * (kf1[2] - kf0[2])
        return x, y, kf1[3]

    def update(frame):
        t = frame * frame_dt
        if t > total_time:
            t = total_time

        for rname, vis in robot_visuals.items():
            kf = tracks.get(rname, [])
            x, y, state = get_state_at(kf, t)

            vis["patch"].set_xy((x - vis["rw"]/2, y - vis["rh"]/2))
            vis["label"].set_position((x, y))
            vis["trail_x"].append(x)
            vis["trail_y"].append(y)
            vis["trail"].set_data(vis["trail_x"], vis["trail_y"])

            if state in ("picking", "picked"):
                vis["patch"].set_facecolor("#f1c40f")
            elif state in ("placing", "placed"):
                vis["patch"].set_facecolor("#e67e22")
            else:
                vis["patch"].set_facecolor(vis["color"])

        time_text.set_text(f"t = {t:>7.1f} / {total_time:.0f}")

        # Count completed components up to time t
        done = sum(1 for pt in place_times if pt <= t)
        progress_text.set_text(f"Moved: {done} / {total_components}")
        frac = done / total_components if total_components > 0 else 0
        tp_bar.set_width(cfg.floor_width * frac)

        if frame >= total_frames - 1 and on_done is not None:
            on_done()

        return ()

    total_frames = int(total_time / frame_dt) + 1
    anim = FuncAnimation(fig, update, frames=total_frames,
                          interval=1000 / fps, blit=False, repeat=False)
    # Keep reference
    fig._anim = anim
    fig.canvas.draw_idle()

    def stop():
        """Stop the animation and clean up."""
        anim.event_source.stop()

    return stop
