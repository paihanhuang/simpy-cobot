"""Interactive waypoint editor with multi-robot support."""
from __future__ import annotations

import copy
import json
import math

from ..models import ScenarioConfig, RobotConfig, Task, distance
from . import ROBOT_COLORS


class EditMode:
    """Multi-robot waypoint editor.

    Controls:
    - Click: add waypoint to active robot's route
    - Drag: move existing waypoint
    - Right-click: remove nearest waypoint
    - 1-9: select active robot
    - W + click: add new worker
    - Enter: run simulation
    - S: save config
    """

    def __init__(self, fig, ax, cfg: ScenarioConfig, config_path: str,
                 speed: float, on_run_callback):
        self.fig = fig
        self.ax = ax
        self.cfg = cfg
        self.config_path = config_path
        self.speed = speed
        self.on_run_callback = on_run_callback

        # Per-robot state: list of dicts with keys: robot, task, waypoints, color
        self.workers = []
        entity_by_name = {e.name: e for e in cfg.entities}
        for i, robot in enumerate(cfg.robots):
            # Find this robot's task
            task = next((t for t in cfg.tasks if t.robot == robot.name), None)
            self.workers.append({
                "robot": robot,
                "task": task,
                "waypoints": list(task.waypoints) if task else [],
                "color": ROBOT_COLORS[i % len(ROBOT_COLORS)],
                "src": entity_by_name.get(task.source) if task else None,
                "dst": entity_by_name.get(task.destination) if task else None,
            })

        self.active_idx = 0
        self._adding_worker = False

        # Drawing elements
        self.path_lines = []
        self.dist_texts = []
        self.total_text = ax.text(0.5, 0.02, "", transform=ax.transAxes,
                                   ha="center", fontsize=10, color="#ecf0f1",
                                   fontfamily="monospace")

        worker_names = "  ".join(
            f"[{i+1}]{w['robot'].name}" for i, w in enumerate(self.workers)
        )
        self.help_text = ax.text(
            0.5, 0.95,
            f"EDIT: Click=waypoint | Right-click=remove | W=add worker | 1-9=select | Enter=Run | S=Save\n"
            f"Workers: {worker_names}",
            transform=ax.transAxes, ha="center", fontsize=8,
            color="#f39c12", fontfamily="monospace",
            bbox=dict(boxstyle="round,pad=0.3", facecolor="#1a1a2e", edgecolor="#f39c12", alpha=0.9),
        )

        # Init path lines per worker
        for w in self.workers:
            line, = ax.plot([], [], "o--", color=w["color"], linewidth=2,
                            markersize=10, markeredgecolor="white",
                            markeredgewidth=1.5, alpha=0.8, zorder=4)
            self.path_lines.append(line)

        self._dragging = None
        self._drag_threshold = 0.8

        self._cid_press = fig.canvas.mpl_connect("button_press_event", self._on_press)
        self._cid_release = fig.canvas.mpl_connect("button_release_event", self._on_release)
        self._cid_motion = fig.canvas.mpl_connect("motion_notify_event", self._on_motion)
        self._cid_key = fig.canvas.mpl_connect("key_press_event", self._on_key)

        self._update_all_paths()

    def _find_nearest_wp(self, x, y):
        w = self.workers[self.active_idx]
        for i, (wx, wy) in enumerate(w["waypoints"]):
            if abs(wx - x) < self._drag_threshold and abs(wy - y) < self._drag_threshold:
                return i
        return None

    def _on_press(self, event):
        if event.inaxes != self.ax or event.xdata is None:
            return

        if self._adding_worker:
            self._add_worker_at(event.xdata, event.ydata)
            self._adding_worker = False
            return

        if event.button == 3:
            idx = self._find_nearest_wp(event.xdata, event.ydata)
            if idx is not None:
                self.workers[self.active_idx]["waypoints"].pop(idx)
                self._update_all_paths()
                self.fig.canvas.draw_idle()
            return

        if event.button == 1:
            idx = self._find_nearest_wp(event.xdata, event.ydata)
            if idx is not None:
                self._dragging = idx
            else:
                w = self.workers[self.active_idx]
                if w["src"] and w["dst"]:
                    insert_pos = self._best_insert(event.xdata, event.ydata)
                    w["waypoints"].insert(insert_pos, (event.xdata, event.ydata))
                    self._update_all_paths()
                    self.fig.canvas.draw_idle()

    def _on_motion(self, event):
        if self._dragging is not None and event.inaxes == self.ax and event.xdata is not None:
            self.workers[self.active_idx]["waypoints"][self._dragging] = (event.xdata, event.ydata)
            self._update_all_paths()
            self.fig.canvas.draw_idle()

    def _on_release(self, event):
        self._dragging = None

    def _best_insert(self, x, y):
        w = self.workers[self.active_idx]
        wps = w["waypoints"]
        if not wps:
            return 0
        points = [w["src"].position] + wps + [w["dst"].position]
        best_idx = len(wps)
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
            self._run()
        elif event.key in ("s", "S"):
            self._save_config()
        elif event.key in ("w", "W"):
            self._adding_worker = True
            self.help_text.set_text("Click on floor to place new worker...")
            self.fig.canvas.draw_idle()
        elif event.key and event.key.isdigit():
            idx = int(event.key) - 1
            if 0 <= idx < len(self.workers):
                self.active_idx = idx
                self._update_all_paths()
                self.fig.canvas.draw_idle()

    def _add_worker_at(self, x, y):
        """Add a new worker at the clicked position."""
        idx = len(self.workers)
        name = f"robot_{idx + 1}"
        color = ROBOT_COLORS[idx % len(ROBOT_COLORS)]

        # Use same source/dest as first worker, split components
        ref = self.workers[0] if self.workers else None
        src = ref["src"] if ref else None
        dst = ref["dst"] if ref else None

        robot = RobotConfig(name=name, speed=1.0, pick_time=2.0, place_time=2.0,
                            start_position=(x, y), width=0.5, height=0.5)

        # Split work: redistribute counts evenly
        if src and dst:
            total_count = sum(
                w["task"].count for w in self.workers if w["task"] and w["task"].source == src.name
            )
            n_workers = len(self.workers) + 1
            for i, w in enumerate(self.workers):
                if w["task"] and w["task"].source == src.name:
                    w["task"] = Task(w["task"].type, w["task"].source, w["task"].destination,
                                     math.ceil(total_count / n_workers) if i == 0 else total_count // n_workers,
                                     w["task"].robot, w["task"].waypoints)

            new_count = total_count // n_workers
            task = Task("move_components", src.name, dst.name, new_count, name)
        else:
            task = None

        self.workers.append({
            "robot": robot,
            "task": task,
            "waypoints": [],
            "color": color,
            "src": src,
            "dst": dst,
        })

        # Draw start position
        rw = robot.width if robot.width > 0 else 0.6
        rh = robot.height if robot.height > 0 else 0.6
        import matplotlib.pyplot as plt
        self.ax.add_patch(plt.Rectangle((x - rw/2, y - rh/2), rw, rh,
                                         facecolor=color, edgecolor="white", linewidth=1.5, alpha=0.4, zorder=2))
        self.ax.text(x, y + rh/2 + 0.2, name, ha="center", fontsize=7, color=color, alpha=0.6)

        line, = self.ax.plot([], [], "o--", color=color, linewidth=2,
                              markersize=10, markeredgecolor="white",
                              markeredgewidth=1.5, alpha=0.8, zorder=4)
        self.path_lines.append(line)

        self.active_idx = len(self.workers) - 1
        self._update_help()
        self._update_all_paths()
        self.fig.canvas.draw_idle()

    def _update_help(self):
        worker_names = "  ".join(
            f"{'>' if i == self.active_idx else ' '}[{i+1}]{w['robot'].name}"
            for i, w in enumerate(self.workers)
        )
        self.help_text.set_text(
            f"EDIT: Click=waypoint | Right-click=remove | W=add worker | 1-9=select | Enter=Run | S=Save\n"
            f"Workers: {worker_names}"
        )

    def _update_all_paths(self):
        for t in self.dist_texts:
            t.remove()
        self.dist_texts.clear()

        self._update_help()

        for i, w in enumerate(self.workers):
            src, dst = w["src"], w["dst"]
            if not src or not dst:
                self.path_lines[i].set_data([], [])
                continue

            points = [src.position] + w["waypoints"] + [dst.position]
            xs = [p[0] for p in points]
            ys = [p[1] for p in points]
            alpha = 0.9 if i == self.active_idx else 0.3
            self.path_lines[i].set_data(xs, ys)
            self.path_lines[i].set_alpha(alpha)

            if i == self.active_idx:
                total = 0.0
                for j in range(len(points) - 1):
                    d = distance(points[j], points[j + 1])
                    total += d
                    mx = (points[j][0] + points[j + 1][0]) / 2
                    my = (points[j][1] + points[j + 1][1]) / 2
                    t = self.ax.text(mx, my + 0.4, f"{d:.1f}", ha="center", fontsize=7,
                                      color=w["color"], alpha=0.7, zorder=4)
                    self.dist_texts.append(t)

                straight = distance(src.position, dst.position)
                count_str = f"  |  Count: {w['task'].count}" if w["task"] else ""
                info = f"[{w['robot'].name}] Path: {total:.1f}  |  Straight: {straight:.1f}{count_str}"
                self.total_text.set_text(info)

    def _disconnect(self):
        self.fig.canvas.mpl_disconnect(self._cid_press)
        self.fig.canvas.mpl_disconnect(self._cid_release)
        self.fig.canvas.mpl_disconnect(self._cid_motion)
        self.fig.canvas.mpl_disconnect(self._cid_key)

    def _save_config(self):
        robots = []
        tasks = []
        for w in self.workers:
            r = w["robot"]
            robots.append({
                "name": r.name, "speed": r.speed,
                "pick_time": r.pick_time, "place_time": r.place_time,
                "start_position": [round(r.start_position[0], 2), round(r.start_position[1], 2)],
                "width": r.width, "height": r.height,
            })
            if w["task"]:
                t = w["task"]
                td = {"type": t.type, "source": t.source, "destination": t.destination,
                      "count": t.count, "robot": t.robot}
                if w["waypoints"]:
                    td["waypoints"] = [[round(x, 2), round(y, 2)] for x, y in w["waypoints"]]
                tasks.append(td)

        with open(self.config_path) as f:
            data = json.load(f)
        data["robots"] = robots
        data["tasks"] = tasks
        with open(self.config_path, "w") as f:
            json.dump(data, f, indent=2)
            f.write("\n")
        self.total_text.set_text(f"Saved to {self.config_path}")
        self.fig.canvas.draw_idle()

    def _run(self):
        self.help_text.set_text("SIMULATING...")
        self.fig.canvas.draw_idle()

        cfg = copy.deepcopy(self.cfg)
        cfg.robots = [w["robot"] for w in self.workers]
        cfg.tasks = [
            Task(w["task"].type, w["task"].source, w["task"].destination,
                 w["task"].count, w["task"].robot, list(w["waypoints"]))
            for w in self.workers if w["task"]
        ]

        for line in self.path_lines:
            line.set_data([], [])
        for t in self.dist_texts:
            t.remove()
        self.dist_texts.clear()

        self.on_run_callback(cfg, self.total_text, self.help_text)
