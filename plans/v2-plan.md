# simpy-cobot Implementation Plan v2

## 1. Assumptions

**A1. 2D floor plan.** The floor is a flat 2D rectangular space (width × height in arbitrary length units). All entity positions are (x, y) coordinates within this space.

**A2. Straight-line movement.** Robots move between entities in straight lines (Euclidean distance). No pathfinding, no obstacle avoidance. Travel time = distance / speed. Zero-distance moves are valid (travel time = 0). Obstacle-aware routing is an identified extension point.

**A3. Entity types: shelves initially.** The initial scope models shelves as the only entity type. Workstations and furniture are extension points — the config schema supports them via a generic `type` field, but simulation logic only handles shelves for now.

**A4. Single robot initially.** The initial scenario has one robot. The config schema and simulation support multiple robots via explicit task-to-robot assignment in config. No robot-robot collision or coordination is modeled.

**A5. Fixed component count.** The config specifies a fixed number of components on the source shelf (via entity `capacity`). The simulation ends when all tasks are complete (or when `run_duration` is reached, whichever comes first). Empty task lists are valid — simulation completes immediately.

**A6. Pick and place durations.** Each robot has configurable `pick_time` and `place_time`. These are fixed values per robot, not distributions — keeping it simple for first evaluation.

**A7. One component per trip.** A robot carries one component at a time: pick one from source → move → place at destination → return → repeat.

**A8. No breakdowns.** Robots do not fail. 100% uptime.

**A9. Time unit agnostic.** The simulation uses abstract time units. The user maps them to seconds, minutes, etc. via their config values.

**A10. Ease of use contract.** Any change to floor layout (move a shelf, change robot speed, adjust pick/place time, change component count) must require only a config edit. If a layout change requires touching Python code, that is a design failure.

**A11. Source capacity, destination unbounded.** Entity `capacity` represents how many components are available to pick from that entity. Destination capacity is unbounded — components can always be placed. This keeps the initial model simple. Bounded destination capacity is an extension point.

## 2. Design Decisions

**D1. JSON configs.**
- Rationale: `json` is stdlib. Config structure maps naturally to JSON objects.
- Rejected: YAML (requires PyYAML), TOML (less natural for nested entity lists).

**D2. `dataclasses` for all domain models.**
- Rationale: Stdlib, zero dependencies. `__post_init__` for validation.
- Rejected: pydantic (unnecessary dependency at this scope).

**D3. Position as a simple (x, y) tuple field, distance as a function.**
- `distance(a: Position, b: Position) -> float` uses `math.hypot`.
- Rationale: No Point class needed — a tuple and a function are simpler.
- Rejected: Custom Point/Vector class (over-engineering for distance-only usage).

**D4. `simpy.Resource` for robots.**
- A robot is a `simpy.Resource(capacity=1)`. When multiple tasks target the same robot, they queue.
- Rationale: Matches SimPy idiom. Natural contention model.
- Rejected: No resource (works for single robot but breaks with multiple).

**D5. Event log in `models.py`, metrics computed post-run.**
- Robot processes log timestamped `Event` objects (depart, arrive, pick, place) to a shared list.
- In-memory log is appropriate for runs under ~10M events. Log a warning if event count exceeds 100K. File-backed log is the extension path.
- Rationale: Separates simulation from analysis.
- Rejected: Real-time metric callbacks (couples sim to analysis).

**D6. Flat module layout: 4 source files.**
- `models.py` — dataclasses (Entity, RobotConfig, RobotState, Task, ScenarioConfig, Event), config loading, distance function.
- `sim.py` — SimPy environment, robot process, simulation runner.
- `metrics.py` — event log → KPIs, report formatting.
- `cli.py` — argparse entry point.
- Rationale: Minimal, clear separation. ~150-250 lines each. `load_config` is the first extraction candidate if `models.py` exceeds ~300 lines.

**D7. Seeded RNG per simulation run.**
- `random.Random(seed)` instance per run. Even though A6 uses fixed durations, the infrastructure is in place for distributions.
- Rationale: Future-proofs reproducibility at zero cost.

**D8. Config schema designed for growth.**
- Entities have a `type` field. Tasks have a `type` field and explicit `robot` assignment. Unknown types raise a clear error.

**D9. Mutable robot state separate from config.**
- `RobotConfig` is immutable config data (speed, pick_time, place_time, start_position). `RobotState` is mutable simulation state (current_position). `RobotState` is created per robot at sim start and passed to `task_process`. This separation ensures config remains pure data and sim state is isolated.
- Rationale: Prevents config contamination with runtime state. Scales to multiple robots with concurrent tasks.

**D10. Explicit task-to-robot assignment in config.**
- Each `Task` has a `robot` field naming the robot responsible. This is explicit and simple.
- Rationale: No implicit assignment strategy needed. The user decides which robot does what — consistent with the ease-of-use principle (user controls the layout and workflow).
- Rejected: Automatic assignment (nearest robot, round-robin) — adds complexity and removes user control.

