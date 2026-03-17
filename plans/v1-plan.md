# simpy-cobot Implementation Plan v1 (Superseded)

> Superseded by v2. Saved for reference. Original plan assumed a linear assembly line with stations and cobots. User feedback shifted scope to spatial floor plan simulation with ease-of-use focus.

## 1. Assumptions

**A1. Linear topology.** The assembly line is a linear sequence of stations. No branching, merging, or parallel paths. Products flow station 1 → station 2 → ... → station N in order.

**A2. Single product type.** All units entering the line are identical — same assembly sequence, same operations at each station. Multi-product mix is out of scope for initial implementation.

**A3. Cobots are the constrained resource.** Each station requires a cobot to operate. A cobot can be dedicated (1 station) or shared (serves adjacent stations, one at a time). Human operators are not modeled. Shared cobots across 3+ stations are supported but without travel time modeling — travel time is an identified extension point. Users should note that 3+ station sharing will serialize all stations on that cobot via FIFO queuing, which may not reflect physical cobot movement behavior.

**A4. Statistical cycle times.** Each station's cycle time is drawn from a configured distribution (fixed, uniform, triangular, or normal with clipping). The distribution type and parameters are defined per station in config.

**A5. Finite buffers with minimum capacity of 1.** Inter-station buffers have configurable max capacity (minimum: 1). Zero-buffer (direct handoff) is not supported in initial scope because `simpy.Store(capacity=0)` blocks all puts. When a downstream buffer is full, the upstream station blocks. When an upstream buffer is empty, the downstream station starves.

**A6. No breakdowns or maintenance.** Stations and cobots do not fail. Uptime is 100%.

**A7. No rework or rejects.** Every product that enters exits as a finished unit.

**A8. Infinite supply.** Raw materials arrive at station 1 with a configurable inter-arrival time (default: 0 for saturated line). The line is never starved at the entry point unless configured to be.

**A9. Warm-up period.** Simulation collects metrics only after a configurable warm-up duration to discard initial transient behavior and measure steady-state performance.

**A10. Time unit agnostic.** The simulation uses abstract time units. The user interprets them as seconds, minutes, etc.

## 2. Design Decisions

**D1. JSON configs (not YAML).**
- Rationale: `json` is stdlib. Minimalism principle says stdlib first.
- Rejected: YAML (requires PyYAML dependency), TOML (`tomllib` is read-only in 3.11+, nested config maps better to JSON).

**D2. `dataclasses` for all domain models.**
- Rationale: Stdlib, zero dependencies, `__post_init__` for validation.
- Rejected: pydantic (heavy dependency), plain dicts (no type safety), NamedTuple (immutable — need mutable state for runtime tracking).

**D3. `simpy.Resource` for cobots, `simpy.Store` for buffers.**
- Rationale: `Resource(capacity=1)` naturally models a cobot serving one station at a time. Shared cobot = single `Resource` requested by multiple station processes. `Store` models FIFO buffers with max capacity — `put()` blocks when full, `get()` blocks when empty.
- Rejected: `Container` (quantity-based, not item-based — we need individual products for cycle time tracking), custom queue (reinvents SimPy primitives).

**D4. Metrics as event log in `models.py`, computed post-run.**
- Each station process logs timestamped `Event` objects to a shared list. Post-run analysis computes KPIs from the log. This keeps simulation code clean — no observer pattern, no callback registration.
- In-memory log is appropriate for runs under ~10M events (typical: stations × products × 4 events/product). For larger runs, file-backed streaming log is the planned extension path.
- Rejected: Real-time callbacks (couples metrics to sim), polling (misses events).

**D5. `argparse` for CLI.**
- Rationale: Stdlib. Two commands (`run`, `compare`) with simple arguments.
- Rejected: click/typer (external dependencies).

**D6. Flat module layout: 4 source files.**
- `models.py` — dataclasses (Station, Cobot, Line, Product, Event), config loading/validation.
- `sim.py` — SimPy environment setup, station process, line runner.
- `metrics.py` — event log → KPI computation, bottleneck detection, reporting.
- `cli.py` — argparse entry point.
- Rationale: Single clear responsibility per file. ~200-300 lines each at initial scope. Split only when a file grows beyond maintainability.
- Rejected: Deeper package tree (premature), single monolith (poor navigability).

