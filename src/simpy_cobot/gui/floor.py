"""Shared floor plan rendering."""
from __future__ import annotations

import matplotlib.pyplot as plt

from ..models import Pipeline, ScenarioConfig
from . import ROBOT_COLORS

# Entity role colors (matches control_panel.py ROLE_COLORS)
_ROLE_COLORS = {
    "SRC": "#3498db",   # blue
    "INT": "#9b59b6",   # purple
    "DST": "#e74c3c",   # red
    "---": "#777777",   # gray (standalone)
}


def derive_role_map(entities: list, pipelines: list[Pipeline]) -> dict[str, str]:
    """Derive entity roles from pipeline positions.

    Returns a dict mapping entity name to role string:
    "SRC" (first stage), "DST" (last stage), "INT" (middle), "---" (standalone).
    """
    role_map: dict[str, str] = {}
    for pipeline in pipelines:
        for i, stage_name in enumerate(pipeline.stages):
            if i == 0:
                role_map[stage_name] = "SRC"
            elif i == len(pipeline.stages) - 1:
                role_map[stage_name] = "DST"
            else:
                role_map[stage_name] = "INT"
    # Standalone entities get "---"
    for entity in entities:
        if entity.name not in role_map:
            role_map[entity.name] = "---"
    return role_map


def draw_floor(ax, cfg: ScenarioConfig, pipelines: list[Pipeline] | None = None):
    """Draw floor boundary, entities, robot start positions, and pipeline arrows."""
    ax.set_xlim(-2, cfg.floor_width + 2)
    ax.set_ylim(-3, cfg.floor_height + 2)
    ax.set_aspect("equal")
    ax.grid(True, alpha=0.1, color="white")
    ax.tick_params(colors="#888888")
    for spine in ax.spines.values():
        spine.set_color("#333333")

    ax.add_patch(plt.Rectangle((0, 0), cfg.floor_width, cfg.floor_height,
                                fill=False, edgecolor="#444444", linewidth=2, linestyle="--"))

    # Resolve pipelines: use explicit arg or fall back to cfg
    active_pipelines = pipelines if pipelines is not None else cfg.pipelines
    role_map = derive_role_map(cfg.entities, active_pipelines)

    for entity in cfg.entities:
        x, y = entity.position
        w = entity.width if entity.width > 0 else 2.0
        h = entity.height if entity.height > 0 else 1.2
        role = role_map.get(entity.name, "---")
        color = _ROLE_COLORS.get(role, _ROLE_COLORS["---"])
        ax.add_patch(plt.Rectangle((x - w/2, y - h/2), w, h,
                                    facecolor=color, edgecolor="white", linewidth=1.5, alpha=0.9, zorder=2))
        ax.text(x, y + h/2 + 0.3, entity.name, ha="center", va="bottom",
                fontsize=9, color="#cccccc", fontweight="bold", zorder=3)

    # Draw pipeline arrows between consecutive stages
    entity_by_name = {e.name: e for e in cfg.entities}
    for pipeline in active_pipelines:
        for i in range(len(pipeline.stages) - 1):
            src_name = pipeline.stages[i]
            dst_name = pipeline.stages[i + 1]
            src_entity = entity_by_name.get(src_name)
            dst_entity = entity_by_name.get(dst_name)
            if src_entity is None or dst_entity is None:
                continue
            sx, sy = src_entity.position
            dx, dy = dst_entity.position
            ax.annotate(
                "", xy=(dx, dy), xytext=(sx, sy),
                arrowprops=dict(
                    arrowstyle="->", color="#f39c12", lw=1.5,
                    connectionstyle="arc3,rad=0.1",
                ),
                zorder=1,
            )

    for i, robot in enumerate(cfg.robots):
        rx, ry = robot.start_position
        rw = robot.width if robot.width > 0 else 0.6
        rh = robot.height if robot.height > 0 else 0.6
        c = ROBOT_COLORS[i % len(ROBOT_COLORS)]
        ax.add_patch(plt.Rectangle((rx - rw/2, ry - rh/2), rw, rh,
                                    facecolor=c, edgecolor="white", linewidth=1.5, alpha=0.4, zorder=2))
        ax.text(rx, ry + rh/2 + 0.2, robot.name, ha="center", fontsize=7, color=c, alpha=0.6)

    ax.set_title(cfg.name, fontsize=13, fontweight="bold", color="#ecf0f1", pad=10)