## 3. Phase-Based Implementation

### Phase 1: Foundation
**Scope:** Project skeleton, domain models, config loading, distance math.
**Dependencies:** None.
**Deliverables:**
- `pyproject.toml` — metadata, `simpy` + `pytest` deps, entry point.
- `src/simpy_cobot/__init__.py`
- `src/simpy_cobot/models.py`:
  - `Position = tuple[float, float]` type alias.
  - `distance(a: Position, b: Position) -> float` — Euclidean distance via `math.hypot`.
  - `@dataclass Entity` — name, type (str), position (Position), capacity (int, components available to pick; destination capacity is unbounded).
  - `@dataclass RobotConfig` — name, speed (float), pick_time (float), place_time (float), start_position (Position).
  - `@dataclass Task` — type (str, e.g. "move_components"), source (entity name), destination (entity name), count (int), robot (robot name).
  - `@dataclass ScenarioConfig` — name, floor_width, floor_height, entities (list), robots (list), tasks (list), seed (int), run_duration (float | None).
  - `@dataclass Event` — timestamp (float), robot_name (str), event_type (str: depart/arrive/pick/place), entity_name (str), component_id (int | None).
  - `EventLog = list[Event]`
  - `load_config(path: str) -> ScenarioConfig` — reads JSON, validates:
    - All entity positions within floor bounds.
    - All task source/destination reference existing entities.
    - All task `robot` field references existing robot.
    - All speeds, times, counts are positive.
    - Source entity capacity ≥ sum of task counts referencing it as source.
    - Negative speed, zero speed → error.
- `configs/two_shelves.json` — two shelves 10 units apart, 1 robot, 20 components to move.
- `configs/two_shelves_closer.json` — same but shelves 5 units apart (for comparison).
- `tests/unit/test_models.py`:
  - `distance()`: known pairs, zero distance, diagonal.
  - Config loading: valid JSON → correct dataclasses.
  - Validation errors: entity out of bounds, task references missing entity, task references missing robot, negative speed, source capacity < total task count from that source.

### Phase 2: Simulation Core
**Scope:** SimPy processes for robot movement and pick/place.
**Dependencies:** Phase 1.
**Deliverables:**
- `src/simpy_cobot/sim.py`:
  - `@dataclass RobotState` — current_position (Position). Created per robot at sim start from `RobotConfig.start_position`.
  - `run_simulation(config: ScenarioConfig) -> EventLog`:
    - Creates SimPy env, entity dict, robot resources, robot states.
    - For each task, spawns `task_process` with the assigned robot's resource and state.
    - Runs until all tasks complete or `run_duration` reached.
    - Returns event log. Logs warning if event count exceeds 100K.
  - `task_process(env, robot_resource, robot_state, robot_config, source_entity, dest_entity, count, log)` — generator:
    - Request robot_resource (queue if busy).
    - For each component (1 to count):
      - Move to source: compute `distance(robot_state.current_position, source.position) / speed`. Log depart, `yield env.timeout(travel_time)`, log arrive, update `robot_state.current_position`.
      - Pick: `yield env.timeout(pick_time)`, log pick.
      - Move to destination: compute `distance(source.position, dest.position) / speed`. Log depart, `yield env.timeout(travel_time)`, log arrive, update `robot_state.current_position`.
      - Place: `yield env.timeout(place_time)`, log place.
    - Release robot_resource.
  - Empty task list → simulation completes immediately, returns empty log.
- `tests/unit/test_sim.py`:
  - Single trip (1 component): verify event timestamps — travel = d/speed, then pick_time, then travel, then place_time.
  - Multiple components (n=5): total_time = first_trip + (n-1) × (return_travel + pick + forward_travel + place). Verify first trip uses `distance(start_position, source)`.
  - Zero-distance scenario: source and dest at same position → total_time = n × (pick + place), travel_time = 0.
  - Asymmetric first trip: robot starts at (0,0), source at (3,0), dest at (10,0). First trip travel ≠ subsequent return travel. Verify timestamps.
  - Empty task list: simulation returns empty log, no error.
  - Seeded runs produce identical logs.

### Phase 3: Metrics
**Scope:** KPI computation from event log.
**Dependencies:** Phase 2.
**Deliverables:**
- `src/simpy_cobot/metrics.py`:
  - `@dataclass RobotMetrics` — total_travel_time, total_pick_time, total_place_time, total_idle_time, utilization, distance_traveled, trip_count, avg_trip_time.
  - `@dataclass ScenarioMetrics` — total_time, throughput (components/time), robot_metrics (dict[str, RobotMetrics]), components_moved.
  - `compute_metrics(log: EventLog, config: ScenarioConfig) -> ScenarioMetrics`.
    - Empty log → total_time=0, throughput=0, components_moved=0 (no division by zero).
  - `format_report(metrics: ScenarioMetrics) -> str` — plain text table.
  - `format_comparison(metrics_list: list[tuple[str, ScenarioMetrics]]) -> str` — side-by-side table.
