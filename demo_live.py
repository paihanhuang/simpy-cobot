"""Live animation with interactive waypoint editing for simpy-cobot."""

import json
import sys
import copy
import matplotlib
matplotlib.use("TkAgg")
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from matplotlib.animation import FuncAnimation

from simpy_cobot.models import load_config, distance, ScenarioConfig
from simpy_cobot.sim import run_simulation
from simpy_cobot.metrics import compute_metrics


class EditMode:
    """Interactive waypoint editor. Click to add, drag to move, right-click to remove."""

    def __init__(self, fig, ax, cfg: ScenarioConfig, config_path: str, speed: float):
        self.fig = fig
        self.ax = ax
        self.cfg = cfg
        self.config_path = config_path
        self.speed = speed

        self.task = cfg.tasks[0] if cfg.tasks else None
        self.waypoints = list(self.task.waypoints) if self.task else []

        self.src = next((e for e in cfg.entities if e.name == self.task.source), None)
        self.dst = next((e for e in cfg.entities if e.name == self.task.destination), None)

        # Drawing state
        self.wp_dots = []
        self.wp_labels = []
        self.path_line, = ax.plot([], [], "o--", color="#f39c12", linewidth=2,
                                   markersize=10, markeredgecolor="white",
                                   markeredgewidth=1.5, alpha=0.8, zorder=4)
        self.dist_texts = []
        self.total_text = ax.text(0.5, 0.02, "", transform=ax.transAxes,
                                   ha="center", fontsize=10, color="#ecf0f1",
                                   fontfamily="monospace")
        self.help_text = ax.text(0.5, 0.95, "EDIT MODE: Click=add waypoint | Drag=move | Right-click=remove | Enter=Run | S=Save",
                                  transform=ax.transAxes, ha="center", fontsize=9,
                                  color="#f39c12", fontfamily="monospace",
                                  bbox=dict(boxstyle="round,pad=0.3", facecolor="#1a1a2e", edgecolor="#f39c12", alpha=0.9))

        # Drag state
        self._dragging = None
        self._drag_threshold = 0.5

        # Connect events
        self._cid_press = fig.canvas.mpl_connect("button_press_event", self._on_press)
        self._cid_release = fig.canvas.mpl_connect("button_release_event", self._on_release)
        self._cid_motion = fig.canvas.mpl_connect("motion_notify_event", self._on_motion)
        self._cid_key = fig.canvas.mpl_connect("key_press_event", self._on_key)

        self._press_pos = None
        self._update_path()

    def _find_nearest_wp(self, x, y):
        for i, (wx, wy) in enumerate(self.waypoints):
            if abs(wx - x) < self._drag_threshold and abs(wy - y) < self._drag_threshold:
                return i
        return None

    def _on_press(self, event):
        if event.inaxes != self.ax or event.xdata is None:
            return
        self._press_pos = (event.xdata, event.ydata)
        if event.button == 1:
            idx = self._find_nearest_wp(event.xdata, event.ydata)
            if idx is not None:
                self._dragging = idx

    def _on_motion(self, event):
        if self._dragging is not None and event.inaxes == self.ax and event.xdata is not None:
            self.waypoints[self._dragging] = (event.xdata, event.ydata)
            self._update_path()
            self.fig.canvas.draw_idle()

    def _on_release(self, event):
        if event.inaxes != self.ax or event.xdata is None:
            self._dragging = None
            self._press_pos = None
            return

        if self._dragging is not None:
            self._dragging = None
            self._press_pos = None
            return

        if event.button == 3:
            # Right-click: remove nearest
            idx = self._find_nearest_wp(event.xdata, event.ydata)
            if idx is not None:
                self.waypoints.pop(idx)
                self._update_path()
                self.fig.canvas.draw_idle()
        elif event.button == 1 and self._press_pos is not None:
            # Left-click (not drag): add waypoint
            px, py = self._press_pos
            if abs(px - event.xdata) < 0.3 and abs(py - event.ydata) < 0.3:
                idx = self._find_nearest_wp(event.xdata, event.ydata)
                if idx is None:
                    # Insert in order along the path
                    insert_pos = self._best_insert_position(event.xdata, event.ydata)
                    self.waypoints.insert(insert_pos, (event.xdata, event.ydata))
                    self._update_path()
                    self.fig.canvas.draw_idle()

        self._press_pos = None

    def _best_insert_position(self, x, y):
        """Find the best position to insert a waypoint that minimizes total path length."""
        if not self.waypoints:
            return 0
        points = [self.src.position] + self.waypoints + [self.dst.position]
        best_idx = len(self.waypoints)
        best_cost = float("inf")
        for i in range(1, len(points)):
            a, b = points[i - 1], points[i]
            cost = distance(a, (x, y)) + distance((x, y), b) - distance(a, b)
            if cost < best_cost:
                best_cost = cost
                best_idx = i - 1
        return best_idx

    def _on_key(self, event):
        if event.key == "enter":
            self._disconnect()
            self._run_simulation()
        elif event.key == "s" or event.key == "S":
            self._save_config()

    def _update_path(self):
        """Redraw path line and distance labels."""
        points = [self.src.position] + self.waypoints + [self.dst.position]
        xs = [p[0] for p in points]
        ys = [p[1] for p in points]
        self.path_line.set_data(xs, ys)

        # Remove old distance texts
        for t in self.dist_texts:
            t.remove()
        self.dist_texts.clear()

        total = 0.0
        for i in range(len(points) - 1):
            d = distance(points[i], points[i + 1])
            total += d
            mx = (points[i][0] + points[i + 1][0]) / 2
            my = (points[i][1] + points[i + 1][1]) / 2
            t = self.ax.text(mx, my + 0.4, f"{d:.1f}", ha="center", fontsize=7,
                              color="#f39c12", alpha=0.7, zorder=4)
            self.dist_texts.append(t)

        straight = distance(self.src.position, self.dst.position)
        delta = ((total / straight - 1) * 100) if straight > 0 else 0
        wp_info = f"Waypoints: {len(self.waypoints)}  |  Path: {total:.1f}  |  Straight: {straight:.1f}"
        if self.waypoints:
            wp_info += f"  ({delta:+.0f}%)"
        self.total_text.set_text(wp_info)

    def _disconnect(self):
        self.fig.canvas.mpl_disconnect(self._cid_press)
        self.fig.canvas.mpl_disconnect(self._cid_release)
        self.fig.canvas.mpl_disconnect(self._cid_motion)
        self.fig.canvas.mpl_disconnect(self._cid_key)

    def _save_config(self):
        with open(self.config_path) as f:
            data = json.load(f)
        data["tasks"][0]["waypoints"] = [[round(x, 2), round(y, 2)] for x, y in self.waypoints]
        with open(self.config_path, "w") as f:
            json.dump(data, f, indent=2)
            f.write("\n")
        self.total_text.set_text(f"Saved to {self.config_path}")
        self.fig.canvas.draw_idle()

    def _run_simulation(self):
        # Update config with current waypoints
        self.help_text.set_text("SIMULATING...")
        self.fig.canvas.draw_idle()

        cfg = copy.deepcopy(self.cfg)
        if cfg.tasks:
            cfg.tasks[0].waypoints = list(self.waypoints)

        # Clear edit visuals
        self.path_line.set_data([], [])
        for t in self.dist_texts:
            t.remove()
        self.dist_texts.clear()

        play_animation(self.fig, self.ax, cfg, self.waypoints, self.speed,
                       self.config_path, self.total_text, self.help_text)


