"""Generate demo visualizations for simpy-cobot."""

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from matplotlib.collections import PatchCollection

from simpy_cobot.models import load_config, distance
from simpy_cobot.sim import run_simulation
from simpy_cobot.metrics import compute_metrics


def plot_floor_plans(configs, output_path):
    """Side-by-side floor plan views showing entity placement and robot paths."""
    fig, axes = plt.subplots(1, len(configs), figsize=(6 * len(configs), 5))
    if len(configs) == 1:
        axes = [axes]

    for ax, path in zip(axes, configs):
        cfg = load_config(path)
        log = run_simulation(cfg)
        m = compute_metrics(log, cfg)

        # Floor boundary
        ax.set_xlim(-1, cfg.floor_width + 1)
        ax.set_ylim(-1, cfg.floor_height + 1)
        ax.set_aspect("equal")
        ax.add_patch(plt.Rectangle((0, 0), cfg.floor_width, cfg.floor_height,
                                    fill=False, edgecolor="#cccccc", linewidth=2, linestyle="--"))

        # Entities (use actual dimensions)
        for entity in cfg.entities:
            x, y = entity.position
            w = entity.width if entity.width > 0 else 1.6
            h = entity.height if entity.height > 0 else 1.0
            color = "#4a90d9" if entity.capacity > 0 else "#d94a4a"
            ax.add_patch(plt.Rectangle((x - w/2, y - h/2), w, h,
                                        facecolor=color, edgecolor="black", linewidth=1.5, alpha=0.85))
            ax.text(x, y, entity.name.replace("shelf_", "S-"), ha="center", va="center",
                    fontsize=9, fontweight="bold", color="white")
            label = f"cap={entity.capacity}" if entity.capacity > 0 else "dest"
            ax.text(x, y - h/2 - 0.3, label, ha="center", va="top", fontsize=7, color="#555555")

        # Robot start (use actual dimensions)
        for robot in cfg.robots:
            rx, ry = robot.start_position
            rw = robot.width if robot.width > 0 else 0.6
            rh = robot.height if robot.height > 0 else 0.6
            ax.add_patch(plt.Rectangle((rx - rw/2, ry - rh/2), rw, rh,
                                        facecolor="#2ecc71", edgecolor="black", linewidth=1.5, alpha=0.85))
            ax.text(rx, ry, "R", ha="center", va="center", fontsize=7, fontweight="bold", color="white")
            ax.text(rx, ry + rh/2 + 0.3, robot.name, ha="center", va="bottom", fontsize=7,
                    fontweight="bold", color="#2ecc71")

        # Draw route arrows
        source = next(e for e in cfg.entities if e.capacity > 0)
        dest = next(e for e in cfg.entities if e.capacity == 0)
        sx, sy = source.position
        dx, dy = dest.position
        mid_y = sy + 1.5

        ax.annotate("", xy=(dx, mid_y), xytext=(sx, mid_y),
                     arrowprops=dict(arrowstyle="-|>", color="#e67e22", lw=2.5))
        ax.annotate("", xy=(sx, mid_y - 0.5), xytext=(dx, mid_y - 0.5),
                     arrowprops=dict(arrowstyle="-|>", color="#95a5a6", lw=1.5, linestyle="dashed"))

        d = distance(source.position, dest.position)
        mid_x = (sx + dx) / 2
        ax.text(mid_x, mid_y + 0.4, f"d={d:.0f}", ha="center", fontsize=8, color="#e67e22")

        # Metrics annotation
        info = (f"Time: {m.total_time:.0f}  |  "
                f"Throughput: {m.throughput:.4f}  |  "
                f"Trips: {m.components_moved}")
        ax.set_title(cfg.name, fontsize=11, fontweight="bold", pad=12)
        ax.text(cfg.floor_width / 2, -0.6, info, ha="center", fontsize=8, color="#333333",
                bbox=dict(boxstyle="round,pad=0.3", facecolor="#f0f0f0", edgecolor="#cccccc"))

        ax.set_xlabel("X (distance units)")
        ax.set_ylabel("Y (distance units)")
        ax.grid(True, alpha=0.2)

    # Legend
    legend_elements = [
        mpatches.Patch(facecolor="#4a90d9", edgecolor="black", label="Source shelf"),
        mpatches.Patch(facecolor="#d94a4a", edgecolor="black", label="Destination shelf"),
        plt.Line2D([0], [0], marker="s", color="w", markerfacecolor="#2ecc71",
                    markeredgecolor="black", markersize=10, label="Robot start"),
    ]
    fig.legend(handles=legend_elements, loc="lower center", ncol=3, fontsize=8,
               frameon=True, bbox_to_anchor=(0.5, -0.02))

    fig.suptitle("Floor Plan Comparison", fontsize=14, fontweight="bold", y=1.02)
    fig.tight_layout()
    fig.savefig(output_path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    print(f"Saved: {output_path}")


def plot_metrics_comparison(configs, output_path):
    """Bar chart comparing key metrics across scenarios."""
    names = []
    total_times = []
    throughputs = []
    travel_times = []
    utilizations = []

    for path in configs:
        cfg = load_config(path)
        log = run_simulation(cfg)
        m = compute_metrics(log, cfg)
        names.append(cfg.name.replace("_", "\n"))
        total_times.append(m.total_time)
        throughputs.append(m.throughput)
        rm = list(m.robot_metrics.values())[0]
        travel_times.append(rm.total_travel_time)
        utilizations.append(rm.utilization * 100)

    fig, axes = plt.subplots(1, 4, figsize=(16, 4.5))
    colors = ["#4a90d9", "#2ecc71", "#e67e22"]

    metrics_data = [
        (axes[0], total_times, "Total Time", "Time units", "#e74c3c"),
        (axes[1], throughputs, "Throughput", "Components / time", "#2ecc71"),
        (axes[2], travel_times, "Travel Time", "Time units", "#e67e22"),
        (axes[3], utilizations, "Robot Utilization", "%", "#9b59b6"),
    ]

    for ax, values, title, ylabel, default_color in metrics_data:
        bars = ax.bar(names, values, color=colors[:len(names)], edgecolor="black", linewidth=0.8, alpha=0.85)
        ax.set_title(title, fontsize=11, fontweight="bold")
        ax.set_ylabel(ylabel, fontsize=9)
        ax.tick_params(axis="x", labelsize=7)

        for bar, val in zip(bars, values):
            fmt = f"{val:.0f}" if val > 1 else f"{val:.4f}"
            ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height(),
                    fmt, ha="center", va="bottom", fontsize=8, fontweight="bold")

    fig.suptitle("Scenario Metrics Comparison", fontsize=14, fontweight="bold")
    fig.tight_layout()
    fig.savefig(output_path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    print(f"Saved: {output_path}")


def plot_robot_timeline(config_path, output_path, max_trips=8):
    """Gantt-style timeline showing robot activity per trip."""
    cfg = load_config(config_path)
    log = run_simulation(cfg)

    fig, ax = plt.subplots(figsize=(14, 4))

    colors = {"travel": "#4a90d9", "pick": "#2ecc71", "place": "#e67e22", "idle": "#ecf0f1"}
    trip = 0
    i = 0

    while i < len(log) and trip < max_trips:
        events = log[i:]
        # Find one full trip: depart → arrive → pick → depart → arrive → place
        trip_events = []
        for e in events:
            trip_events.append(e)
            if e.event_type == "place":
                break
        if len(trip_events) < 6:
            break

        # Parse trip segments
        depart1 = trip_events[0]  # depart to source
        arrive1 = trip_events[1]  # arrive at source
        pick_ev = trip_events[2]  # pick
        depart2 = trip_events[3]  # depart to dest
        arrive2 = trip_events[4]  # arrive at dest
        place_ev = trip_events[5] # place

        y = trip
        robot = cfg.robots[0]

        # Travel to source
        if arrive1.timestamp > depart1.timestamp:
            ax.barh(y, arrive1.timestamp - depart1.timestamp, left=depart1.timestamp,
                    color=colors["travel"], edgecolor="black", linewidth=0.5, height=0.6)

        # Pick
        ax.barh(y, robot.pick_time, left=pick_ev.timestamp,
                color=colors["pick"], edgecolor="black", linewidth=0.5, height=0.6)

        # Travel to dest
        if arrive2.timestamp > depart2.timestamp:
            ax.barh(y, arrive2.timestamp - depart2.timestamp, left=depart2.timestamp,
                    color=colors["travel"], edgecolor="black", linewidth=0.5, height=0.6)

        # Place
        ax.barh(y, robot.place_time, left=place_ev.timestamp,
                color=colors["place"], edgecolor="black", linewidth=0.5, height=0.6)

        trip += 1
        i += len(trip_events)

    ax.set_yticks(range(trip))
    ax.set_yticklabels([f"Trip {t + 1}" for t in range(trip)], fontsize=9)
    ax.set_xlabel("Time (units)", fontsize=10)
    ax.set_title(f"Robot Activity Timeline — {cfg.name}", fontsize=12, fontweight="bold")
    ax.invert_yaxis()
    ax.grid(True, axis="x", alpha=0.3)

    legend_elements = [
        mpatches.Patch(facecolor=colors["travel"], edgecolor="black", label="Travel"),
        mpatches.Patch(facecolor=colors["pick"], edgecolor="black", label="Pick"),
        mpatches.Patch(facecolor=colors["place"], edgecolor="black", label="Place"),
    ]
    ax.legend(handles=legend_elements, loc="lower right", fontsize=8)

    fig.tight_layout()
    fig.savefig(output_path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    print(f"Saved: {output_path}")


if __name__ == "__main__":
    configs = [
        "configs/two_shelves.json",
        "configs/two_shelves_closer.json",
        "configs/fast_robot.json",
    ]

    plot_floor_plans(configs, "results/floor_plans.png")
    plot_metrics_comparison(configs, "results/metrics_comparison.png")
    plot_robot_timeline("configs/two_shelves.json", "results/timeline_baseline.png")
    plot_robot_timeline("configs/two_shelves_closer.json", "results/timeline_closer.png")