- `tests/unit/test_metrics.py`:
  - Hand-crafted event logs → expected KPIs.
  - Throughput = components_moved / total_time.
  - Utilization = (travel + pick + place) / total_time.
  - Distance = sum of trip distances.
  - Empty log → throughput=0, no errors.
  - Zero travel time → utilization reflects pick+place only.
- `tests/integration/test_sim_metrics.py`:
  - Two-shelves with known geometry: throughput ±1% of analytical.
  - Closer shelves → higher throughput.

### Phase 4: CLI + Comparison
**Scope:** Entry point, run and compare commands.
**Dependencies:** Phase 3.
**Deliverables:**
- `src/simpy_cobot/cli.py`:
  - `run` subcommand: load config → run sim → compute metrics → print report.
  - `compare` subcommand: load N configs → run each → print side-by-side comparison.
  - `--seed` override.
  - `--output csv` option.
- `src/simpy_cobot/__main__.py`
- `tests/integration/test_cli.py`:
  - `run` exits 0, output contains metric names.
  - `compare` shows columns per scenario.
- `tests/acceptance/test_scenarios.py`:
  - **R1 (ease of use):** Two configs differing only in shelf position → both run, produce different metrics.
  - **R2 (feasibility):** Baseline scenario completes, throughput > 0, utilization in [0, 1].
  - **R3 (comparison):** Closer shelves → higher throughput.
  - **R4 (reproducibility):** Same config + same seed = identical metrics.
  - **R5 (analytical):** 1 robot, 2 shelves at known distance, fixed times → total_time = first_leg + (n-1) × round_trip_time + final_pick_place. Assert ±1%.

## 4. QA Plan (V-Model)

### Unit Tests (`tests/unit/`)
| Test File | Verifies | Pass Criteria |
|-----------|----------|---------------|
| `test_models.py` | Distance math, config loading, validation | `distance()` correct; valid JSON → correct dataclass; invalid configs → clear errors; bidirectional entity/robot refs validated |
| `test_sim.py` | Robot movement, pick/place timing, edge cases | Timestamps match d/speed math; zero-distance works; asymmetric first trip correct; empty tasks → empty log; seeded identical |
| `test_metrics.py` | KPI computation from hand-crafted logs | Throughput, utilization, distance match hand-calc; empty log → zero metrics; zero travel → pick+place utilization |

### Integration Tests (`tests/integration/`)
| Test File | Verifies | Pass Criteria |
|-----------|----------|---------------|
| `test_sim_metrics.py` | Sim → metrics pipeline | Known geometry → throughput ±1% analytical; closer shelves → higher throughput |
| `test_cli.py` | CLI wiring | `run` exits 0 with metrics; `compare` shows per-scenario columns |

### Acceptance Tests (`tests/acceptance/`)
| Test File | Verifies | Pass Criteria |
|-----------|----------|---------------|
| `test_scenarios.py` | End-to-end against requirements R1-R5 | Each requirement has a named test with concrete pass/fail |

### Traceability Matrix
| Requirement | Acceptance | Integration | Unit |
|-------------|-----------|-------------|------|
| R1. Ease of use | `test_config_only_layout_change` | `test_cli::test_run` | `test_models::test_load_config` |
| R2. Feasibility | `test_baseline_feasibility` | `test_sim_metrics::test_known_geometry` | `test_sim::test_single_trip` |
| R3. Comparison | `test_closer_shelves_faster` | `test_sim_metrics::test_closer_is_faster` | `test_metrics::test_throughput` |
| R4. Reproducibility | `test_reproducibility` | — | `test_sim::test_seeded_identical` |
| R5. Analytical | `test_analytical_total_time` | `test_sim_metrics::test_known_geometry` | `test_sim::test_timing_math` |

---

## Review Agent Critiques Addressed

1. **[BLOCKER fixed]** Zero-distance simulation test added to Phase 2 `test_sim.py`. Also added zero-travel metrics test in Phase 3.
2. **[CONCERN fixed]** `@dataclass RobotState` with `current_position` added to Phase 2 `sim.py`, separate from `RobotConfig`. `task_process` receives and mutates `RobotState`.
3. **[CONCERN fixed]** `Task` now has explicit `robot` field (D10). User assigns tasks to robots in config. Validation in `load_config` checks the reference.
4. **[CONCERN fixed]** A11 added: source capacity = available to pick, destination unbounded. Documented and testable.
5. **[CONCERN fixed]** Empty task list test added to Phase 2. `compute_metrics` handles empty log (throughput=0, no division by zero).
6. **[CONCERN fixed]** Asymmetric first trip test added to Phase 2 `test_sim.py`. First trip uses `distance(start_position, source)`, subsequent use `distance(dest, source)`.
7. **[CONCERN fixed]** CLAUDE.md updated: `ScenarioConfig` replaces `FloorPlan` in module description.
