---
name: user_profile
description: Production line designer — ease of use is key, spatial floor plan focus, minimalistic, V-Model, plan-first
type: user
---

Production line designer focused on robot workflow process design. Primary concern is evaluating efficiency and feasibility of floor plan layouts before committing to physical buildout.

Thinks in terms of: floor plan layout, entity placement (shelves, workstations, furniture), robot routes, robot/worker speeds, and throughput.

**Ease of use is key** — the user explicitly emphasized that changing floor plans, moving entities, adjusting speeds, and altering routes must be trivial config edits. The simulation exists for fast first-pass evaluation, not high-fidelity modeling.

Prefers **minimalistic design** — fewest files, layers, and abstractions needed. Stdlib over third-party libs. Functions over classes when possible.

Follows **SDLC V-Model** — each dev phase has a corresponding test phase.

Requires **plan-first workflow** — complete plan reviewed by independent agent and approved by user before any code.
