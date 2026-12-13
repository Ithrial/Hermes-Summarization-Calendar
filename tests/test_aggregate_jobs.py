"""Tests for aggregate_jobs: single-flight, durable state, stale recovery."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "dashboard"))

import hermes_summarization_calendar.aggregate_jobs as jobs

AGG_ID = "a" * 32


@pytest.fixture(autouse=True)
def reset_registry() -> None:
    jobs._reset_for_tests()
    yield
    jobs._reset_for_tests()


def test_acquire_and_complete(tmp_path: Path) -> None:
    root = tmp_path / "ledger"
    status = jobs.acquire_aggregate_job(AGG_ID, root)
    assert status is not None
    assert status.status == "running"
    assert status.aggregate_id == AGG_ID

    completed = jobs.complete_aggregate_job(AGG_ID, "version-1", root)
    assert completed.status == "completed"
    assert completed.version_id == "version-1"


def test_single_flight_conflict(tmp_path: Path) -> None:
    root = tmp_path / "ledger"
    first = jobs.acquire_aggregate_job(AGG_ID, root)
    assert first is not None

    second = jobs.acquire_aggregate_job(AGG_ID, root)
    assert second is None, "Second acquire must conflict while running"

    jobs.complete_aggregate_job(AGG_ID, "v1", root)

    third = jobs.acquire_aggregate_job(AGG_ID, root)
    assert third is not None


def test_failure_is_durable(tmp_path: Path) -> None:
    root = tmp_path / "ledger"
    jobs.acquire_aggregate_job(AGG_ID, root)
    failed = jobs.fail_aggregate_job(AGG_ID, "Something went wrong", root)
    assert failed.status == "failed"
    assert "Something went wrong" in (failed.error or "")

    loaded = jobs.load_aggregate_job(AGG_ID, root)
    assert loaded is not None
    assert loaded.status == "failed"


def test_error_sanitized(tmp_path: Path) -> None:
    root = tmp_path / "ledger"
    jobs.acquire_aggregate_job(AGG_ID, root)
    failed = jobs.fail_aggregate_job(
        AGG_ID,
        "bad /home/alice/private token abcdef0123456789abcdef0123456789",
        root,
    )
    assert "/home/alice" not in (failed.error or "")
    assert "abcdef0123456789abcdef0123456789" not in (failed.error or "")


def test_status_path_uses_aggregate_id(tmp_path: Path) -> None:
    root = tmp_path / "ledger"
    jobs.acquire_aggregate_job(AGG_ID, root)
    files = list((root / "running" / "aggregates").glob("*.json"))
    assert len(files) == 1
    assert files[0].stem == AGG_ID


def test_recover_stale_running(tmp_path: Path) -> None:
    root = tmp_path / "ledger"
    jobs.acquire_aggregate_job(AGG_ID, root)
    jobs._reset_for_tests()

    recovered = jobs.recover_stale_aggregate_jobs(root)
    assert AGG_ID in recovered

    loaded = jobs.load_aggregate_job(AGG_ID, root)
    assert loaded is not None
    assert loaded.status == "failed"
    assert "stale" in (loaded.error or "").lower()


def test_corrupt_status_fails_closed(tmp_path: Path) -> None:
    root = tmp_path / "ledger"
    jobs.acquire_aggregate_job(AGG_ID, root)
    path = root / "running" / "aggregates" / f"{AGG_ID}.json"
    path.write_text("not json")
    assert jobs.load_aggregate_job(AGG_ID, root) is None


def test_bounded_capacity(tmp_path: Path) -> None:
    root = tmp_path / "ledger"
    ids = [f"{i:032x}" for i in range(5)]
    for agg_id in ids[:4]:
        assert jobs.acquire_aggregate_job(agg_id, root) is not None
    assert jobs.acquire_aggregate_job(ids[4], root) is None
