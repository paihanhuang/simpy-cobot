from __future__ import annotations

import argparse
import csv
import sys

from .metrics import compute_metrics, format_comparison, format_report
from .models import load_config
from .sim import run_simulation


def _run(args: argparse.Namespace) -> None:
    config = load_config(args.config)
    if args.seed is not None:
        config.seed = args.seed

    log = run_simulation(config)
    metrics = compute_metrics(log, config)

    if args.output == "csv":
        writer = csv.writer(sys.stdout)
        writer.writerow(["metric", "value"])
        writer.writerow(["total_time", f"{metrics.total_time:.4f}"])
        writer.writerow(["throughput", f"{metrics.throughput:.6f}"])
        writer.writerow(["components_moved", metrics.components_moved])
        for name, rm in metrics.robot_metrics.items():
            writer.writerow([f"{name}_utilization", f"{rm.utilization:.4f}"])
            writer.writerow([f"{name}_travel_time", f"{rm.total_travel_time:.4f}"])
            writer.writerow([f"{name}_distance", f"{rm.distance_traveled:.4f}"])
            writer.writerow([f"{name}_trips", rm.trip_count])
    else:
        print(format_report(metrics))


def _compare(args: argparse.Namespace) -> None:
    results = []
    for path in args.configs:
        config = load_config(path)
        if args.seed is not None:
            config.seed = args.seed
        log = run_simulation(config)
        metrics = compute_metrics(log, config)
        results.append((config.name, metrics))

    print(format_comparison(results))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="simpy-cobot", description="Cobot floor plan simulation")
    sub = parser.add_subparsers(dest="command", required=True)

    run_parser = sub.add_parser("run", help="Run a scenario")
    run_parser.add_argument("config", help="Path to scenario JSON config")
    run_parser.add_argument("--seed", type=int, default=None, help="Override random seed")
    run_parser.add_argument("--output", choices=["text", "csv"], default="text", help="Output format")

    cmp_parser = sub.add_parser("compare", help="Compare multiple scenarios")
    cmp_parser.add_argument("configs", nargs="+", help="Paths to scenario JSON configs")
    cmp_parser.add_argument("--seed", type=int, default=None, help="Override random seed")

    args = parser.parse_args(argv)

    if args.command == "run":
        _run(args)
    elif args.command == "compare":
        _compare(args)
