"""Control panel for worker management — right-side UI panel."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, List

import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
from matplotlib.widgets import Button, Slider

MAX_SLOTS = 8

# Panel layout constants (figure-relative coordinates)
PANEL_LEFT = 0.78
PANEL_WIDTH = 0.20
PANEL_BOTTOM = 0.05
PANEL_HEIGHT = 0.90

# Dark theme colors
PANEL_BG = "#1a1a2e"
PANEL_BORDER = "#333333"
SLOT_BG = "#16213e"
BUTTON_BG = "#2a2a4a"
BUTTON_HOVER = "#3a3a5a"
TEXT_COLOR = "#ecf0f1"
ACCENT_COLOR = "#f39c12"
ACTIVE_BG = "#2a2a4a"
DIM_TEXT = "#777777"
SLIDER_COLOR = "#3a3a5a"
SLIDER_MIN = 0.1
SLIDER_MAX = 5.0


@dataclass
class PanelCallbacks:
    on_add: Callable[[], None]
    on_remove: Callable[[int], None]
    on_speed_change: Callable[[int, float], None]
    on_select: Callable[[int], None]


class ControlPanel:
    """Right-side panel with worker slots, add/remove buttons."""

    def __init__(self, fig: plt.Figure, callbacks: PanelCallbacks):
        self.fig = fig
        self.callbacks = callbacks

        # Title area at top of panel
        self.ax_panel = fig.add_axes(
            [PANEL_LEFT, PANEL_BOTTOM + PANEL_HEIGHT - 0.06, PANEL_WIDTH, 0.06],
            facecolor=PANEL_BG,
        )
        self.ax_panel.set_xticks([])
        self.ax_panel.set_yticks([])
        for spine in self.ax_panel.spines.values():
            spine.set_color(PANEL_BORDER)
        self.title_text = self.ax_panel.text(
            0.5, 0.55, "Workers: 0", transform=self.ax_panel.transAxes,
            ha="center", va="center", fontsize=10, color=TEXT_COLOR,
            fontweight="bold", fontfamily="monospace",
        )

        # [+] and [-] button axes below title
        btn_y = PANEL_BOTTOM + PANEL_HEIGHT - 0.11
        btn_h = 0.04
        btn_gap = 0.01
        half_w = (PANEL_WIDTH - btn_gap) / 2

        self.ax_btn_add = fig.add_axes(
            [PANEL_LEFT, btn_y, half_w, btn_h],
            facecolor=BUTTON_BG,
        )
        self.ax_btn_rem = fig.add_axes(
            [PANEL_LEFT + half_w + btn_gap, btn_y, half_w, btn_h],
            facecolor=BUTTON_BG,
        )

        self.btn_add = Button(self.ax_btn_add, "[+]", color=BUTTON_BG,
                              hovercolor=BUTTON_HOVER)
        self.btn_rem = Button(self.ax_btn_rem, "[-]", color=BUTTON_BG,
                              hovercolor=BUTTON_HOVER)

        # Style button text
        self.btn_add.label.set_color(TEXT_COLOR)
        self.btn_add.label.set_fontfamily("monospace")
        self.btn_add.label.set_fontweight("bold")
        self.btn_rem.label.set_color(TEXT_COLOR)
        self.btn_rem.label.set_fontfamily("monospace")
        self.btn_rem.label.set_fontweight("bold")

        for spine in self.ax_btn_add.spines.values():
            spine.set_color(PANEL_BORDER)
        for spine in self.ax_btn_rem.spines.values():
            spine.set_color(PANEL_BORDER)

        # Wire button click handlers
        self.btn_add.on_clicked(self._on_add_clicked)
        self.btn_rem.on_clicked(self._on_rem_clicked)

        self._worker_count = 0
        self._active_idx = 0

        # Pre-allocate 8 slot pairs: label axis + slider axis, all hidden
        self.label_axes: List[plt.Axes] = []
        self.slot_axes: List[plt.Axes] = []
        self._sliders: List[Slider | None] = [None] * MAX_SLOTS
        self._slider_cids: List[int | None] = [None] * MAX_SLOTS
        self._label_texts: List[plt.Text | None] = [None] * MAX_SLOTS
        self._swatch_patches: List[plt.Rectangle | None] = [None] * MAX_SLOTS

        slot_start_y = btn_y - 0.02  # gap below buttons
        label_h = 0.02
        slider_h = 0.025
        slot_gap = 0.005

        for i in range(MAX_SLOTS):
            total_slot_h = label_h + slider_h
            y_base = slot_start_y - (i + 1) * (total_slot_h + slot_gap)

            # Label axis (top part of slot)
            ax_label = fig.add_axes(
                [PANEL_LEFT, y_base + slider_h, PANEL_WIDTH, label_h],
                facecolor=SLOT_BG,
            )
            ax_label.set_xticks([])
            ax_label.set_yticks([])
            for spine in ax_label.spines.values():
                spine.set_edgecolor(PANEL_BORDER)
            ax_label.set_visible(False)
            self.label_axes.append(ax_label)

            # Slider axis (bottom part of slot)
            ax_slot = fig.add_axes(
                [PANEL_LEFT, y_base, PANEL_WIDTH, slider_h],
                facecolor=SLOT_BG,
            )
            ax_slot.set_xticks([])
            ax_slot.set_yticks([])
            for spine in ax_slot.spines.values():
                spine.set_color(PANEL_BORDER)
            ax_slot.set_visible(False)
            self.slot_axes.append(ax_slot)

        # Collect all panel axes for event filtering
        self._all_axes = (
            [self.ax_panel, self.ax_btn_add, self.ax_btn_rem]
            + self.label_axes
            + self.slot_axes
        )

        # Click-to-select: detect clicks on label axes
        self._cid_label_click = fig.canvas.mpl_connect(
            "button_press_event", self._on_label_clicked
        )

    @property
    def axes(self) -> list:
        """All axes owned by this panel (for inaxes guard checks)."""
        return list(self._all_axes)

    def _on_label_clicked(self, event) -> None:
        """Select worker when its label axis is clicked."""
        if event.button != 1 or event.inaxes is None:
            return
        for i, ax in enumerate(self.label_axes):
            if event.inaxes is ax and i < self._worker_count:
                self.callbacks.on_select(i)
                return

    def _on_add_clicked(self, event) -> None:
        if self._worker_count >= MAX_SLOTS:
            return
        self.callbacks.on_add()

    def _on_rem_clicked(self, event) -> None:
        if self._worker_count <= 1:
            return
        self.callbacks.on_remove(self._active_idx)

    def update_worker_count(self, count: int) -> None:
        """Update the title to reflect current worker count."""
        self._worker_count = count
        self.title_text.set_text(f"Workers: {count}")

    def set_slot_visible(self, index: int, visible: bool) -> None:
        """Show or hide a slot axis by index."""
        if 0 <= index < MAX_SLOTS:
            self.label_axes[index].set_visible(visible)
            self.slot_axes[index].set_visible(visible)

    def _create_slider(self, index: int, speed: float, color: str) -> Slider:
        """Create a Slider widget in the given slot axis."""
        ax = self.slot_axes[index]
        slider = Slider(
            ax, "", SLIDER_MIN, SLIDER_MAX,
            valinit=speed, valstep=0.1,
            color=color, track_color=SLOT_BG,
        )
        slider.valtext.set_color(TEXT_COLOR)
        slider.valtext.set_fontfamily("monospace")
        slider.valtext.set_fontsize(7)
        return slider

    def _setup_label(self, index: int, name: str, color: str,
                     is_active: bool = False) -> None:
        """Set up robot name and color swatch in the label axis."""
        ax = self.label_axes[index]
        ax.clear()
        ax.set_xticks([])
        ax.set_yticks([])
        ax.set_facecolor(ACTIVE_BG if is_active else SLOT_BG)

        border_color = ACCENT_COLOR if is_active else PANEL_BORDER
        for spine in ax.spines.values():
            spine.set_edgecolor(border_color)

        swatch = Rectangle((0.02, 0.15), 0.06, 0.7,
                            transform=ax.transAxes, facecolor=color,
                            edgecolor="white", linewidth=0.5, clip_on=False)
        ax.add_patch(swatch)
        self._swatch_patches[index] = swatch

        text_color = TEXT_COLOR if is_active else DIM_TEXT
        font_weight = "bold" if is_active else "normal"
        txt = ax.text(0.12, 0.5, name, transform=ax.transAxes,
                       ha="left", va="center", fontsize=7,
                       color=text_color, fontfamily="monospace",
                       fontweight=font_weight)
        self._label_texts[index] = txt

    def _clear_all_slots(self) -> None:
        """Remove all sliders and labels from slot axes."""
        for i in range(MAX_SLOTS):
            if self._sliders[i] is not None:
                self.slot_axes[i].clear()
                self.slot_axes[i].set_xticks([])
                self.slot_axes[i].set_yticks([])
                self._sliders[i] = None
                self._slider_cids[i] = None
            self.label_axes[i].clear()
            self._label_texts[i] = None
            self._swatch_patches[i] = None

    def refresh(self, workers: list, active_idx: int) -> None:
        """Update panel state to match current workers.

        Args:
            workers: list of worker dicts with keys 'robot' (RobotConfig) and 'color'.
            active_idx: index of the currently selected worker.
        """
        worker_count = len(workers)
        count_changed = worker_count != self._worker_count
        self._worker_count = worker_count
        self._active_idx = active_idx

        # Update count label
        self.title_text.set_text(f"Workers: {worker_count}")

        # Rebuild all sliders when worker count changes (indices shift on remove)
        if count_changed:
            self._clear_all_slots()

        for i in range(MAX_SLOTS):
            visible = i < worker_count
            self.label_axes[i].set_visible(visible)
            self.slot_axes[i].set_visible(visible)

            if not visible:
                continue

            w = workers[i]
            robot = w["robot"]
            color = w["color"]

            # Set up label with name + color swatch + active highlight
            self._setup_label(i, robot.name, color, is_active=(i == active_idx))

            # Create or update slider
            existing = self._sliders[i]
            if existing is not None:
                # Update value without triggering callback
                existing.eventson = False
                existing.set_val(robot.speed)
                existing.eventson = True
                existing.poly.set_facecolor(color)
            else:
                self.slot_axes[i].clear()
                self.slot_axes[i].set_facecolor(SLOT_BG)
                for spine in self.slot_axes[i].spines.values():
                    spine.set_color(PANEL_BORDER)
                slider = self._create_slider(i, robot.speed, color)
                cid = slider.on_changed(
                    lambda val, idx=i: self.callbacks.on_speed_change(idx, val)
                )
                self._sliders[i] = slider
                self._slider_cids[i] = cid

        # Update button enabled/disabled appearance
        dim_color = "#555555"
        if worker_count >= MAX_SLOTS:
            self.btn_add.label.set_color(dim_color)
        else:
            self.btn_add.label.set_color(TEXT_COLOR)

        if worker_count <= 1:
            self.btn_rem.label.set_color(dim_color)
        else:
            self.btn_rem.label.set_color(TEXT_COLOR)

        self.fig.canvas.draw_idle()

    def hide(self) -> None:
        """Hide all panel axes before animation starts."""
        for ax in self._all_axes:
            ax.set_visible(False)
        self.fig.canvas.draw_idle()
