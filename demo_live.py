"""Interactive simulation GUI -- thin launcher."""

import sys
import matplotlib
matplotlib.use("TkAgg")
matplotlib.rcParams["toolbar"] = "None"
import matplotlib.pyplot as plt

from simpy_cobot.models import load_config
from simpy_cobot.gui.floor import draw_floor
from simpy_cobot.gui.edit_mode import EditMode
from simpy_cobot.gui.animation import play_animation
from simpy_cobot.gui.control_panel import ControlPanel, PanelCallbacks


def launch(config_path, speed_multiplier=10.0):
    cfg = load_config(config_path)

    fig = plt.figure(figsize=(15, 7))
    fig.patch.set_facecolor("#1a1a2e")

    # Floor axes on the left ~75%
    ax = fig.add_axes([0.03, 0.05, 0.72, 0.90])
    ax.set_facecolor("#16213e")
    draw_floor(ax, cfg)

    # Control panel on the right ~20% -- callbacks wired after EditMode creation
    panel_callbacks = PanelCallbacks(
        on_add=lambda: None,
        on_remove=lambda idx: None,
        on_speed_change=lambda idx, val: None,
        on_select=lambda idx: None,
        on_entity_add=lambda: None,
        on_entity_remove=lambda idx: None,
        on_entity_select=lambda idx: None,
        on_entity_capacity_cycle=lambda idx: None,
        on_entity_link=lambda: None,
        on_reset=lambda: None,
    )
    panel = ControlPanel(fig, panel_callbacks)

    def on_run(run_cfg, total_text, help_text):
        def on_anim_done():
            edit_mode._stop()
        return play_animation(fig, ax, run_cfg, total_text, help_text,
                              speed_multiplier, on_done=on_anim_done)

    edit_mode = EditMode(fig, ax, cfg, config_path, speed_multiplier, on_run,
                         panel=panel)
    fig._edit_mode = edit_mode

    # Wire panel callbacks to EditMode methods
    panel.callbacks.on_add = edit_mode._add_worker_default
    panel.callbacks.on_remove = lambda idx: edit_mode._remove_active_worker()
    panel.callbacks.on_speed_change = edit_mode._on_speed_change
    panel.callbacks.on_select = edit_mode._on_select
    panel.callbacks.on_entity_add = edit_mode._add_entity_default
    panel.callbacks.on_entity_remove = edit_mode._remove_entity
    panel.callbacks.on_entity_select = edit_mode._on_entity_select
    panel.callbacks.on_entity_capacity_cycle = edit_mode._cycle_entity_capacity
    panel.callbacks.on_entity_link = edit_mode._link_entities
    panel.callbacks.on_reset = edit_mode._reset
    panel.callbacks.on_start = edit_mode._start
    panel.callbacks.on_stop = edit_mode._stop
    plt.show()


if __name__ == "__main__":
    config_path = sys.argv[1] if len(sys.argv) > 1 else "configs/two_shelves_closer.json"
    speed = float(sys.argv[2]) if len(sys.argv) > 2 else 10.0
    print(f"Interactive editor: {config_path}")
    print("Controls: Click=waypoint | Right-click=remove | W=worker | E=entity | R=reset | 1-9=select | S=Save | Start/Stop buttons")
    launch(config_path, speed_multiplier=speed)
