"""Shared floor plan rendering."""
from __future__ import annotations

import matplotlib.pyplot as plt

from ..models import ScenarioConfig
from . import ROBOT_COLORS


def draw_floor(ax, cfg: ScenarioConfig):
    """Draw floor boundary, entities, and robot start positions."""
    ax.set_xlim(-2, cfg.floor_width + 2)
    ax.set_ylim(-3, cfg.floor_height + 2)
    ax.set_aspect("equal")
    ax.grid(True, alpha=0.1, color="white")
    ax.tick_params(colors="#888888")
    for spine in ax.spines.values():
        spine.set_color("#333333")

    ax.add_patch(plt.Rectangle((0, 0), cfg.floor_width, cfg.floor_height,
                                fill=False, edgecolor="#444444", linewidth=2, linestyle="--"))

    for entity in cfg.entities:
        x, y = entity.position
        w = entity.width if entity.width > 0 else 2.0
        h = entity.height if entity.height > 0 else 1.2
        color = "#4a90d9" if entity.capacity > 0 else "#d94a4a"
        ax.add_patch(plt.Rectangle((x - w/2, y - h/2), w, h,
                                    facecolor=color, edgecolor="white", linewidth=1.5, alpha=0.9, zorder=2))
        ax.text(x, y + h/2 + 0.3, entity.name, ha="center", va="bottom",
                fontsize=9, color="#cccccc", fontweight="bold", zorder=3)

    for i, robot in enumerate(cfg.robots):
        rx, ry = robot.start_position
        rw = robot.width if robot.width > 0 else 0.6
        rh = robot.height if robot.height > 0 else 0.6
        c = ROBOT_COLORS[i % len(ROBOT_COLORS)]
        ax.add_patch(plt.Rectangle((rx - rw/2, ry - rh/2), rw, rh,
                                    facecolor=c, edgecolor="white", linewidth=1.5, alpha=0.4, zorder=2))
        ax.text(rx, ry + rh/2 + 0.2, robot.name, ha="center", fontsize=7, color=c, alpha=0.6)

    ax.set_title(cfg.name, fontsize=13, fontweight="bold", color="#ecf0f1", pad=10)
