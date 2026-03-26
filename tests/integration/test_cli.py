import subprocess
import sys

import pytest


def _run_cli(*args):
    result = subprocess.run(
        [sys.executable, "-m", "simpy_cobot", *args],
        capture_output=True,
        text=True,
    )
    return result


def test_run_command():
    r = _run_cli("run", "configs/two_shelves.json")
    assert r.returncode == 0
    output = r.stdout
    assert "Total Time" in output
    assert "Throughput" in output
    assert "Utilization" in output
    assert "Distance" in output
    assert "Trips" in output


def test_run_csv_output():
    r = _run_cli("run", "configs/two_shelves.json", "--output", "csv")
    assert r.returncode == 0
    assert "total_time" in r.stdout
    assert "throughput" in r.stdout


def test_compare_command():
    r = _run_cli("compare", "configs/two_shelves.json", "configs/two_shelves_closer.json")
    assert r.returncode == 0
    output = r.stdout
    assert "two_shelves_10apart" in output
    assert "two_shelves_5apart" in output
    assert "Throughput" in output


def test_run_with_seed_override():
    r = _run_cli("run", "configs/two_shelves.json", "--seed", "123")
    assert r.returncode == 0


def test_run_missing_config():
    r = _run_cli("run", "configs/nonexistent.json")
    assert r.returncode != 0