**D7. Seeded RNG per simulation run.**
- Each run creates a `random.Random(seed)` instance passed to all distribution samplers. Seed is set in config or overridden via CLI.
- Rejected: Global `random.seed()` (not safe for concurrent runs), numpy RNG (unnecessary dependency).

**D8. Comparison output as plain text table to stdout.**
- Minimal. No charting library needed. User can pipe to file or use `--output csv`.
- Rejected: matplotlib/plotly (heavyweight for v1).

## 3. Phase-Based Implementation

### Phase 1: Foundation
**Scope:** Project skeleton, all domain models, config loading/validation.
**Dependencies:** None.
**Deliverables:**
- `pyproject.toml` — metadata, `simpy` + `pytest` dependencies, `[project.scripts]` entry point.
- `src/simpy_cobot/__init__.py` — version string.
- `src/simpy_cobot/models.py`:
  - `@dataclass CycleTimeDistribution` — type (fixed/uniform/triangular/normal), params, `sample(rng: random.Random) -> float` method.
  - `@dataclass StationConfig` — name, cycle_time distribution, buffer_capacity (min 1), cobot_id.
  - `@dataclass CobotConfig` — id, station_assignments (list of station names).
  - `@dataclass LineConfig` — name, stations list, cobot_configs list, seed, warm_up_duration, run_duration, inter_arrival_time.
  - `@dataclass Product` — id (int), created_at (float).
  - `@dataclass Event` — timestamp, station_name, event_type (enter/start/end/exit), product_id.
  - `EventLog = list[Event]` type alias.
  - `load_config(path: str) -> LineConfig` — reads JSON, validates, returns typed config. Bidirectional validation: every `station.cobot_id` must reference an existing `CobotConfig.id`, and every `CobotConfig.station_assignments` entry must reference an existing station name.
- `configs/baseline.json` — example 5-station line with 3 dedicated + 1 shared cobot.
- `tests/unit/test_models.py`:
  - Valid JSON → correct dataclasses.
  - Invalid JSON → clear error messages.
  - `sample(rng)` returns values within distribution bounds.
  - Cobot referencing nonexistent station → error.
  - Station referencing nonexistent cobot → error.
  - Buffer capacity < 1 → error.

### Phase 2: Simulation Core
**Scope:** SimPy processes for stations, cobots, buffers, line execution.
**Dependencies:** Phase 1 (models, config, Event, Product).
**Deliverables:**
- `src/simpy_cobot/sim.py`:
  - `run_simulation(config: LineConfig) -> EventLog` — creates SimPy env, wires stations with buffers and cobots, runs to completion, returns event log.
  - `station_process(env, station, input_buffer, output_buffer, cobot, rng, log)` — generator: get product from input → request cobot → log enter → process (timeout with sampled cycle time) → log end → release cobot → put product in output.
  - Buffers: `simpy.Store(env, capacity=config.buffer_capacity)` between each station pair.
  - Cobots: `simpy.Resource(env, capacity=1)` — shared cobots are a single Resource referenced by multiple station processes.
  - Source process: generates Products at inter_arrival_time intervals into first buffer.
  - Sink process: pulls from last station's output buffer, records completion event.
- `tests/unit/test_sim.py`:
  - Single-station line: product enters and exits, fixed cycle time → deterministic timestamps.
  - Cobot is acquired and released per product.
  - Seeded RNG produces identical event logs across runs.

### Phase 3: Metrics
**Scope:** KPI computation from event log, bottleneck detection.
**Dependencies:** Phase 2 (event log structure).
**Deliverables:**
- `src/simpy_cobot/metrics.py`:
  - `@dataclass StationMetrics` — utilization, avg_queue, max_queue, avg_cycle_time, starving_pct, blocking_pct.
  - `@dataclass LineMetrics` — throughput, avg_cycle_time, station_metrics (dict[str, StationMetrics]), bottleneck_station.
  - `compute_metrics(log: EventLog, config: LineConfig) -> LineMetrics` — filters warm-up, computes per-station and line-level KPIs.
  - `detect_bottleneck(station_metrics: dict[str, StationMetrics], station_order: list[str]) -> str` — highest utilization; ties broken by max queue; second tie broken by earliest station index in `station_order`.
  - `format_report(metrics: LineMetrics) -> str` — plain text table.
