"""CLI tests for the monthly economy trend report."""

import json
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "analysis" / "economy_trend.py"


def record(year, month, tag, fields):
    """Use the producer's game-log prefix and benchmark field names."""
    stamp = f"[12:00:00][{year}.{month:02d}.01.01]"
    prefix = f"{stamp}: {stamp}:  1:00, 1 Month, {year}: {tag}"
    return f"{prefix}: Monthly Benchmark: {fields}\n"


def run_report(tmp_path, *records, extra=()):
    """Run the public CLI against a synthetic game log."""
    path = tmp_path / "game.log"
    path.write_text("".join(records), encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(SCRIPT), str(path), *extra],
        capture_output=True,
        text=True,
        check=False,
    )
    assert not result.stderr
    return result.returncode, json.loads(result.stdout)


def test_annual_metrics_quartiles_and_sustained_inflation(tmp_path):
    """Cover 12 contiguous over-threshold samples and exact annual math."""
    samples = [record(2000, 12, "AAA", "GDP: 100")]
    samples.extend(
        record(2001, month, "AAA", "GDP: 125 Inflation: 0.11") for month in range(1, 12)
    )
    samples.append(
        record(
            2001,
            12,
            "AAA",
            "GDP: 125 Inflation: 0.11 Debt: 25 Treasury: 12 "
            "Civilian: 4 Civilian Buildings: 7 Military: 5",
        )
    )
    samples.append(record(2001, 12, "BBB", "GDP: 75 Inflation: 0.1 Debt: 15"))
    code, report = run_report(tmp_path, *samples)
    assert code == 1
    assert report["condition"]["flagged_tags"] == ["AAA"]
    country = report["countries"]["AAA"]
    assert country["sustained_inflation"] == [
        {"start": "2001-01", "end": "2001-12", "months": 12},
    ]
    assert country["years"]["2001"]["months_observed"] == 12
    assert country["years"]["2001"]["metrics"] == {
        "gdp": 125,
        "gdp_yoy_pct": 25,
        "inflation_pct": 11,
        "debt_gdp_pct": 20,
        "treasury": 12,
        "military_factories": 5,
        "civilian_factories": 7,
    }
    assert report["world_country_quartiles"]["2001"]["gdp"] == {
        "n": 2,
        "q1": 87.5,
        "median": 100,
        "q3": 112.5,
    }


def test_gap_missing_value_and_duplicate_month_do_not_form_streak(tmp_path):
    """Missing April inflation and absent February break the streak."""
    code, report = run_report(
        tmp_path,
        record(2001, 1, "AAA", "Inflation: 0.11"),
        record(2001, 3, "AAA", "Inflation: 0.11"),
        record(2001, 4, "AAA", "GDP: 0 Debt: 1"),
        record(2001, 5, "AAA", "Inflation: 0.2"),
        record(2001, 5, "AAA", "Inflation: 0.21 GDP: 0 Debt: 1"),
        extra=("--months", "2"),
    )
    assert code == 2
    assert report["status"] == "insufficient_data"
    country = report["countries"]["AAA"]
    assert country["years"]["2001"]["months_observed"] == 4
    assert country["years"]["2001"]["metrics"]["debt_gdp_pct"] is None
    assert country["years"]["2001"]["metrics"]["gdp_yoy_pct"] is None
    assert country["sustained_inflation"] == []


def test_observed_threshold_equality_passes(tmp_path):
    """Exactly 10 percent does not meet the greater-than condition."""
    code, report = run_report(
        tmp_path,
        record(2001, 1, "AAA", "Inflation: 0.11"),
        record(2001, 2, "AAA", "Inflation: 0.10"),
        extra=("--months", "2"),
    )
    assert code == 0
    assert report["condition"]["assessed_tags"] == ["AAA"]
    assert report["condition"]["flagged_tags"] == []


def test_empty_input_is_not_a_pass(tmp_path):
    """Without benchmark samples the condition cannot be evaluated."""
    code, report = run_report(tmp_path)
    assert code == 2
    assert report["countries"] == {}



def test_unassessed_tags_prevent_a_clean_pass(tmp_path):
    """An assessable tag does not mask insufficient evidence for another tag."""
    code, report = run_report(
        tmp_path,
        record(2001, 1, "AAA", "Inflation: 0.05"),
        record(2001, 2, "AAA", "Inflation: 0.06"),
        record(2001, 1, "BBB", "Inflation: 0.11"),
        extra=("--months", "2"),
    )
    assert code == 2
    assert report["condition"]["assessed_tags"] == ["AAA"]
    assert report["condition"]["unassessed_tags"] == ["BBB"]