def build_keyframes(log, cfg, waypoints):
    """Build animation keyframes with waypoint-aware interpolation."""
    entity_pos = {e.name: e.position for e in cfg.entities}
    entity_cap = {e.name: e.capacity for e in cfg.entities}
    robot = cfg.robots[0]
    task = cfg.tasks[0] if cfg.tasks else None
    src_name = task.source if task else ""
    dst_name = task.destination if task else ""

    keyframes = []
    src_count = entity_cap.get(src_name, 0)
    dst_count = 0
    rx, ry = robot.start_position
    keyframes.append((0.0, rx, ry, "idle", src_count, dst_count, None))

    fwd_wps = list(waypoints)
    ret_wps = list(reversed(waypoints))

    i = 0
    trip_num = 0
    going_forward = True  # Track if this depart-arrive is fwd or return

    while i < len(log):
        e = log[i]
        if e.event_type == "depart":
            if i + 1 < len(log) and log[i + 1].event_type == "arrive":
                arrive = log[i + 1]
                t_start = e.timestamp
                t_end = arrive.timestamp
                start_pos = keyframes[-1][1:3]
                target = entity_pos[arrive.entity_name]

                # Determine which waypoints apply
                if arrive.entity_name == dst_name:
                    wps = fwd_wps
                    going_forward = True
                else:
                    wps = ret_wps
                    going_forward = False

                # Build segment chain for interpolation
                if wps and t_end > t_start:
                    chain = [start_pos] + wps + [target]
                    # Compute cumulative distances
                    seg_dists = []
                    for j in range(len(chain) - 1):
                        seg_dists.append(distance(chain[j], chain[j + 1]))
                    total_d = sum(seg_dists)

                    if total_d > 0:
                        steps = max(2, int((t_end - t_start) * 2))
                        for s in range(steps + 1):
                            frac = s / steps
                            t = t_start + frac * (t_end - t_start)
                            # Map frac to position along chain
                            target_d = frac * total_d
                            cum = 0.0
                            x, y = start_pos
                            for j in range(len(seg_dists)):
                                if cum + seg_dists[j] >= target_d:
                                    seg_frac = (target_d - cum) / seg_dists[j] if seg_dists[j] > 0 else 1.0
                                    x = chain[j][0] + seg_frac * (chain[j + 1][0] - chain[j][0])
                                    y = chain[j][1] + seg_frac * (chain[j + 1][1] - chain[j][1])
                                    break
                                cum += seg_dists[j]
                            else:
                                x, y = target
                            keyframes.append((t, x, y, "traveling", src_count, dst_count, e.component_id))
                    else:
                        keyframes.append((t_start, target[0], target[1], "traveling",
                                          src_count, dst_count, e.component_id))
                elif t_end > t_start:
                    # No waypoints — straight line
                    steps = max(2, int((t_end - t_start) * 2))
                    for s in range(steps + 1):
                        frac = s / steps
                        t = t_start + frac * (t_end - t_start)
                        x = start_pos[0] + frac * (target[0] - start_pos[0])
                        y = start_pos[1] + frac * (target[1] - start_pos[1])
                        keyframes.append((t, x, y, "traveling", src_count, dst_count, e.component_id))
                else:
                    keyframes.append((t_start, target[0], target[1], "traveling",
                                      src_count, dst_count, e.component_id))
                i += 2
                continue
        elif e.event_type == "pick":
            src_count -= 1
            pos = keyframes[-1][1:3]
            keyframes.append((e.timestamp, pos[0], pos[1], "picking", src_count, dst_count, e.component_id))
            keyframes.append((e.timestamp + robot.pick_time, pos[0], pos[1], "picked", src_count, dst_count, e.component_id))
        elif e.event_type == "place":
            dst_count += 1
            pos = keyframes[-1][1:3]
            keyframes.append((e.timestamp, pos[0], pos[1], "placing", src_count, dst_count, e.component_id))
            keyframes.append((e.timestamp + robot.place_time, pos[0], pos[1], "placed", src_count, dst_count, e.component_id))
        i += 1

    return keyframes


