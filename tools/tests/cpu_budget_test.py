"""Tests for the shared CPU budget that keeps tooling off the whole machine.

A full suite run fans out over every validator and each keeps its own worker
pool, so concurrency has to come out of one ceiling rather than each caller
sizing itself against the raw core count.
"""

import pytest
import shared_utils as U


def _cores(monkeypatch, count):
    monkeypatch.setattr(U.os, "process_cpu_count", lambda: count)
    monkeypatch.delenv("MD_MAX_WORKERS", raising=False)
    monkeypatch.delenv("CI", raising=False)


# case: (available CPUs, CI, MD_MAX_WORKERS, expected workers)
_BUDGETS = {
    "large desktop": (24, False, "", 4),
    "eight cores": (8, False, "", 4),
    "four cores": (4, False, "", 4),
    "limited affinity": (2, False, "", 2),
    "one core": (1, False, "", 1),
    "unknown": (None, False, "", 1),
    "whole runner": (12, True, "", 12),
    "raise local limit": (24, False, " 8 ", 8),
    "lower local limit": (24, False, "2", 2),
    "limit runner": (24, True, "2", 2),
    "blank": (24, False, "  ", 4),
    "zero": (24, False, "0", 4),
    "above the default integer digit limit": (24, False, "0" * 5000, 4),
    "negative": (24, False, "-4", 4),
    "invalid": (24, False, "half", 4),
    "not decimal digits": (24, False, "1_0", 4),
    "invalid on runner": (8, True, "half", 8),
}


@pytest.mark.parametrize(
    ("cores", "ci", "override", "expected"), _BUDGETS.values(), ids=_BUDGETS
)
def test_worker_defaults(monkeypatch, cores, ci, override, expected):
    _cores(monkeypatch, cores)
    if ci:
        monkeypatch.setenv("CI", "true")
    monkeypatch.setenv("MD_MAX_WORKERS", override)

    assert U.cpu_budget() == expected
    assert U.create_linting_parser("lint").parse_args([]).workers == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [("1", True), ("true", True), (" TRUE ", True), ("", False), ("false", False)],
)
def test_running_in_ci_reads_both_ci_spellings(monkeypatch, value, expected):
    monkeypatch.setenv("CI", value)
    assert U.running_in_ci() is expected


def test_xdist_auto_uses_the_shared_budget(monkeypatch, pytestconfig):
    _cores(monkeypatch, 12)
    auto = pytestconfig.hook.pytest_xdist_auto_num_workers
    assert auto(config=pytestconfig) == 4
    monkeypatch.setenv("CI", "true")
    assert auto(config=pytestconfig) == 12
    monkeypatch.setenv("MD_MAX_WORKERS", "6")
    assert auto(config=pytestconfig) == 6


def test_split_keeps_concurrency_times_workers_inside_the_budget(monkeypatch):
    _cores(monkeypatch, 24)
    for tasks in (1, 2, 3, 4, 5, 18, 35, 200):
        parallel, workers = U.split_cpu_budget(tasks)
        assert parallel >= 1 and workers >= 1
        assert parallel <= tasks
        assert parallel * workers <= U.cpu_budget()


@pytest.mark.parametrize(
    ("tasks", "expected"), [(0, (1, 4)), (1, (1, 4)), (2, (2, 2)), (6, (4, 1))]
)
def test_split_shares_the_budget_between_tasks(monkeypatch, tasks, expected):
    _cores(monkeypatch, 24)
    assert U.split_cpu_budget(tasks) == expected


def test_split_uses_the_overridden_budget(monkeypatch):
    monkeypatch.setenv("MD_MAX_WORKERS", "18")
    assert U.split_cpu_budget(3) == (3, 6)


def test_split_survives_a_one_core_budget(monkeypatch):
    _cores(monkeypatch, 1)
    assert U.split_cpu_budget(35) == (1, 1)
