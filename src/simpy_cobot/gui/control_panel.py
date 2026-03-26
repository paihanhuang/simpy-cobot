"""Control panel for entity and worker management -- right-side UI panel."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, List

import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
from matplotlib.widgets import Button, Slider

MAX_SLOTS = 8
MAX_ENTITY_SLOTS = 4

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

# Entity role colors
ROLE_COLORS = {
    "SRC": "#3498db",   # blue
    "INT": "#9b59b6",   # purple
    "DST": "#e74c3c",   # red
    "---": "#777777",   # gray (standalone)
}


CAPACITY_PRESETS = [0, 5, 10, 20, 50]


@dataclass
class PanelCallbacks:
    on_add: Callable[[], None]
    on_remove: Callable[[int], None]
    on_speed_change: Callable[[int, float], None]
    on_select: Callable[[int], None]
    on_entity_add: Callable[[], None]
    on_entity_remove: Callable[[int], None]
    on_entity_select: Callable[[int], None]
    on_entity_capacity_cycle: Callable[[int], None]
    on_entity_link: Callable[[], None]
    on_reset: Callable[[], None]
    on_start: Callable[[], None] = lambda: None
    on_stop: Callable[[], None] = lambda: None


class ControlPanel:
    """Right-side panel with entity slots above worker slots."""

    def __init__(self, fig: plt.Figure, callbacks: PanelCallbacks):
        self.fig = fig
        self.callbacks = callbacks

        # --- Entity section (top) ---
        # Entity title
        entity_title_y = PANEL_BOTTOM + PANEL_HEIGHT - 0.06
        self.ax_entity_title = fig.add_axes(
            [PANEL_LEFT, entity_title_y, PANEL_WIDTH, 0.06],
            facecolor=PANEL_BG,
        )
        self.ax_entity_title.set_xticks([])
        self.ax_entity_title.set_yticks([])
        for spine in self.ax_entity_title.spines.values():
            spine.set_color(PANEL_BORDER)
        self.entity_title_text = self.ax_entity_title.text(
            0.5, 0.55, "Workstations: 0", transform=self.ax_entity_title.transAxes,
            ha="center", va="center", fontsize=10, color=TEXT_COLOR,
            fontweight="bold", fontfamily="monospace",
        )

        # [+Entity] and [-Entity] buttons
        entity_btn_y = entity_title_y - 0.05
        btn_h = 0.04
        btn_gap = 0.01
        half_w = (PANEL_WIDTH - btn_gap) / 2

        self.ax_btn_entity_add = fig.add_axes(
            [PANEL_LEFT, entity_btn_y, half_w, btn_h],
            facecolor=BUTTON_BG,
        )
        self.ax_btn_entity_rem = fig.add_axes(
            [PANEL_LEFT + half_w + btn_gap, entity_btn_y, half_w, btn_h],
            facecolor=BUTTON_BG,
        )

        self.btn_entity_add = Button(self.ax_btn_entity_add, "[+Entity]",
                                     color=BUTTON_BG, hovercolor=BUTTON_HOVER)
        self.btn_entity_rem = Button(self.ax_btn_entity_rem, "[-Entity]",
                                     color=BUTTON_BG, hovercolor=BUTTON_HOVER)

        for btn in (self.btn_entity_add, self.btn_entity_rem):
            btn.label.set_color(TEXT_COLOR)
            btn.label.set_fontfamily("monospace")
            btn.label.set_fontweight("bold")
            btn.label.set_fontsize(8)

        for ax_btn in (self.ax_btn_entity_add, self.ax_btn_entity_rem):
            for spine in ax_btn.spines.values():
                spine.set_color(PANEL_BORDER)

        self.btn_entity_add.on_clicked(self._on_entity_add_clicked)
        self.btn_entity_rem.on_clicked(self._on_entity_rem_clicked)

        # [Link] button below add/remove
        link_btn_y = entity_btn_y - btn_h - btn_gap
        self.ax_btn_link = fig.add_axes(
            [PANEL_LEFT, link_btn_y, PANEL_WIDTH, btn_h],
            facecolor=BUTTON_BG,
        )
        self.btn_link = Button(self.ax_btn_link, "[Link]",
                               color=BUTTON_BG, hovercolor=BUTTON_HOVER)
        self.btn_link.label.set_color(TEXT_COLOR)
        self.btn_link.label.set_fontfamily("monospace")
        self.btn_link.label.set_fontweight("bold")
        self.btn_link.label.set_fontsize(8)
        for spine in self.ax_btn_link.spines.values():
            spine.set_color(PANEL_BORDER)
        self.btn_link.on_clicked(self._on_link_clicked)

        # Pre-allocate entity label slots (no slider -- just text)
        self._entity_count = 0
        self._active_entity_idx = 0
        self.entity_label_axes: List[plt.Axes] = []
        self._entity_label_texts: List[plt.Text | None] = [None] * MAX_ENTITY_SLOTS
        self._entity_swatch_patches: List[plt.Rectangle | None] = [None] * MAX_ENTITY_SLOTS

        entity_slot_start_y = link_btn_y - 0.01
        entity_label_h = 0.025
        entity_slot_gap = 0.005

        for i in range(MAX_ENTITY_SLOTS):
            y_base = entity_slot_start_y - (i + 1) * (entity_label_h + entity_slot_gap)
            ax_label = fig.add_axes(
                [PANEL_LEFT, y_base, PANEL_WIDTH, entity_label_h],
                facecolor=SLOT_BG,
            )
            ax_label.set_xticks([])
            ax_label.set_yticks([])
            for spine in ax_label.spines.values():
                spine.set_edgecolor(PANEL_BORDER)
            ax_label.set_visible(False)
            self.entity_label_axes.append(ax_label)

        # --- Worker section (below entities) ---
        # Calculate worker section start: after max entity slots
        worker_section_y = (entity_slot_start_y
                            - MAX_ENTITY_SLOTS * (entity_label_h + entity_slot_gap)
                            - 0.02)

        # Worker title
        self.ax_panel = fig.add_axes(
            [PANEL_LEFT, worker_section_y - 0.04, PANEL_WIDTH, 0.04],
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

        # [+] and [-] worker buttons
        worker_btn_y = worker_section_y - 0.09
        self.ax_btn_add = fig.add_axes(
            [PANEL_LEFT, worker_btn_y, half_w, btn_h],
            facecolor=BUTTON_BG,
        )
        self.ax_btn_rem = fig.add_axes(
            [PANEL_LEFT + half_w + btn_gap, worker_btn_y, half_w, btn_h],
            facecolor=BUTTON_BG,
        )

        self.btn_add = Button(self.ax_btn_add, "[+]", color=BUTTON_BG,
                              hovercolor=BUTTON_HOVER)
        self.btn_rem = Button(self.ax_btn_rem, "[-]", color=BUTTON_BG,
                              hovercolor=BUTTON_HOVER)

        for btn in (self.btn_add, self.btn_rem):
            btn.label.set_color(TEXT_COLOR)
            btn.label.set_fontfamily("monospace")
            btn.label.set_fontweight("bold")

        for ax_btn in (self.ax_btn_add, self.ax_btn_rem):
            for spine in ax_btn.spines.values():
                spine.set_color(PANEL_BORDER)

        self.btn_add.on_clicked(self._on_add_clicked)
        self.btn_rem.on_clicked(self._on_rem_clicked)

        self._worker_count = 0
        self._active_idx = 0

        # Pre-allocate 8 worker slot pairs: label axis + slider axis, all hidden
        self.label_axes: List[plt.Axes] = []
        self.slot_axes: List[plt.Axes] = []
        self._sliders: List[Slider | None] = [None] * MAX_SLOTS
        self._slider_cids: List[int | None] = [None] * MAX_SLOTS
        self._label_texts: List[plt.Text | None] = [None] * MAX_SLOTS
        self._swatch_patches: List[plt.Rectangle | None] = [None] * MAX_SLOTS

        slot_start_y = worker_btn_y - 0.02
        label_h = 0.02
        slider_h = 0.025
        slot_gap = 0.005

        for i in range(MAX_SLOTS):
            total_slot_h = label_h + slider_h
            y_base = slot_start_y - (i + 1) * (total_slot_h + slot_gap)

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

        # Action buttons: [Start] [Stop] [Reset] in a row at the bottom
        action_btn_y = PANEL_BOTTOM
        action_btn_w = (PANEL_WIDTH - 2 * btn_gap) / 3

        self.ax_btn_start = fig.add_axes(
            [PANEL_LEFT, action_btn_y, action_btn_w, btn_h],
            facecolor=BUTTON_BG,
        )
        self.ax_btn_stop = fig.add_axes(
            [PANEL_LEFT + action_btn_w + btn_gap, action_btn_y, action_btn_w, btn_h],
            facecolor=BUTTON_BG,
        )
        self.ax_btn_reset = fig.add_axes(
            [PANEL_LEFT + 2 * (action_btn_w + btn_gap), action_btn_y, action_btn_w, btn_h],
            facecolor=BUTTON_BG,
        )

        self.btn_start = Button(self.ax_btn_start, "Start",
                                color=BUTTON_BG, hovercolor=BUTTON_HOVER)
        self.btn_stop = Button(self.ax_btn_stop, "Stop",
                               color=BUTTON_BG, hovercolor=BUTTON_HOVER)
        self.btn_reset = Button(self.ax_btn_reset, "Reset",
                                color=BUTTON_BG, hovercolor=BUTTON_HOVER)

        for btn in (self.btn_start, self.btn_stop, self.btn_reset):
            btn.label.set_color(TEXT_COLOR)
            btn.label.set_fontfamily("monospace")
            btn.label.set_fontweight("bold")
            btn.label.set_fontsize(8)

        self._action_axes = [self.ax_btn_start, self.ax_btn_stop, self.ax_btn_reset]
        for ax_btn in self._action_axes:
            for spine in ax_btn.spines.values():
                spine.set_color(PANEL_BORDER)

        self.btn_start.on_clicked(self._on_start_clicked)
        self.btn_stop.on_clicked(self._on_stop_clicked)
        self.btn_reset.on_clicked(self._on_reset_clicked)

        # Start in edit mode: Stop disabled
        self.set_mode("edit")

        # Collect all panel axes for event filtering
        self._all_axes = (
            [self.ax_entity_title, self.ax_btn_entity_add, self.ax_btn_entity_rem,
             self.ax_btn_link]
            + self.entity_label_axes
            + [self.ax_panel, self.ax_btn_add, self.ax_btn_rem]
            + self.label_axes
            + self.slot_axes
            + self._action_axes
        )

        # Click-to-select: detect clicks on label axes (workers and entities)
        self._cid_label_click = fig.canvas.mpl_connect(
            "button_press_event", self._on_label_clicked
        )

    @property
    def axes(self) -> list:
        """All axes owned by this panel (for inaxes guard checks)."""
        return list(self._all_axes)

    def _on_label_clicked(self, event) -> None:
        """Select worker or entity when its label axis is clicked.

        Left-click selects; right-click on entity label cycles capacity.
        """
        if event.inaxes is None:
            return
        # Check entity labels first
        for i, ax in enumerate(self.entity_label_axes):
            if event.inaxes is ax and i < self._entity_count:
                if event.button == 3:
                    self.callbacks.on_entity_capacity_cycle(i)
                elif event.button == 1:
                    self.callbacks.on_entity_select(i)
                return
        if event.button != 1:
            return
        # Then worker labels
        for i, ax in enumerate(self.label_axes):
            if event.inaxes is ax and i < self._worker_count:
                self.callbacks.on_select(i)
                return

    def _on_link_clicked(self, event) -> None:
        if self._entity_count < 2:
            return
        self.callbacks.on_entity_link()

    def _on_start_clicked(self, event) -> None:
        if getattr(self, "_mode", "edit") != "edit":
            return
        self.callbacks.on_start()

    def _on_stop_clicked(self, event) -> None:
        if getattr(self, "_mode", "edit") != "running":
            return
        self.callbacks.on_stop()

    def _on_reset_clicked(self, event) -> None:
        if getattr(self, "_mode", "edit") != "edit":
            return
        self.callbacks.on_reset()

    def _on_entity_add_clicked(self, event) -> None:
        if self._entity_count >= MAX_ENTITY_SLOTS:
            return
        self.callbacks.on_entity_add()

    def _on_entity_rem_clicked(self, event) -> None:
        if self._entity_count <= 0:
            return
        self.callbacks.on_entity_remove(self._active_entity_idx)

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
        """Show or hide a worker slot axis by index."""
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

    def _setup_entity_label(self, index: int, name: str, role: str,
                            capacity: int, role_color: str,
                            is_active: bool = False) -> None:
        """Set up entity name, role, and capacity in an entity label axis."""
        ax = self.entity_label_axes[index]
        ax.clear()
        ax.set_xticks([])
        ax.set_yticks([])
        ax.set_facecolor(ACTIVE_BG if is_active else SLOT_BG)

        border_color = ACCENT_COLOR if is_active else PANEL_BORDER
        for spine in ax.spines.values():
            spine.set_edgecolor(border_color)

        swatch = Rectangle((0.02, 0.15), 0.06, 0.7,
                            transform=ax.transAxes, facecolor=role_color,
                            edgecolor="white", linewidth=0.5, clip_on=False)
        ax.add_patch(swatch)
        self._entity_swatch_patches[index] = swatch

        text_color = TEXT_COLOR if is_active else DIM_TEXT
        font_weight = "bold" if is_active else "normal"
        cap_str = f" {capacity}" if capacity > 0 else ""
        label = f"{name} {role}{cap_str}"
        txt = ax.text(0.12, 0.5, label, transform=ax.transAxes,
                       ha="left", va="center", fontsize=7,
                       color=text_color, fontfamily="monospace",
                       fontweight=font_weight)
        self._entity_label_texts[index] = txt

    def _clear_all_slots(self) -> None:
        """Remove all sliders and labels from worker slot axes."""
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

    def refresh_entities(self, entities: list, active_entity_idx: int,
                         role_map: dict[str, str]) -> None:
        """Update entity panel slots.

        Args:
            entities: list of Entity objects.
            active_entity_idx: index of the currently selected entity.
            role_map: dict mapping entity name to role string ("SRC", "INT", "DST", "---").
        """
        entity_count = len(entities)
        self._entity_count = entity_count
        self._active_entity_idx = active_entity_idx

        self.entity_title_text.set_text(f"Workstations: {entity_count}")

        for i in range(MAX_ENTITY_SLOTS):
            visible = i < entity_count
            self.entity_label_axes[i].set_visible(visible)

            if not visible:
                continue

            entity = entities[i]
            role = role_map.get(entity.name, "---")
            role_color = ROLE_COLORS.get(role, ROLE_COLORS["---"])
            self._setup_entity_label(
                i, entity.name, role, entity.capacity, role_color,
                is_active=(i == active_entity_idx),
            )

        # Update button appearance
        dim_color = "#555555"
        if entity_count >= MAX_ENTITY_SLOTS:
            self.btn_entity_add.label.set_color(dim_color)
        else:
            self.btn_entity_add.label.set_color(TEXT_COLOR)

        if entity_count <= 0:
            self.btn_entity_rem.label.set_color(dim_color)
        else:
            self.btn_entity_rem.label.set_color(TEXT_COLOR)

    def refresh(self, workers: list, active_idx: int) -> None:
        """Update worker panel state to match current workers.

        Args:
            workers: list of worker dicts with keys 'robot' (RobotConfig) and 'color'.
            active_idx: index of the currently selected worker.
        """
        worker_count = len(workers)
        count_changed = worker_count != self._worker_count
        self._worker_count = worker_count
        self._active_idx = active_idx

        self.title_text.set_text(f"Workers: {worker_count}")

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

            self._setup_label(i, robot.name, color, is_active=(i == active_idx))

            existing = self._sliders[i]
            if existing is not None:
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

    def set_mode(self, mode: str) -> None:
        """Configure button states for 'edit' or 'running' mode.

        Edit mode: Start and Reset enabled, Stop disabled.
        Running mode: Stop enabled, Start and Reset disabled.
        """
        dim_color = "#555555"
        if mode == "edit":
            self.btn_start.label.set_color(TEXT_COLOR)
            self.btn_reset.label.set_color(TEXT_COLOR)
            self.btn_stop.label.set_color(dim_color)
            self.ax_btn_start.set_navigate(True)
            self.ax_btn_reset.set_navigate(True)
            self.ax_btn_stop.set_navigate(False)
        elif mode == "running":
            self.btn_start.label.set_color(dim_color)
            self.btn_reset.label.set_color(dim_color)
            self.btn_stop.label.set_color(TEXT_COLOR)
            self.ax_btn_start.set_navigate(False)
            self.ax_btn_reset.set_navigate(False)
            self.ax_btn_stop.set_navigate(True)
        self._mode = mode

    def hide(self) -> None:
        """Hide panel axes except action buttons (Start/Stop/Reset)."""
        for ax in self._all_axes:
            if ax in self._action_axes:
                continue
            ax.set_visible(False)
        self.fig.canvas.draw_idle()

    def show(self) -> None:
        """Restore visibility of all panel axes."""
        for ax in self._all_axes:
            ax.set_visible(True)
        # Entity slots that exceed current count stay hidden
        for i in range(self._entity_count, MAX_ENTITY_SLOTS):
            self.entity_label_axes[i].set_visible(False)
        # Worker slots that exceed current count stay hidden
        for i in range(self._worker_count, MAX_SLOTS):
            self.label_axes[i].set_visible(False)
            self.slot_axes[i].set_visible(False)
        self.fig.canvas.draw_idle()