def play_animation(fig, ax, cfg, waypoints, speed_multiplier, config_path, total_text, help_text):
    """Run simulation and animate with waypoint-aware interpolation."""
    log = run_simulation(cfg)
    metrics = compute_metrics(log, cfg)
    robot = cfg.robots[0]
    task = cfg.tasks[0] if cfg.tasks else None
    src_name = task.source if task else ""
    dst_name = task.destination if task else ""
    entity_cap = {e.name: e.capacity for e in cfg.entities}

    keyframes = build_keyframes(log, cfg, waypoints)

    total_time = metrics.total_time
    fps = 30
    frame_dt = speed_multiplier / fps

    # Draw waypoint path (static, behind animation)
    if waypoints:
        src_pos = next(e.position for e in cfg.entities if e.name == src_name)
        dst_pos = next(e.position for e in cfg.entities if e.name == dst_name)
        path_pts = [src_pos] + waypoints + [dst_pos]
        ax.plot([p[0] for p in path_pts], [p[1] for p in path_pts],
                "o--", color="#f39c12", alpha=0.3, markersize=6, linewidth=1.5, zorder=1)

    # Robot marker
    rw = robot.width if robot.width > 0 else 0.6
    rh = robot.height if robot.height > 0 else 0.6
    robot_patch = plt.Rectangle((0, 0), rw, rh,
                                 facecolor="#2ecc71", edgecolor="white", linewidth=2,
                                 alpha=0.9, zorder=5)
    ax.add_patch(robot_patch)
    robot_label = ax.text(0, 0, "R", ha="center", va="center",
                           fontsize=9, color="white", fontweight="bold", zorder=6)

    trail_x, trail_y = [], []
    trail_line, = ax.plot([], [], "-", color="#2ecc71", alpha=0.3, linewidth=1, zorder=1)
    carried_dot, = ax.plot([], [], "s", color="#f1c40f", markersize=8,
                            markeredgecolor="white", markeredgewidth=1, zorder=5)

    time_text = ax.text(0.02, 0.97, "", transform=ax.transAxes,
                         fontsize=11, color="#ecf0f1", fontweight="bold",
                         verticalalignment="top", fontfamily="monospace")
    status_text = ax.text(0.02, 0.89, "", transform=ax.transAxes,
                           fontsize=10, color="#f39c12",
                           verticalalignment="top", fontfamily="monospace")
    progress_text = ax.text(0.98, 0.97, "", transform=ax.transAxes,
                             fontsize=10, color="#ecf0f1",
                             verticalalignment="top", ha="right", fontfamily="monospace")

    shelf_count_texts = {}
    for entity in cfg.entities:
        x, y = entity.position
        t = ax.text(x, y, "", ha="center", va="center",
                     fontsize=14, color="white", fontweight="bold", zorder=3)
        shelf_count_texts[entity.name] = t

    tp_bar_bg = plt.Rectangle((0.0, -2.5), cfg.floor_width, 0.6,
                                facecolor="#333333", edgecolor="#555555", linewidth=1, zorder=2)
    ax.add_patch(tp_bar_bg)
    tp_bar = plt.Rectangle((0.0, -2.5), 0, 0.6,
                             facecolor="#2ecc71", edgecolor=None, alpha=0.8, zorder=3)
    ax.add_patch(tp_bar)

    # Show metrics
    straight_d = distance(
        next(e.position for e in cfg.entities if e.name == src_name),
        next(e.position for e in cfg.entities if e.name == dst_name),
    )
    rm = list(metrics.robot_metrics.values())[0]
    info = f"Time: {metrics.total_time:.0f}  |  Throughput: {metrics.throughput:.4f}  |  Travel: {rm.distance_traveled:.1f}"
    if waypoints:
        info += f"  |  Straight: {straight_d:.1f}"
    total_text.set_text(info)
    help_text.set_text("PLAYING — Press E to edit, Q to quit")

    carrying = [False]
    edit_requested = [False]

    def on_key(event):
        if event.key == "e":
            edit_requested[0] = True
        elif event.key == "q":
            plt.close(fig)

    cid_key = fig.canvas.mpl_connect("key_press_event", on_key)

    def get_state_at(t):
        if not keyframes:
            return (0, 0, "idle", 0, 0, None)
        if t <= keyframes[0][0]:
            kf = keyframes[0]
            return kf[1], kf[2], kf[3], kf[4], kf[5], kf[6]
        if t >= keyframes[-1][0]:
            kf = keyframes[-1]
            return kf[1], kf[2], kf[3], kf[4], kf[5], kf[6]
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

    state_colors = {
        "idle": "#95a5a6", "traveling": "#2ecc71",
        "picking": "#f1c40f", "picked": "#f1c40f",
        "placing": "#e67e22", "placed": "#e67e22",
    }
    state_labels = {
        "idle": "IDLE", "traveling": "TRAVELING",
        "picking": "PICKING", "picked": "CARRYING",
        "placing": "PLACING", "placed": "PLACED",
    }

    def update(frame):
        if edit_requested[0]:
            anim.event_source.stop()
            return ()

        t = frame * frame_dt
        if t > total_time:
            t = total_time

        x, y, state, s_count, d_count, comp_id = get_state_at(t)

        robot_patch.set_xy((x - rw/2, y - rh/2))
        robot_label.set_position((x, y))

        trail_x.append(x)
        trail_y.append(y)
        trail_line.set_data(trail_x, trail_y)

        if state in ("picked", "traveling") and carrying[0]:
            carried_dot.set_data([x + 0.3], [y + 0.3])
        elif state == "picking":
            carrying[0] = True
            carried_dot.set_data([], [])
        elif state in ("placing", "placed"):
            carrying[0] = False
            carried_dot.set_data([], [])
        else:
            if carrying[0]:
                carried_dot.set_data([x + 0.3], [y + 0.3])
            else:
                carried_dot.set_data([], [])

        shelf_count_texts[src_name].set_text(str(s_count))
        shelf_count_texts[dst_name].set_text(str(d_count))
        robot_patch.set_facecolor(state_colors.get(state, "#2ecc71"))
        time_text.set_text(f"t = {t:>7.1f} / {total_time:.0f}")
        status_text.set_text(f"State: {state_labels.get(state, state)}")
        progress_text.set_text(f"Moved: {d_count} / {entity_cap.get(src_name, 0)}")
        frac = d_count / entity_cap.get(src_name, 1)
        tp_bar.set_width(cfg.floor_width * frac)

        return ()

    total_frames = int(total_time / frame_dt) + 1
    anim = FuncAnimation(fig, update, frames=total_frames,
                          interval=1000 / fps, blit=False, repeat=False)
    fig.canvas.draw_idle()


