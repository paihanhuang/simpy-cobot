"""Interactive simulation GUI — thin launcher."""

import sys
import matplotlib
matplotlib.use("TkAgg")
matplotlib.rcParams["toolbar"] = "None"
import matplotlib.pyplot as plt

from simpy_cobot.models import load_config
from simpy_cobot.gui.floor import draw_floor
from simpy_cobot.gui.edit_mode import EditMode
from simpy_cobot.gui.animation import play_animation


def launch(config_path, speed_multiplier=10.0):
    cfg = load_config(config_path)

    fig, ax = plt.subplots(figsize=(12, 7))
    fig.patch.set_facecolor("#1a1a2e")
    ax.set_facecolor("#16213e")
    draw_floor(ax, cfg)

    def on_run(run_cfg, total_text, help_text):
        play_animation(fig, ax, run_cfg, total_text, help_text, speed_multiplier)

    fig._edit_mode = EditMode(fig, ax, cfg, config_path, speed_multiplier, on_run)
    plt.show()


if __name__ == "__main__":
    config_path = sys.argv[1] if len(sys.argv) > 1 else "configs/two_shelves_closer.json"
    speed = float(sys.argv[2]) if len(sys.argv) > 2 else 10.0
    print(f"Interactive editor: {config_path}")
    print("Controls: Click=waypoint | Right-click=remove | W=add worker | 1-9=select | Enter=Run | S=Save | Q=Quit")
    launch(config_path, speed_multiplier=speed)