- `tests/unit/test_metrics.py`:
  - Hand-crafted event logs → expected KPI values.
  - Warm-up filtering works correctly.
  - Bottleneck detection with ties (utilization tie → max queue wins; double tie → earliest station wins).
- `tests/integration/test_sim_metrics.py`:
  - 5-station deterministic run (fixed cycle times): throughput within ±1% of analytical expectation.
  - All utilizations in [0.0, 1.0].

### Phase 4: CLI + Comparison
**Scope:** Entry point, multi-scenario comparison.
**Dependencies:** Phase 3 (metrics computation + formatting).
**Deliverables:**
- `src/simpy_cobot/cli.py`:
  - `run` subcommand: load config → run sim → compute metrics → print report.
  - `compare` subcommand: load N configs → run each → compute metrics → print side-by-side table.
  - `--seed` override flag.
  - `--output csv` flag to write metrics to CSV file.
- `src/simpy_cobot/__main__.py` — `from .cli import main; main()`.
- `tests/integration/test_cli.py`:
  - `run` exits 0, output contains all metric names.
  - `compare` output has columns for each scenario.
- `tests/acceptance/test_scenarios.py`:
  - Baseline 5-station run: throughput > 0, all utilizations in [0, 1], bottleneck identified.
  - Two configs differing only in cobot allocation: more cobots → ≥ throughput.
  - Single-station line: throughput ≈ 1/mean_cycle_time (±5%).
  - Reproducibility: same config + same seed = identical metrics.

## 4. QA Plan (V-Model)

### Unit Tests (`tests/unit/`)
| Test File | Verifies | Pass Criteria |
|-----------|----------|---------------|
| `test_models.py` | Config loading, validation, distribution sampling | Valid JSON → correct dataclass; invalid JSON → clear error; `sample()` within bounds; bidirectional cobot-station references validated; buffer_capacity ≥ 1 enforced |
| `test_sim.py` | Single-station process mechanics | Product enters/exits; fixed cycle time → deterministic timestamps; cobot acquired/released; seeded RNG → identical logs |
| `test_metrics.py` | KPI math from hand-crafted event logs | Throughput = completions / (duration - warm_up); utilization = busy / total; bottleneck = highest utilization (tiebreakers: max queue, then station index) |

### Integration Tests (`tests/integration/`)
| Test File | Verifies | Pass Criteria |
|-----------|----------|---------------|
| `test_sim_metrics.py` | Sim → metrics pipeline end-to-end | 5-station deterministic run: throughput ±1% of analytical; all utilizations in [0, 1] |
| `test_cli.py` | CLI wiring: config → sim → metrics → output | `run` exits 0 with all metric names; `compare` shows columns per scenario |

### Acceptance Tests (`tests/acceptance/`)
| Test File | Verifies | Pass Criteria |
|-----------|----------|---------------|
| `test_scenarios.py` | Full config-driven scenarios against requirements | R1: compare works; R2: all KPIs computed; R3: config-only changes produce different results; R4: reproducible |

### Traceability Matrix
| Requirement | Acceptance | Integration | Unit |
|-------------|-----------|-------------|------|
| R1. Compare layouts | `test_scenarios::test_compare_cobot_allocation` | `test_cli::test_compare` | `test_models::test_load_config` |
| R2. Measure KPIs | `test_scenarios::test_baseline_kpis` | `test_sim_metrics::test_deterministic_run` | `test_metrics::test_throughput`, `test_utilization`, `test_bottleneck` |
| R3. Iterate via config | `test_scenarios::test_single_station_analytical` | `test_cli::test_run` | `test_models::test_config_validation` |
| R4. Reproducibility | `test_scenarios::test_reproducibility` | `test_sim_metrics::test_deterministic_run` | `test_sim::test_seeded_rng` |