def launch(config_path, speed_multiplier=10.0):
    """Launch the interactive editor + animation."""
    cfg = load_config(config_path)

    fig, ax = plt.subplots(figsize=(12, 7))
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
    ax.add_patch(plt.Rectangle((0, 0), cfg.floor_width, cfg.floor_height,
                                fill=False, edgecolor="#444444", linewidth=2, linestyle="--"))

    # Static entities
    for entity in cfg.entities:
        x, y = entity.position
        w = entity.width if entity.width > 0 else 2.0
        h = entity.height if entity.height > 0 else 1.2
        color = "#4a90d9" if entity.capacity > 0 else "#d94a4a"
        ax.add_patch(plt.Rectangle((x - w/2, y - h/2), w, h,
                                    facecolor=color, edgecolor="white", linewidth=1.5, alpha=0.9, zorder=2))
        ax.text(x, y + h/2 + 0.3, entity.name, ha="center", va="bottom",
                fontsize=9, color="#cccccc", fontweight="bold", zorder=3)

    # Robot start
    robot = cfg.robots[0]
    rx, ry = robot.start_position
    rw = robot.width if robot.width > 0 else 0.6
    rh = robot.height if robot.height > 0 else 0.6
    ax.add_patch(plt.Rectangle((rx - rw/2, ry - rh/2), rw, rh,
                                facecolor="#2ecc71", edgecolor="white", linewidth=1.5, alpha=0.4, zorder=2))
    ax.text(rx, ry + rh/2 + 0.2, "start", ha="center", fontsize=7, color="#2ecc71", alpha=0.6)

    ax.set_title(cfg.name, fontsize=13, fontweight="bold", color="#ecf0f1", pad=10)

    EditMode(fig, ax, cfg, config_path, speed_multiplier)
    plt.show()


if __name__ == "__main__":
    config_path = sys.argv[1] if len(sys.argv) > 1 else "configs/two_shelves_closer.json"
    speed = float(sys.argv[2]) if len(sys.argv) > 2 else 10.0
    print(f"Interactive editor: {config_path}")
    print("Controls: Click=add waypoint | Drag=move | Right-click=remove | Enter=Run | S=Save | E=Edit | Q=Quit")
    launch(config_path, speed_multiplier=speed)
