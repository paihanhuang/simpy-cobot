# simpy-cobot — Floor Plan Simulation for Robot Workflow Evaluation

Discrete-event simulation (SimPy) of robot workflows on a 2D floor plan. Evaluate placement of shelves, workstations, and furniture, robot routes and speeds, and overall feasibility **before physical buildout**.

The key purpose is **first evaluation of efficiency and feasibility**. Ease of use is paramount — changing a floor plan, moving a shelf, adjusting robot speed should be a config edit, not a code change.

## Tech Stack

- **Python 3.11+**
- **SimPy** — discrete-event simulation
- **pytest** — testing (V-Model)
- Standard library where possible: `dataclasses`, `csv`, `json`, `logging`, `random`, `math`
- Add dependencies only when stdlib is clearly insufficient

## Project Structure

```
simpy-cobot/
├── CLAUDE.md
├── pyproject.toml
├── src/
│   └── simpy_cobot/
│       ├── __init__.py
│       ├── models.py       # dataclasses: ScenarioConfig, Entity, RobotConfig, Task, Event
│       ├── sim.py           # SimPy processes: robot movement, pick/place, task execution
│       ├── metrics.py       # Collectors: throughput, travel time, utilization, feasibility
│       └── cli.py           # Entry point: run, compare
├── configs/                 # JSON scenario definitions (floor plans)
├── plans/                   # Implementation plans (versioned)
└── tests/
    ├── unit/
    ├── integration/
    └── acceptance/
```

## SDLC: V-Model

Each development phase maps to a corresponding verification phase. No phase is skipped.

```
Requirements ──────────────────────── Acceptance Tests
    ╲                                      ╱
     System Design ──────────── Integration Tests
         ╲                            ╱
          Detailed Design ──── Unit Tests
               ╲                ╱
              Implementation
```

| Dev Phase | Artifact | Test Phase | Test Artifact |
|-----------|----------|------------|---------------|
| Requirements | `requirements.md` | Acceptance | `tests/acceptance/` — full scenario runs validate KPIs |
| System Design | `CLAUDE.md`, module boundaries | Integration | `tests/integration/` — modules wired together |
| Detailed Design | Function/class docstrings | Unit | `tests/unit/` — isolated module behavior |
| Implementation | `src/simpy_cobot/*.py` | — | — |

**Rules:**
- Write tests at the matching V-level before or alongside code.
- Acceptance tests are config-driven: load a scenario, run, assert KPI thresholds.
- Integration tests verify module handoffs (sim → metrics, config → sim).
- Unit tests cover pure logic (distance calc, time math, model validation).

## Plan-First Workflow

**No implementation without an approved plan.** Before writing any code, produce a plan and run it through review.

### Plan Structure

Every plan must include:

1. **Assumptions** — What is assumed about inputs, environment, constraints, and scope boundaries.
2. **Design Decisions** — Key choices made (and alternatives rejected), with rationale.
3. **Phase-Based Implementation** — Work broken into ordered phases. Each phase has: scope, deliverables, dependencies on prior phases.
4. **QA Plan** — V-Model test mapping: what is tested at each level (unit, integration, acceptance), pass criteria, and how coverage traces back to requirements.

### Review Agent Protocol

Before presenting a plan to the user, spawn an independent **review agent** to critique it.

**Review agent responsibilities:**
- Evaluate **scalability** — will this design hold as entity count, robot count, or scenario complexity grows?
- Evaluate **maintainability** — is the design easy to change, extend, and debug? Are module boundaries clean?
- Evaluate **rigor** — are assumptions explicit? Are edge cases covered? Does the QA plan have gaps?
- Provide specific, actionable critiques with reasoning.

**How the review works:**
1. I produce a draft plan.
2. I spawn a review agent (via `Agent` tool) with the full plan text and the review agent instructions from `.claude/review-agent.md`.
3. The review agent operates independently — its own context window, its own analysis.
4. The review agent returns critiques.
5. I address all valid critiques and revise the plan.
6. If revisions are substantial, I re-submit to the review agent for a second pass.
7. Only after critiques are resolved do I present the plan to the user for approval.
8. **No code is written until the user approves the plan.**

### Plan Lifecycle

```
Draft Plan → Review Agent Critique → Address Critiques → [Re-review if needed] → Present to User → User Approves → Implement
```

## Design Principles

1. **Ease of use** — Changing a floor plan (move shelf, add workstation, adjust speed, alter route) is a config edit, never a code change. This is the top priority.
2. **Minimal** — Fewest files, classes, and abstractions needed. `dataclasses` over pydantic. Functions over classes when state isn't needed.
3. **Config-driven** — Floor plans, entity placements, robot specs, and task sequences live in JSON configs.
4. **Metrics-first** — Every run emits structured metrics. No run without data.
5. **Reproducible** — Seeded RNG. Same config + same seed = same output.

## Key Domain Concepts

- **Floor Plan** — A 2D space (width × height) containing placed entities. The unit of comparison.
- **Entity** — Anything placed on the floor: shelf, workstation, furniture. Has a position (x, y) and a type.
- **Robot** — A mobile agent with a speed (units/time). Moves between entities along routes to execute tasks.
- **Task** — A unit of work: pick component from entity A, move to entity B, place component. Has action durations (pick time, place time).
- **Route** — The path a robot takes between two entities. Initially: straight-line (Euclidean distance). Travel time = distance / speed.
- **Scenario** — A named JSON config defining a floor plan + robots + tasks. Runnable and comparable.

## Metrics

| Metric | Scope | Description |
|--------|-------|-------------|
| Throughput | Scenario | Components moved per time unit |
| Total Time | Scenario | Time to complete all tasks |
| Travel Time | Robot | Total/avg time spent moving between entities |
| Idle Time | Robot | Time robot is waiting (no task available) |
| Utilization | Robot | % time busy (moving + pick + place) vs total |
| Distance Traveled | Robot | Total distance covered |
| Trip Time | Per-trip | Time for one pick → move → place cycle |

## Commands

```bash
pip install -e ".[dev]"
pytest tests/unit/ -v
pytest tests/integration/ -v
pytest tests/acceptance/ -v
python -m simpy_cobot run configs/two_shelves.json
python -m simpy_cobot compare configs/two_shelves.json configs/two_shelves_closer.json
```
