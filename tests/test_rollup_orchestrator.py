"""Tests for summary-only daily roll-up orchestration."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "dashboard"))

from hermes_summarization_calendar.auxiliary_runner import AuxiliaryResult
from hermes_summarization_calendar.inventory import build_day_inventory, discover_all
from hermes_summarization_calendar.limits import MAX_MODEL_PROMPT_BYTES
from hermes_summarization_calendar.rollup_orchestrator import (
    _build_prompt,
    build_rollup_inputs,
    check_rollup_status,
    generate_rollup,
)
from hermes_summarization_calendar.session_storage import (
    load_rollup,
    save_session_summary,
)
from hermes_summarization_calendar.summary_jobs import _reset_for_tests

DATE = "2026-03-08"
_CEILING = MAX_MODEL_PROMPT_BYTES


@pytest.fixture(autouse=True)
def reset_jobs():
    _reset_for_tests()
    yield
    _reset_for_tests()


def _save_current_summary(
    root: Path,
    session,
    text: str = "Saved compact summary.",
):
    return save_session_summary(
        DATE,
        session.profile,
        session.session_id,
        session.title,
        {"summary": text, "key_points": []},
        session.source_fingerprint,
        ledger_root=root,
    )


def _aux_rollup(text: str = "A useful day with partial coverage.") -> AuxiliaryResult:
    """Return a mock roll-up result (what auxiliary_runner returns)."""
    raw = {"overall_recap": text}
    return AuxiliaryResult(overall_recap=text, raw_json=raw)


def test_rollup_prompt_uses_saved_summaries_not_raw_transcripts(
    test_hermes_home, tmp_path: Path
) -> None:
    home, _ = test_hermes_home
    profiles, cron_roots = discover_all(home)
    inventory = build_day_inventory(DATE, profiles, cron_roots)
    root = tmp_path / "ledger"
    session = inventory.sessions[0]
    _save_current_summary(root, session, "SAVED_SUMMARY_MARKER")
    source_db = next(p.db_path for p in profiles if p.label == session.profile)
    db_hash = hashlib.sha256(source_db.read_bytes()).hexdigest()
    prompts: list[str] = []

    def runner(*, prompt: str, **_kwargs) -> AuxiliaryResult:
        prompts.append(prompt)
        assert "SAVED_SUMMARY_MARKER" in prompt
        assert "check timezone handling" not in prompt
        assert "still debugging" not in prompt
        assert "tool call" not in prompt
        return _aux_rollup()

    status = generate_rollup(
        DATE,
        profiles=profiles,
        cron_roots=cron_roots,
        runner=runner,
        ledger_root=root,
    )
    assert status.status == "completed"
    assert len(prompts) == 1
    assert hashlib.sha256(source_db.read_bytes()).hexdigest() == db_hash

    raw, meta = load_rollup(DATE, root)
    assert raw is not None and meta is not None
    assert raw["coverage"]["included"] == 1
    assert raw["coverage"]["active"] == len(inventory.sessions)
    assert len(raw["missing_sessions"]) == len(inventory.sessions) - 1
    serialized = json.dumps(raw)
    assert "SAVED_SUMMARY_MARKER" not in serialized
    assert "check timezone handling" not in serialized


def test_rollup_with_zero_current_summaries_fails_without_calling_runner(
    test_hermes_home, tmp_path: Path
) -> None:
    home, _ = test_hermes_home
    profiles, cron_roots = discover_all(home)
    called = False

    def runner(**_kwargs) -> AuxiliaryResult:
        nonlocal called
        called = True
        return _aux_rollup()

    status = generate_rollup(
        DATE,
        profiles=profiles,
        cron_roots=cron_roots,
        runner=runner,
        ledger_root=tmp_path / "ledger",
    )
    assert status.status == "failed"
    assert "no current session summaries" in (status.error or "").lower()
    assert not called


def test_stale_session_summary_is_excluded_from_coverage(
    test_hermes_home, tmp_path: Path
) -> None:
    home, _ = test_hermes_home
    profiles, cron_roots = discover_all(home)
    inventory = build_day_inventory(DATE, profiles, cron_roots)
    session = inventory.sessions[0]
    root = tmp_path / "ledger"
    save_session_summary(
        DATE,
        session.profile,
        session.session_id,
        session.title,
        {"summary": "old", "key_points": []},
        "sha256:stale",
        ledger_root=root,
    )

    inputs = build_rollup_inputs(DATE, profiles, cron_roots, root)
    assert inputs.coverage_included == 0
    assert inputs.coverage_active == len(inventory.sessions)
    assert any(
        item["profile"] == session.profile and item["session_id"] == session.session_id
        for item in inputs.missing_sessions
    )


def test_input_fingerprint_changes_when_another_summary_becomes_available(
    test_hermes_home, tmp_path: Path
) -> None:
    home, _ = test_hermes_home
    profiles, cron_roots = discover_all(home)
    inventory = build_day_inventory(DATE, profiles, cron_roots)
    root = tmp_path / "ledger"
    _save_current_summary(root, inventory.sessions[0], "first")
    before = build_rollup_inputs(DATE, profiles, cron_roots, root)
    _save_current_summary(root, inventory.sessions[1], "second")
    after = build_rollup_inputs(DATE, profiles, cron_roots, root)
    assert before.source_fingerprint != after.source_fingerprint
    assert after.coverage_included == before.coverage_included + 1


def test_check_status_marks_rollup_stale_after_summary_version_changes(
    test_hermes_home, tmp_path: Path
) -> None:
    home, _ = test_hermes_home
    profiles, cron_roots = discover_all(home)
    inventory = build_day_inventory(DATE, profiles, cron_roots)
    root = tmp_path / "ledger"
    session = inventory.sessions[0]
    _save_current_summary(root, session, "first")
    generated = generate_rollup(
        DATE,
        profiles=profiles,
        cron_roots=cron_roots,
        runner=lambda prompt, **kw: _aux_rollup(),
        ledger_root=root,
    )
    assert generated.status == "completed"
    assert check_rollup_status(DATE, profiles, cron_roots, root)["stale"] is False

    _save_current_summary(root, session, "replacement")
    status = check_rollup_status(DATE, profiles, cron_roots, root)
    assert status["exists"] is True
    assert status["stale"] is True


def test_invalid_or_empty_rollup_is_not_published(
    test_hermes_home, tmp_path: Path
) -> None:
    home, _ = test_hermes_home
    profiles, cron_roots = discover_all(home)
    inventory = build_day_inventory(DATE, profiles, cron_roots)
    root = tmp_path / "ledger"
    _save_current_summary(root, inventory.sessions[0])

    status = generate_rollup(
        DATE,
        profiles=profiles,
        cron_roots=cron_roots,
        runner=lambda prompt, **kw: AuxiliaryResult(raw_json={"overall_recap": ""}),
        ledger_root=root,
    )
    assert status.status == "failed"
    assert load_rollup(DATE, root) == (None, None)


def test_rollup_input_contains_only_compact_cron_metadata(
    test_hermes_home, tmp_path: Path
) -> None:
    home, _ = test_hermes_home
    profiles, cron_roots = discover_all(home)
    inventory = build_day_inventory(DATE, profiles, cron_roots)
    root = tmp_path / "ledger"
    _save_current_summary(root, inventory.sessions[0])
    inputs = build_rollup_inputs(DATE, profiles, cron_roots, root)
    assert inputs.cron_runs
    for run in inputs.cron_runs:
        assert set(run) <= {
            "execution_id", "job_id", "job_name", "profile", "status",
            "started_at", "finished_at",
        }
        assert "error_summary" not in run


def _aux_recap(text: str) -> AuxiliaryResult:
    return AuxiliaryResult(overall_recap=text, raw_json={"overall_recap": text})


def test_small_day_uses_exactly_the_single_build_prompt(
    test_hermes_home, tmp_path: Path
) -> None:
    home, _ = test_hermes_home
    profiles, cron_roots = discover_all(home)
    inventory = build_day_inventory(DATE, profiles, cron_roots)
    root = tmp_path / "ledger"
    _save_current_summary(root, inventory.sessions[0], "SMALL DAY")
    inputs = build_rollup_inputs(DATE, profiles, cron_roots, root)
    prompts: list[str] = []

    def runner(*, prompt: str, **_kwargs) -> AuxiliaryResult:
        prompts.append(prompt)
        return _aux_recap("Recap")

    status = generate_rollup(
        DATE,
        profiles=profiles,
        cron_roots=cron_roots,
        runner=runner,
        ledger_root=root,
    )
    assert status.status == "completed"
    assert prompts == [_build_prompt(inputs)]


def test_large_day_reduces_hierarchically_within_ceiling(
    test_hermes_home, tmp_path: Path
) -> None:
    home, _ = test_hermes_home
    profiles, cron_roots = discover_all(home)
    inventory = build_day_inventory(DATE, profiles, cron_roots)
    root = tmp_path / "ledger"
    for session in (inventory.sessions[0], inventory.sessions[1]):
        _save_current_summary(root, session, "x" * 26000)

    prompts: list[str] = []

    def runner(*, prompt: str, **_kwargs) -> AuxiliaryResult:
        prompts.append(prompt)
        if '"rollup_stage": "partial"' in prompt:
            return _aux_recap(f"Partial recap {len(prompts)}")
        return _aux_recap("FINAL RECAP")

    status = generate_rollup(
        DATE,
        profiles=profiles,
        cron_roots=cron_roots,
        runner=runner,
        ledger_root=root,
    )
    assert status.status == "completed"
    assert len(prompts) >= 2
    for prompt in prompts:
        assert len(prompt.encode("utf-8")) <= _CEILING
    # Only the final prompt carries cron status counts / total coverage.
    assert "cron_status_counts" in prompts[-1]
    assert '"rollup_stage": "partial"' not in prompts[-1]
    for prompt in prompts[:-1]:
        assert "cron_status_counts" not in prompt
        assert "compact_cron_runs" not in prompt
        assert '"rollup_stage": "partial"' in prompt

    raw, meta = load_rollup(DATE, root)
    assert raw is not None and meta is not None
    assert raw["overall_recap"] == "FINAL RECAP"
    assert raw["coverage"]["included"] == 2
    assert raw["cron_status_counts"] == {"completed": 1, "failed": 1}
    assert raw["cron_run_count"] == 2


def test_partial_group_failure_publishes_nothing(
    test_hermes_home, tmp_path: Path
) -> None:
    home, _ = test_hermes_home
    profiles, cron_roots = discover_all(home)
    inventory = build_day_inventory(DATE, profiles, cron_roots)
    root = tmp_path / "ledger"
    for session in (inventory.sessions[0], inventory.sessions[1]):
        _save_current_summary(root, session, "x" * 26000)

    def runner(*, prompt: str, **_kwargs) -> AuxiliaryResult:
        if '"rollup_stage": "partial"' in prompt:
            return AuxiliaryResult(raw_json={"overall_recap": ""})
        return _aux_recap("FINAL RECAP")

    status = generate_rollup(
        DATE,
        profiles=profiles,
        cron_roots=cron_roots,
        runner=runner,
        ledger_root=root,
    )
    assert status.status == "failed"
    assert load_rollup(DATE, root) == (None, None)


def test_runner_error_midway_fails_and_saves_nothing(
    test_hermes_home, tmp_path: Path
) -> None:
    home, _ = test_hermes_home
    profiles, cron_roots = discover_all(home)
    inventory = build_day_inventory(DATE, profiles, cron_roots)
    root = tmp_path / "ledger"
    for session in (inventory.sessions[0], inventory.sessions[1]):
        _save_current_summary(root, session, "x" * 26000)

    calls = {"n": 0}

    def runner(*, prompt: str, **_kwargs) -> AuxiliaryResult:
        if '"rollup_stage": "partial"' in prompt:
            calls["n"] += 1
            if calls["n"] >= 2:
                return AuxiliaryResult(error="provider timeout")
            return _aux_recap("Partial")
        return _aux_recap("FINAL RECAP")

    status = generate_rollup(
        DATE,
        profiles=profiles,
        cron_roots=cron_roots,
        runner=runner,
        ledger_root=root,
    )
    assert status.status == "failed"
    assert "Compression failure: provider timeout" in (status.error or "")
    assert load_rollup(DATE, root) == (None, None)


def test_level_zero_grouping_does_not_false_positive_no_shrink(
    test_hermes_home, tmp_path: Path
) -> None:
    home, _ = test_hermes_home
    profiles, cron_roots = discover_all(home)
    inventory = build_day_inventory(DATE, profiles, cron_roots)
    root = tmp_path / "ledger"
    for session in (
        inventory.sessions[0],
        inventory.sessions[1],
        inventory.sessions[2],
    ):
        _save_current_summary(root, session, "x" * 30000)

    prompts: list[str] = []

    def runner(*, prompt: str, **_kwargs) -> AuxiliaryResult:
        prompts.append(prompt)
        return _aux_recap("R")

    status = generate_rollup(
        DATE,
        profiles=profiles,
        cron_roots=cron_roots,
        runner=runner,
        ledger_root=root,
    )
    assert status.status == "completed"
    assert len(prompts) >= 3
    assert "too large to reduce" not in (status.error or "")


def test_reduction_level_that_does_not_shrink_fails_stably(
    test_hermes_home, tmp_path: Path
) -> None:
    home, _ = test_hermes_home
    profiles, cron_roots = discover_all(home)
    inventory = build_day_inventory(DATE, profiles, cron_roots)
    root = tmp_path / "ledger"
    for session in (
        inventory.sessions[0],
        inventory.sessions[1],
        inventory.sessions[2],
    ):
        _save_current_summary(root, session, "x" * 30000)

    prompts: list[str] = []

    def runner(*, prompt: str, **_kwargs) -> AuxiliaryResult:
        prompts.append(prompt)
        return _aux_recap("a" * 25600)

    status = generate_rollup(
        DATE,
        profiles=profiles,
        cron_roots=cron_roots,
        runner=runner,
        ledger_root=root,
    )
    assert status.status == "failed"
    assert "Roll-up summaries are too large to reduce" in (status.error or "")
    assert load_rollup(DATE, root) == (None, None)


def test_call_budget_exceeded_fails_stably(tmp_path: Path, monkeypatch) -> None:
    # Only four active sessions exist in the fixture, so a real day cannot
    # exceed the 64-call budget. Stub build_rollup_inputs to expose 65 large
    # summaries, forcing level 0 to request more calls than the cap allows.
    from hermes_summarization_calendar import rollup_orchestrator

    summaries = [
        {
            "profile": "default",
            "session_id": f"s{index}",
            "title": f"S{index}",
            "summary": "x" * 30000,
            "version_id": str(index),
            "source_fingerprint": f"sha256:{index}",
        }
        for index in range(65)
    ]
    synthetic = rollup_orchestrator.RollupInputs(
        date=DATE,
        source_fingerprint="sha256:stable",
        active_identities=[
            {"profile": s["profile"], "session_id": s["session_id"],
             "title": s["title"], "source_fingerprint": s["source_fingerprint"]}
            for s in summaries
        ],
        included_summaries=summaries,
        missing_sessions=[],
        cron_runs=[],
        coverage_included=65,
        coverage_active=65,
    )
    monkeypatch.setattr(
        rollup_orchestrator, "build_rollup_inputs", lambda *a, **k: synthetic
    )

    prompts: list[str] = []

    def runner(*, prompt: str, **_kwargs) -> AuxiliaryResult:
        prompts.append(prompt)
        return _aux_recap("R")

    status = generate_rollup(
        DATE,
        profiles=[],
        cron_roots=[],
        runner=runner,
        ledger_root=tmp_path / "ledger",
    )
    assert status.status == "failed"
    assert "maximum number of provider calls" in (status.error or "")
    assert len(prompts) == 64
    assert load_rollup(DATE, tmp_path / "ledger") == (None, None)


def test_single_oversize_summary_fails_closed_without_call(
    test_hermes_home, tmp_path: Path
) -> None:
    home, _ = test_hermes_home
    profiles, cron_roots = discover_all(home)
    inventory = build_day_inventory(DATE, profiles, cron_roots)
    root = tmp_path / "ledger"
    _save_current_summary(root, inventory.sessions[0], "x" * 60000)

    prompts: list[str] = []

    def runner(*, prompt: str, **_kwargs) -> AuxiliaryResult:
        prompts.append(prompt)
        return _aux_recap("R")

    status = generate_rollup(
        DATE,
        profiles=profiles,
        cron_roots=cron_roots,
        runner=runner,
        ledger_root=root,
    )
    assert status.status == "failed"
    assert prompts == []
    assert load_rollup(DATE, root) == (None, None)


def test_retry_once_publishes_second_attempt_output(
    test_hermes_home, tmp_path: Path
) -> None:
    home, _ = test_hermes_home
    profiles, cron_roots = discover_all(home)
    inventory = build_day_inventory(DATE, profiles, cron_roots)
    root = tmp_path / "ledger"
    _save_current_summary(root, inventory.sessions[0], "first")

    calls = {"n": 0}
    prompts: list[str] = []

    def runner(*, prompt: str, **_kwargs) -> AuxiliaryResult:
        prompts.append(prompt)
        calls["n"] += 1
        if calls["n"] == 1:
            _save_current_summary(root, inventory.sessions[1], "second")
            return _aux_recap("ATTEMPT-1")
        return _aux_recap("ATTEMPT-2")

    status = generate_rollup(
        DATE,
        profiles=profiles,
        cron_roots=cron_roots,
        runner=runner,
        ledger_root=root,
    )
    assert status.status == "completed"
    assert len(prompts) == 2
    raw, _meta = load_rollup(DATE, root)
    assert raw is not None
    assert raw["overall_recap"] == "ATTEMPT-2"
    assert raw["coverage"]["included"] == 2


def test_retry_fails_with_original_message_when_inputs_change_twice(
    test_hermes_home, tmp_path: Path
) -> None:
    home, _ = test_hermes_home
    profiles, cron_roots = discover_all(home)
    inventory = build_day_inventory(DATE, profiles, cron_roots)
    root = tmp_path / "ledger"
    _save_current_summary(root, inventory.sessions[0], "first")

    calls = {"n": 0}

    def runner(*, prompt: str, **_kwargs) -> AuxiliaryResult:
        calls["n"] += 1
        _save_current_summary(root, inventory.sessions[calls["n"]], f"s{calls['n']}")
        return _aux_recap("R")

    status = generate_rollup(
        DATE,
        profiles=profiles,
        cron_roots=cron_roots,
        runner=runner,
        ledger_root=root,
    )
    assert status.status == "failed"
    assert status.error == (
        "Roll-up inputs changed during generation; output was not published"
    )
    assert load_rollup(DATE, root) == (None, None)
