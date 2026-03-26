"""Interactive waypoint editor with multi-robot and entity support."""
from __future__ import annotations

import copy
import json
import math

import matplotlib.pyplot as plt

from ..models import Entity, Pipeline, ScenarioConfig, RobotConfig, Task, _aabb_overlaps, distance, load_config
from . import ROBOT_COLORS
from .control_panel import CAPACITY_PRESETS
from .floor import derive_role_map

MAX_ENTITY_SLOTS = 4


class EditMode:
    """Multi-robot waypoint editor with entity management.

    Controls:
    - Click: add waypoint to active robot's route
    - Drag: move existing waypoint
    - Right-click: remove nearest waypoint
    - 1-9: select active robot
    - W + click: add new worker
    - E + click: add new entity (workstation)
    - S: save config
    - Start/Stop/Reset via panel buttons
    """

    def __init__(self, fig, ax, cfg: ScenarioConfig, config_path: str,
                 speed: float, on_run_callback, *, panel=None):
        self.fig = fig
        self.ax = ax
        self.cfg = cfg
        self.config_path = config_path
        self.speed = speed
        self.on_run_callback = on_run_callback
        self.panel = panel
        # Axes that belong to the panel -- clicks here must not trigger floor actions
        self._panel_axes = set(panel.axes) if panel else set()

        # Entity state (separate from workers)
        self.entities: list[Entity] = list(cfg.entities)
        self.pipelines: list[Pipeline] = list(cfg.pipelines)
        self.active_entity_idx = 0
        self._adding_entity = False
        self._entity_counter = len(self.entities)

        # Per-robot state: list of dicts with keys: robot, task, waypoints, color
        self.workers = []
        entity_by_name = {e.name: e for e in cfg.entities}
        for i, robot in enumerate(cfg.robots):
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
            f"EDIT: Click=waypoint | Right-click=remove | W=worker | E=entity | R=reset | 1-9=select | S=Save\n"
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
        self._dragging_entity: int | None = None
        self._stop_animation = None

        self._cid_press = fig.canvas.mpl_connect("button_press_event", self._on_press)
        self._cid_release = fig.canvas.mpl_connect("button_release_event", self._on_release)
        self._cid_motion = fig.canvas.mpl_connect("motion_notify_event", self._on_motion)
        self._cid_key = fig.canvas.mpl_connect("key_press_event", self._on_key)

        self._refresh_panel()
        self._refresh_entity_panel()
        self._update_all_paths()

    # --- Entity helpers ---

    def _get_role_map(self) -> dict[str, str]:
        """Derive role map from current entities and pipelines."""
        return derive_role_map(self.entities, self.pipelines)

    def _entity_in_pipeline(self, entity_name: str) -> bool:
        """Check if an entity is referenced by any pipeline."""
        for pipeline in self.pipelines:
            if entity_name in pipeline.stages:
                return True
        return False

    def _add_entity_at(self, x: float, y: float) -> None:
        """Add a new entity at the clicked position with defaults."""
        if len(self.entities) >= MAX_ENTITY_SLOTS:
            return

        new_w, new_h = 2.0, 1.0

        # Floor boundary check
        hw, hh = new_w / 2, new_h / 2
        if not (hw <= x <= self.cfg.floor_width - hw
                and hh <= y <= self.cfg.floor_height - hh):
            self.total_text.set_text("Cannot place entity outside floor bounds")
            self.fig.canvas.draw_idle()
            return

        # Overlap check against existing entities
        for existing in self.entities:
            if existing.width > 0 and existing.height > 0:
                if _aabb_overlaps(
                    x, y, new_w, new_h,
                    existing.position[0], existing.position[1],
                    existing.width, existing.height,
                ):
                    self.total_text.set_text(
                        f"Cannot place: overlaps '{existing.name}'"
                    )
                    self.fig.canvas.draw_idle()
                    return

        self._entity_counter += 1
        name = f"station_{self._entity_counter}"
        entity = Entity(
            name=name, type="shelf",
            position=(round(x, 2), round(y, 2)),
            capacity=10, width=2.0, height=1.0,
        )
        self.entities.append(entity)
        self.active_entity_idx = len(self.entities) - 1

        # Draw on floor
        role_map = self._get_role_map()
        from .floor import _ROLE_COLORS
        role = role_map.get(name, "---")
        color = _ROLE_COLORS.get(role, _ROLE_COLORS["---"])
        w, h = entity.width, entity.height
        self.ax.add_patch(plt.Rectangle(
            (x - w / 2, y - h / 2), w, h,
            facecolor=color, edgecolor="white", linewidth=1.5, alpha=0.9, zorder=2,
        ))
        self.ax.text(x, y + h / 2 + 0.3, name, ha="center", va="bottom",
                     fontsize=9, color="#cccccc", fontweight="bold", zorder=3)

        self._refresh_entity_panel()
        self.fig.canvas.draw_idle()

    def _add_entity_default(self) -> None:
        """Enter entity placement mode -- called by panel [+Entity] button."""
        if len(self.entities) >= MAX_ENTITY_SLOTS:
            return
        self._adding_entity = True
        self.help_text.set_text("Click on floor to place new workstation...")
        self.fig.canvas.draw_idle()

    def _remove_entity(self, idx: int) -> None:
        """Remove entity at index if not referenced by a pipeline."""
        if idx < 0 or idx >= len(self.entities):
            return
        entity = self.entities[idx]
        if self._entity_in_pipeline(entity.name):
            self.total_text.set_text(
                f"Cannot remove '{entity.name}': referenced by pipeline"
            )
            self.fig.canvas.draw_idle()
            return

        self.entities.pop(idx)
        self.active_entity_idx = min(self.active_entity_idx, max(0, len(self.entities) - 1))

        # Redraw floor to reflect removal
        self._redraw_floor()
        self._refresh_entity_panel()
        self.fig.canvas.draw_idle()

    def _cycle_entity_capacity(self, idx: int) -> None:
        """Cycle entity capacity through presets [0, 5, 10, 20, 50]."""
        if idx < 0 or idx >= len(self.entities):
            return
        entity = self.entities[idx]
        try:
            current_idx = CAPACITY_PRESETS.index(entity.capacity)
            next_idx = (current_idx + 1) % len(CAPACITY_PRESETS)
        except ValueError:
            next_idx = 0
        entity.capacity = CAPACITY_PRESETS[next_idx]
        self._refresh_entity_panel()
        self.fig.canvas.draw_idle()

    def _link_entities(self) -> None:
        """Create a pipeline from entities sorted by x-position (left to right)."""
        if len(self.entities) < 2:
            return
        sorted_entities = sorted(self.entities, key=lambda e: e.position[0])
        stages = [e.name for e in sorted_entities]

        # Remove existing auto_pipeline if present
        self.pipelines = [p for p in self.pipelines if p.name != "auto_pipeline"]
        self.pipelines.append(Pipeline(name="auto_pipeline", stages=stages))

        # Generate tasks: round-robin assign robots to each consecutive stage pair
        # Remove old auto_pipeline tasks from workers
        for w in self.workers:
            if w["task"] and w["task"].pipeline == "auto_pipeline":
                w["task"] = None

        # Determine count from first stage entity capacity (or 10 as fallback)
        count = sorted_entities[0].capacity if sorted_entities[0].capacity > 0 else 10

        entity_by_name = {e.name: e for e in self.entities}
        robot_idx = 0
        for i in range(len(stages) - 1):
            src_name = stages[i]
            dst_name = stages[i + 1]
            # Round-robin: assign to next available worker
            if self.workers:
                w = self.workers[robot_idx % len(self.workers)]
                task = Task(
                    "move_components", src_name, dst_name, count,
                    w["robot"].name, pipeline="auto_pipeline", stage_index=i,
                )
                w["task"] = task
                w["src"] = entity_by_name.get(src_name)
                w["dst"] = entity_by_name.get(dst_name)
                robot_idx += 1

        self.total_text.set_text(f"Pipeline 'auto_pipeline' created: {' -> '.join(stages)}")
        self._redraw_floor()
        self._refresh_entity_panel()
        self._update_all_paths()
        self.fig.canvas.draw_idle()

    def _on_entity_select(self, idx: int) -> None:
        """Handle entity selection from panel click."""
        if 0 <= idx < len(self.entities):
            self.active_entity_idx = idx
            self._refresh_entity_panel()
            self._redraw_floor()
            self.fig.canvas.draw_idle()

    def _refresh_entity_panel(self) -> None:
        """Update entity section of panel."""
        if self.panel:
            role_map = self._get_role_map()
            self.panel.refresh_entities(
                self.entities, self.active_entity_idx, role_map,
            )

    def _reset(self) -> None:
        """Reload config from disk and reinitialize all state."""
        cfg = load_config(self.config_path)
        self.cfg = cfg

        self.entities = list(cfg.entities)
        self.pipelines = list(cfg.pipelines)
        self._entity_counter = len(self.entities)
        self.active_entity_idx = 0

        self.workers.clear()
        self.path_lines.clear()
        entity_by_name = {e.name: e for e in cfg.entities}
        for i, robot in enumerate(cfg.robots):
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
        self._dragging = None
        self._dragging_entity = None
        self._adding_worker = False
        self._adding_entity = False

        self._redraw_floor()
        self._refresh_panel()
        self._refresh_entity_panel()
        self.fig.canvas.draw_idle()

    def _redraw_floor(self) -> None:
        """Redraw the floor with current entities, pipelines, and workers."""
        # Build a temporary config reflecting current state for floor drawing
        temp_cfg = copy.copy(self.cfg)
        temp_cfg.entities = list(self.entities)
        temp_cfg.robots = [w["robot"] for w in self.workers]
        temp_cfg.pipelines = list(self.pipelines)

        self.ax.clear()
        self.ax.set_facecolor("#16213e")
        from .floor import draw_floor
        draw_floor(self.ax, temp_cfg, pipelines=self.pipelines)

        # Highlight selected entity
        if self.entities and 0 <= self.active_entity_idx < len(self.entities):
            sel = self.entities[self.active_entity_idx]
            sx, sy = sel.position
            sw = sel.width if sel.width > 0 else 2.0
            sh = sel.height if sel.height > 0 else 1.2
            self.ax.add_patch(plt.Rectangle(
                (sx - sw / 2 - 0.15, sy - sh / 2 - 0.15),
                sw + 0.3, sh + 0.3,
                fill=False, edgecolor="#f39c12", linewidth=2,
                linestyle="--", alpha=0.8, zorder=3,
            ))

        # Re-create path lines and text elements
        self.path_lines.clear()
        for w in self.workers:
            line, = self.ax.plot([], [], "o--", color=w["color"], linewidth=2,
                                 markersize=10, markeredgecolor="white",
                                 markeredgewidth=1.5, alpha=0.8, zorder=4)
            self.path_lines.append(line)

        self.total_text = self.ax.text(0.5, 0.02, "", transform=self.ax.transAxes,
                                        ha="center", fontsize=10, color="#ecf0f1",
                                        fontfamily="monospace")
        worker_names = "  ".join(
            f"{'>' if i == self.active_idx else ' '}[{i+1}]{w['robot'].name}"
            for i, w in enumerate(self.workers)
        )
        self.help_text = self.ax.text(
            0.5, 0.95,
            f"EDIT: Click=waypoint | Right-click=remove | W=worker | E=entity | R=reset | 1-9=select | S=Save\n"
            f"Workers: {worker_names}",
            transform=self.ax.transAxes, ha="center", fontsize=8,
            color="#f39c12", fontfamily="monospace",
            bbox=dict(boxstyle="round,pad=0.3", facecolor="#1a1a2e", edgecolor="#f39c12", alpha=0.9),
        )
        self.dist_texts.clear()
        self._update_all_paths()

    # --- Worker helpers (existing) ---

    def _find_entity_at(self, x: float, y: float) -> int | None:
        """Return index of entity whose bounding box contains (x, y), or None."""
        for i, entity in enumerate(self.entities):
            ex, ey = entity.position
            ew = entity.width if entity.width > 0 else 2.0
            eh = entity.height if entity.height > 0 else 1.0
            if (ex - ew / 2 <= x <= ex + ew / 2
                    and ey - eh / 2 <= y <= ey + eh / 2):
                return i
        return None

    def _find_nearest_wp(self, x, y):
        w = self.workers[self.active_idx]
        for i, (wx, wy) in enumerate(w["waypoints"]):
            if abs(wx - x) < self._drag_threshold and abs(wy - y) < self._drag_threshold:
                return i
        return None

    def _on_press(self, event):
        if event.inaxes != self.ax or event.xdata is None:
            return

        if self._adding_entity:
            self._add_entity_at(event.xdata, event.ydata)
            self._adding_entity = False
            self._update_help()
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
            # Entity drag takes priority over waypoint operations
            entity_idx = self._find_entity_at(event.xdata, event.ydata)
            if entity_idx is not None:
                self._dragging_entity = entity_idx
                self.active_entity_idx = entity_idx
                self._refresh_entity_panel()
                return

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
        if event.inaxes != self.ax or event.xdata is None:
            return

        if self._dragging_entity is not None:
            entity = self.entities[self._dragging_entity]
            ew = entity.width if entity.width > 0 else 2.0
            eh = entity.height if entity.height > 0 else 1.0
            # Clamp to floor bounds
            hw, hh = ew / 2, eh / 2
            x = max(hw, min(event.xdata, self.cfg.floor_width - hw))
            y = max(hh, min(event.ydata, self.cfg.floor_height - hh))
            entity.position = (round(x, 2), round(y, 2))
            # Lightweight update: redraw just the entity patches
            self._redraw_floor()
            self.fig.canvas.draw_idle()
            return

        if self._dragging is not None:
            self.workers[self.active_idx]["waypoints"][self._dragging] = (event.xdata, event.ydata)
            self._update_all_paths()
            self.fig.canvas.draw_idle()

    def _on_release(self, event):
        if self._dragging_entity is not None:
            entity = self.entities[self._dragging_entity]
            # Check overlap with other entities on release
            ew = entity.width if entity.width > 0 else 2.0
            eh = entity.height if entity.height > 0 else 1.0
            ex, ey = entity.position
            for i, other in enumerate(self.entities):
                if i == self._dragging_entity:
                    continue
                ow = other.width if other.width > 0 else 2.0
                oh = other.height if other.height > 0 else 1.0
                if _aabb_overlaps(ex, ey, ew, eh,
                                  other.position[0], other.position[1], ow, oh):
                    self.total_text.set_text(
                        f"Warning: '{entity.name}' overlaps '{other.name}'"
                    )
                    break
            self._dragging_entity = None
            self._redraw_floor()
            self._refresh_entity_panel()
            self.fig.canvas.draw_idle()
            return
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
        if event.key in ("s", "S"):
            self._save_config()
        elif event.key in ("w", "W"):
            self._adding_worker = True
            self._adding_entity = False
            self.help_text.set_text("Click on floor to place new worker...")
            self.fig.canvas.draw_idle()
        elif event.key in ("r", "R"):
            self._reset()
        elif event.key in ("e", "E"):
            if len(self.entities) >= MAX_ENTITY_SLOTS:
                self.total_text.set_text("Max 4 entities reached")
                self.fig.canvas.draw_idle()
                return
            self._adding_entity = True
            self._adding_worker = False
            self.help_text.set_text("Click on floor to place new workstation...")
            self.fig.canvas.draw_idle()
        elif event.key and event.key.isdigit():
            idx = int(event.key) - 1
            if 0 <= idx < len(self.workers):
                self.active_idx = idx
                self._update_all_paths()
                self._refresh_panel()
                self.fig.canvas.draw_idle()

    def _add_worker_at(self, x, y):
        """Add a new worker at the clicked position."""
        if len(self.workers) >= 8:
            return
        idx = len(self.workers)
        name = f"robot_{idx + 1}"
        color = ROBOT_COLORS[idx % len(ROBOT_COLORS)]

        ref = self.workers[0] if self.workers else None
        src = ref["src"] if ref else None
        dst = ref["dst"] if ref else None

        robot = RobotConfig(name=name, speed=1.0, pick_time=2.0, place_time=2.0,
                            start_position=(x, y), width=0.5, height=0.5)

        if src and dst:
            total_count = sum(
                w["task"].count for w in self.workers if w["task"] and w["task"].source == src.name
            )
            n_workers = len(self.workers) + 1
            base = total_count // n_workers
            remainder = total_count - base * n_workers
            ri = 0
            for w in self.workers:
                if w["task"] and w["task"].source == src.name:
                    w["task"] = Task(w["task"].type, w["task"].source, w["task"].destination,
                                     base + (1 if ri < remainder else 0),
                                     w["task"].robot, w["task"].waypoints)
                    ri += 1

            new_count = base + (1 if ri < remainder else 0)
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

        rw = robot.width if robot.width > 0 else 0.6
        rh = robot.height if robot.height > 0 else 0.6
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
        self._refresh_panel()
        self.fig.canvas.draw_idle()

    def _add_worker_default(self):
        """Add a worker at floor center with offset -- called by panel [+] button."""
        if len(self.workers) >= 8:
            return
        cx = self.cfg.floor_width / 2
        cy = self.cfg.floor_height / 2
        offset = len(self.workers) * 1.0
        self._add_worker_at(cx + offset, cy)

    def _remove_active_worker(self):
        """Remove the active worker, clean up artists, redistribute tasks."""
        if len(self.workers) <= 1:
            return

        self._dragging = None

        idx = self.active_idx
        w = self.workers[idx]

        self.path_lines[idx].remove()
        self.path_lines.pop(idx)

        self.workers.pop(idx)

        self.active_idx = min(self.active_idx, len(self.workers) - 1)

        src_name = w["src"].name if w["src"] else None
        if src_name:
            relevant = [rw for rw in self.workers if rw["task"] and rw["task"].source == src_name]
            if relevant:
                total_count = sum(rw["task"].count for rw in relevant) + (w["task"].count if w["task"] else 0)
                n = len(relevant)
                base = total_count // n
                remainder = total_count - base * n
                for i, rw in enumerate(relevant):
                    new_count = base + (1 if i < remainder else 0)
                    rw["task"] = Task(
                        rw["task"].type, rw["task"].source, rw["task"].destination,
                        new_count, rw["task"].robot, rw["task"].waypoints,
                    )

        self._update_help()
        self._update_all_paths()
        self._refresh_panel()
        self.fig.canvas.draw_idle()

    def _on_select(self, idx: int) -> None:
        """Handle worker selection from panel label click."""
        if 0 <= idx < len(self.workers):
            self.active_idx = idx
            self._update_all_paths()
            self._refresh_panel()
            self.fig.canvas.draw_idle()

    def _on_speed_change(self, idx: int, val: float) -> None:
        """Handle speed slider change for worker at idx."""
        if 0 <= idx < len(self.workers):
            self.workers[idx]["robot"].speed = val
            self._update_all_paths()
            self.fig.canvas.draw_idle()

    def _refresh_panel(self):
        """Update worker panel to reflect current worker state."""
        if self.panel:
            self.panel.refresh(self.workers, self.active_idx)

    def _update_help(self):
        worker_names = "  ".join(
            f"{'>' if i == self.active_idx else ' '}[{i+1}]{w['robot'].name}"
            for i, w in enumerate(self.workers)
        )
        self.help_text.set_text(
            f"EDIT: Click=waypoint | Right-click=remove | W=worker | E=entity | R=reset | 1-9=select | S=Save\n"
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
                speed_str = f"  |  Speed: {w['robot'].speed:.1f}"
                info = f"[{w['robot'].name}] Path: {total:.1f}  |  Straight: {straight:.1f}{speed_str}{count_str}"
                self.total_text.set_text(info)

    def _disconnect(self):
        self.fig.canvas.mpl_disconnect(self._cid_press)
        self.fig.canvas.mpl_disconnect(self._cid_release)
        self.fig.canvas.mpl_disconnect(self._cid_motion)
        self.fig.canvas.mpl_disconnect(self._cid_key)

    def _reconnect(self):
        """Re-attach event handlers after returning from animation."""
        self._cid_press = self.fig.canvas.mpl_connect("button_press_event", self._on_press)
        self._cid_release = self.fig.canvas.mpl_connect("button_release_event", self._on_release)
        self._cid_motion = self.fig.canvas.mpl_connect("motion_notify_event", self._on_motion)
        self._cid_key = self.fig.canvas.mpl_connect("key_press_event", self._on_key)

    def _start(self):
        """Start the simulation -- called by the panel Start button."""
        self._disconnect()
        if self.panel:
            self.panel.set_mode("running")
        self._stop_animation = None
        self._run()

    def _stop(self):
        """Stop animation mid-play and return to edit mode."""
        if self._stop_animation is not None:
            self._stop_animation()
            self._stop_animation = None
        self._reconnect()
        if self.panel:
            self.panel.set_mode("edit")
            self.panel.show()
        self._redraw_floor()
        self._refresh_panel()
        self._refresh_entity_panel()
        self.fig.canvas.draw_idle()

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
                if t.pipeline:
                    td["pipeline"] = t.pipeline
                    td["stage_index"] = t.stage_index
                tasks.append(td)

        # Serialize entities
        entities_data = []
        for entity in self.entities:
            entities_data.append({
                "name": entity.name,
                "type": entity.type,
                "position": [round(entity.position[0], 2), round(entity.position[1], 2)],
                "capacity": entity.capacity,
                "width": entity.width,
                "height": entity.height,
            })

        # Serialize pipelines
        pipelines_data = []
        for pipeline in self.pipelines:
            pipelines_data.append({
                "name": pipeline.name,
                "stages": list(pipeline.stages),
            })

        with open(self.config_path) as f:
            data = json.load(f)
        data["robots"] = robots
        data["tasks"] = tasks
        data["entities"] = entities_data
        data["pipelines"] = pipelines_data
        with open(self.config_path, "w") as f:
            json.dump(data, f, indent=2)
            f.write("\n")
        self.total_text.set_text(f"Saved to {self.config_path}")
        self.fig.canvas.draw_idle()

    def _run(self):
        if self.panel:
            self.panel.hide()
        self.help_text.set_text("SIMULATING...")
        self.fig.canvas.draw_idle()

        cfg = copy.deepcopy(self.cfg)
        cfg.entities = list(self.entities)
        cfg.robots = [w["robot"] for w in self.workers]
        cfg.tasks = [
            Task(w["task"].type, w["task"].source, w["task"].destination,
                 w["task"].count, w["task"].robot, list(w["waypoints"]),
                 w["task"].pipeline, w["task"].stage_index)
            for w in self.workers if w["task"]
        ]
        cfg.pipelines = list(self.pipelines)

        for line in self.path_lines:
            line.set_data([], [])
        for t in self.dist_texts:
            t.remove()
        self.dist_texts.clear()

        stop_fn = self.on_run_callback(cfg, self.total_text, self.help_text)
        self._stop_animation = stop_fn
