---
name: feedback_design_principles
description: Minimalistic design, config-driven, V-Model SDLC — no over-engineering, stdlib first, test at every V-level
type: feedback
---

Minimalistic, config-driven, V-Model.

**Why:** User wants fast iteration without bloat. Physical buildout is expensive — simulation must be lean and trustworthy, not over-abstracted.

**How to apply:**
- **Minimal by default**: dataclasses over pydantic, functions over classes, flat modules over deep package trees. Add complexity only when forced.
- Layouts in config files (YAML/JSON), not code. Changing a layout = changing a config.
- Every run emits structured metrics. Seeded RNG for reproducibility.
- **V-Model testing**: unit tests for pure logic, integration tests for module handoffs, acceptance tests for full scenario KPIs. Write tests at the matching V-level alongside code.
- Do not add libraries, layers, or abstractions without clear justification.
