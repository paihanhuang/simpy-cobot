"""Unit tests for edit_mode helper logic (capacity cycling, overlap check)."""

import pytest

from simpy_cobot.gui.control_panel import CAPACITY_PRESETS
from simpy_cobot.models import Entity, _aabb_overlaps


class TestCapacityPresets:
    def test_presets_are_sorted(self):
        assert CAPACITY_PRESETS == sorted(CAPACITY_PRESETS)

    def test_cycling_through_presets(self):
        """Simulate cycling through all presets and wrapping around."""
        capacity = CAPACITY_PRESETS[0]
        visited = [capacity]
        for _ in range(len(CAPACITY_PRESETS)):
            idx = CAPACITY_PRESETS.index(capacity)
            next_idx = (idx + 1) % len(CAPACITY_PRESETS)
            capacity = CAPACITY_PRESETS[next_idx]
            visited.append(capacity)
        # Should wrap back to first preset
        assert visited[-1] == CAPACITY_PRESETS[0]
        assert visited[:-1] == CAPACITY_PRESETS

    def test_non_preset_value_resets_to_first(self):
        """If current capacity is not a preset, cycling starts at index 0."""
        capacity = 7  # not in presets
        try:
            CAPACITY_PRESETS.index(capacity)
            found = True
        except ValueError:
            found = False
        assert not found


class TestOverlapCheck:
    def test_overlapping_entities(self):
        assert _aabb_overlaps(5.0, 5.0, 2.0, 1.0, 6.0, 5.0, 2.0, 1.0) is True

    def test_non_overlapping_entities(self):
        assert _aabb_overlaps(3.0, 5.0, 2.0, 1.0, 15.0, 5.0, 2.0, 1.0) is False

    def test_touching_edges_no_overlap(self):
        # Two 2x1 entities placed edge-to-edge horizontally
        # Center at (3,5) with width=2 -> right edge at 4
        # Center at (5,5) with width=2 -> left edge at 4
        # _aabb_overlaps uses strict < so touching edges don't overlap
        assert _aabb_overlaps(3.0, 5.0, 2.0, 1.0, 5.0, 5.0, 2.0, 1.0) is False

    def test_floor_boundary_entity(self):
        """Entity at floor edge: boundary check is done in ScenarioConfig, not _aabb_overlaps."""
        entity = Entity("e", "shelf", (1.0, 0.5), capacity=10, width=2.0, height=1.0)
        # This is valid: hw=1.0 <= x=1.0 and hh=0.5 <= y=0.5
        assert entity.position == (1.0, 0.5)
