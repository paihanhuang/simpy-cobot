---
name: project_goals
description: Core goals — ease of use for floor plan iteration, evaluate robot workflow efficiency/feasibility before physical buildout
type: project
---

The simpy-cobot project simulates robot workflows on a 2D floor plan using SimPy. Purpose: **first evaluation of efficiency and feasibility** before physical buildout.

Core goals:
1. **Ease of use** — changing floor plan, entity placement (shelves, workstations, furniture), robot routes, robot speeds must be a config edit, not a code change. This is the top priority.
2. **Compare layouts** — run scenario A vs B, see which placement/routing is more efficient.
3. **Measure KPIs** — throughput, travel time, utilization, total completion time.
4. **Iterate fast** — config-driven scenarios, quick runs, side-by-side comparison.

**Initial scenario:** Two shelves apart from each other. Components on shelf A. One robot moves components from shelf A to shelf B.

**Why:** Physical buildout is expensive. Simulation catches bad placements, inefficient routes, and infeasible workflows before any hardware is committed.

**How to apply:** Every feature should serve ease-of-use or evaluation goals. If a layout change requires touching Python code instead of config, that's a design failure.
