"""Live animation of a simpy-cobot simulation run."""

import sys
import matplotlib
matplotlib.use("TkAgg")
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from matplotlib.animation import FuncAnimation

from simpy_cobot.models import load_config, distance
from simpy_cobot.sim import run_simulation
from simpy_cobot.metrics import compute_metrics


def animate_scenario(config_path, speed_multiplier=1.0):
    cfg = load_config(config_path)
    log = run_simulation(cfg)
    metrics = compute_metrics(log, cfg)

    entity_pos = {e.name: e.position for e in cfg.entities}
    entity_cap = {e.name: e.capacity for e in cfg.entities}
    robot = cfg.robots[0]

    # Build keyframes: list of (time, robot_x, robot_y, state, source_count, dest_count)
    keyframes = []
    src_name = cfg.tasks[0].source
    dst_name = cfg.tasks[0].destination
    src_count = entity_cap[src_name]
    dst_count = 0

    # Initial state
    rx, ry = robot.start_position
    keyframes.append((0.0, rx, ry, "idle", src_count, dst_count, None))

    i = 0
    while i < len(log):
        e = log[i]
        if e.event_type == "depart":
            # Next event should be arrive
            if i + 1 < len(log) and log[i + 1].event_type == "arrive":
                arrive = log[i + 1]
                target = entity_pos[arrive.entity_name]
                # Interpolate movement
                t_start = e.timestamp
                t_end = arrive.timestamp
                start_pos = keyframes[-1][1:3] if keyframes else (rx, ry)
                if t_end > t_start:
                    steps = max(2, int((t_end - t_start) * 2))
                    for s in range(steps + 1):
                        frac = s / steps
                        t = t_start + frac * (t_end - t_start)
                        x = start_pos[0] + frac * (target[0] - start_pos[0])
                        y = start_pos[1] + frac * (target[1] - start_pos[1])
                        keyframes.append((t, x, y, "traveling", src_count, dst_count, e.component_id))
                else:
                    keyframes.append((t_start, target[0], target[1], "traveling", src_count, dst_count, e.component_id))
                i += 2
                continue
        elif e.event_type == "pick":
            src_count -= 1
            pos = keyframes[-1][1:3]
            keyframes.append((e.timestamp, pos[0], pos[1], "picking", src_count, dst_count, e.component_id))
            # Hold for pick_time
            keyframes.append((e.timestamp + robot.pick_time, pos[0], pos[1], "picked", src_count, dst_count, e.component_id))
        elif e.event_type == "place":
            dst_count += 1
            pos = keyframes[-1][1:3]
            keyframes.append((e.timestamp, pos[0], pos[1], "placing", src_count, dst_count, e.component_id))
            keyframes.append((e.timestamp + robot.place_time, pos[0], pos[1], "placed", src_count, dst_count, e.component_id))
        i += 1

    total_time = metrics.total_time
    fps = 30
    frame_dt = speed_multiplier / fps

    # Setup figure
    fig, ax = plt.subplots(figsize=(10, 6))
    fig.patch.set_facecolor("#1a1a2e")
    ax.set_facecolor("#16213e")

    ax.set_xlim(-2, cfg.floor_width + 2)
    ax.set_ylim(-3, cfg.floor_height + 2)
    ax.set_aspect("equal")
    ax.grid(True, alpha=0.1, color="white")
    ax.tick_params(colors="#888888")
    for spine in ax.spines.values():
        spine.set_color("#333333")

    # Floor boundary
    floor_rect = plt.Rectangle((0, 0), cfg.floor_width, cfg.floor_height,
                                fill=False, edgecolor="#444444", linewidth=2, linestyle="--")
    ax.add_patch(floor_rect)

    # Static shelves
    shelf_patches = {}
    shelf_labels = {}
    shelf_count_texts = {}
    for entity in cfg.entities:
        x, y = entity.position
        w = entity.width if entity.width > 0 else 2.0
        h = entity.height if entity.height > 0 else 1.2
        color = "#4a90d9" if entity.capacity > 0 else "#d94a4a"
        rect = plt.Rectangle((x - w/2, y - h/2), w, h,
                               facecolor=color, edgecolor="white", linewidth=1.5, alpha=0.9, zorder=2)
        ax.add_patch(rect)
        shelf_patches[entity.name] = rect
        ax.text(x, y + h/2 + 0.3, entity.name, ha="center", va="bottom",
                fontsize=9, color="#cccccc", fontweight="bold", zorder=3)
        count_text = ax.text(x, y, "", ha="center", va="center",
                              fontsize=14, color="white", fontweight="bold", zorder=3)
        shelf_count_texts[entity.name] = count_text

    # Robot marker (rectangle with actual dimensions)
    rw = robot.width if robot.width > 0 else 0.6
    rh = robot.height if robot.height > 0 else 0.6
    robot_patch = plt.Rectangle((0, 0), rw, rh,
                                 facecolor="#2ecc71", edgecolor="white", linewidth=2,
                                 alpha=0.9, zorder=5)
    ax.add_patch(robot_patch)
    robot_label = ax.text(0, 0, "R", ha="center", va="center",
                           fontsize=9, color="white", fontweight="bold", zorder=6)
    # Keep robot_dot for trail tracking (invisible)
    robot_dot, = ax.plot([], [], "o", color="#2ecc71", markersize=0, zorder=0)

    # Trail
    trail_x, trail_y = [], []
    trail_line, = ax.plot([], [], "-", color="#2ecc71", alpha=0.3, linewidth=1, zorder=1)

    # Component being carried
    carried_dot, = ax.plot([], [], "s", color="#f1c40f", markersize=8,
                            markeredgecolor="white", markeredgewidth=1, zorder=5)

    # Status texts
    time_text = ax.text(0.02, 0.97, "", transform=ax.transAxes,
                         fontsize=11, color="#ecf0f1", fontweight="bold",
                         verticalalignment="top", fontfamily="monospace")
    status_text = ax.text(0.02, 0.89, "", transform=ax.transAxes,
                           fontsize=10, color="#f39c12",
                           verticalalignment="top", fontfamily="monospace")
    progress_text = ax.text(0.98, 0.97, "", transform=ax.transAxes,
                             fontsize=10, color="#ecf0f1",
                             verticalalignment="top", ha="right", fontfamily="monospace")

    # Throughput bar
    tp_bar_bg = plt.Rectangle((0.0, -2.5), cfg.floor_width, 0.6,
                                facecolor="#333333", edgecolor="#555555", linewidth=1, zorder=2)
    ax.add_patch(tp_bar_bg)
    tp_bar = plt.Rectangle((0.0, -2.5), 0, 0.6,
                             facecolor="#2ecc71", edgecolor=None, alpha=0.8, zorder=3)
    ax.add_patch(tp_bar)
    ax.text(cfg.floor_width / 2, -1.7, "Progress", ha="center", fontsize=8, color="#888888")

    title = ax.set_title(cfg.name, fontsize=13, fontweight="bold", color="#ecf0f1", pad=10)

    carrying = [False]

    def get_state_at(t):
        """Interpolate keyframe state at time t."""
        if not keyframes:
            return (0, 0, "idle", 0, 0, None)
        if t <= keyframes[0][0]:
            kf = keyframes[0]
            return kf[1], kf[2], kf[3], kf[4], kf[5], kf[6]
        if t >= keyframes[-1][0]:
            kf = keyframes[-1]
            return kf[1], kf[2], kf[3], kf[4], kf[5], kf[6]
        # Binary search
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
            return kf1[1], kf1[2], kf1[3], kf1[4], kf1[5], kf1[6]
        frac = (t - kf0[0]) / (kf1[0] - kf0[0])
        x = kf0[1] + frac * (kf1[1] - kf0[1])
        y = kf0[2] + frac * (kf1[2] - kf0[2])
        return x, y, kf1[3], kf1[4], kf1[5], kf1[6]

    def update(frame):
        t = frame * frame_dt
        if t > total_time:
            t = total_time

        x, y, state, s_count, d_count, comp_id = get_state_at(t)

        # Robot position (rectangle centered on x, y)
        robot_patch.set_xy((x - rw/2, y - rh/2))
        robot_dot.set_data([x], [y])
        robot_label.set_position((x, y))

        # Trail
        trail_x.append(x)
        trail_y.append(y)
        trail_line.set_data(trail_x, trail_y)

        # Carrying indicator
        if state in ("picked", "traveling") and carrying[0]:
            carried_dot.set_data([x + 0.5], [y + 0.5])
        elif state == "picking":
            carrying[0] = True
            carried_dot.set_data([], [])
        elif state in ("placing", "placed"):
            carrying[0] = False
            carried_dot.set_data([], [])
        else:
            if carrying[0]:
                carried_dot.set_data([x + 0.5], [y + 0.5])
            else:
                carried_dot.set_data([], [])

        # Shelf counts
        shelf_count_texts[src_name].set_text(str(s_count))
        shelf_count_texts[dst_name].set_text(str(d_count))

        # Color robot by state
        state_colors = {
            "idle": "#95a5a6",
            "traveling": "#2ecc71",
            "picking": "#f1c40f",
            "picked": "#f1c40f",
            "placing": "#e67e22",
            "placed": "#e67e22",
        }
        robot_patch.set_facecolor(state_colors.get(state, "#2ecc71"))

        state_labels = {
            "idle": "IDLE",
            "traveling": "TRAVELING",
            "picking": "PICKING",
            "picked": "CARRYING",
            "placing": "PLACING",
            "placed": "PLACED",
        }

        # Texts
        time_text.set_text(f"t = {t:>7.1f} / {total_time:.0f}")
        status_text.set_text(f"State: {state_labels.get(state, state)}")
        moved = entity_cap[src_name] - s_count if state != "idle" else 0
        done = d_count
        progress_text.set_text(f"Moved: {done} / {entity_cap[src_name]}")

        # Progress bar
        frac = d_count / entity_cap[src_name] if entity_cap[src_name] > 0 else 0
        tp_bar.set_width(cfg.floor_width * frac)

        return (robot_patch, robot_label, trail_line, carried_dot,
                time_text, status_text, progress_text, tp_bar)

    total_frames = int(total_time / frame_dt) + 1
    anim = FuncAnimation(fig, update, frames=total_frames,
                          interval=1000 / fps, blit=False, repeat=False)

    plt.show()


if __name__ == "__main__":
    config_path = sys.argv[1] if len(sys.argv) > 1 else "configs/two_shelves_closer.json"
    speed = float(sys.argv[2]) if len(sys.argv) > 2 else 10.0
    print(f"Animating: {config_path} (speed: {speed}x)")
    print("Close the window to exit.")
    animate_scenario(config_path, speed_multiplier=speed)
