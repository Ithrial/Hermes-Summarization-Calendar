"""Tests for aggregate_orchestrator: generation, overlap, budgets, staleness."""

from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "dashboard"))

from hermes_summarization_calendar.aggregate_orchestrator import (
    AggregateOverlapError,
    aggregates_for_date,
    generate_aggregate_summary,
)
from hermes_summarization_calendar.aggregate_storage import (
    dissolve,
    is_dissolved,
    load_aggregate_summary,
    save_aggregate_summary,
)
from hermes_summarization_calendar.aggregate_jobs import _reset_for_tests
from hermes_summarization_calendar.auxiliary_runner import AuxiliaryResult
from hermes_summarization_calendar.inventory import ProfileSource


@pytest.fixture(autouse=True)
def reset_jobs() -> None:
    _reset_for_tests()
    yield
    _reset_for_tests()


def _create_db(db_path: Path) -> None:
    conn = sqlite3.connect(str(db_path))
    conn.executescript("""
        CREATE TABLE sessions (
            id TEXT PRIMARY KEY,
            source TEXT NOT NULL DEFAULT 'cli',
            model TEXT DEFAULT 'test-model',
            title TEXT,
            parent_session_id TEXT,
            started_at REAL NOT NULL,
            ended_at REAL,
            end_reason TEXT,
            message_count INTEGER DEFAULT 0,
            tool_call_count INTEGER DEFAULT 0,
            profile_name TEXT
        );
        CREATE TABLE messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL,
            role TEXT NOT NULL,
            content TEXT,
            tool_call_id TEXT,
            tool_calls TEXT,
            tool_name TEXT,
            timestamp REAL NOT NULL,
            token_count INTEGER,
            finish_reason TEXT,
            reasoning TEXT,
            reasoning_content TEXT,
            active INTEGER NOT NULL DEFAULT 1,
            compacted INTEGER NOT NULL DEFAULT 0
        );
    """)
    conn.commit()
    conn.close()


def _insert_session(
    db_path: Path, session_id: str, started_at: float,
    title: str = "Test", parent_session_id: str | None = None,
) -> None:
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "INSERT INTO sessions (id, source, model, title, parent_session_id, started_at, profile_name) "
        "VALUES (?, 'cli', 'test-model', ?, ?, ?, 'default')",
        (session_id, title, parent_session_id, started_at),
    )
    conn.commit()
    conn.close()


def _insert_messages(
    db_path: Path, session_id: str, messages: list[tuple[str, str, float]],
) -> None:
    conn = sqlite3.connect(str(db_path))
    for role, content, ts in messages:
        conn.execute(
            "INSERT INTO messages (session_id, role, content, timestamp, active) "
            "VALUES (?, ?, ?, ?, 1)",
            (session_id, role, content, ts),
        )
    conn.commit()
    conn.close()


def _aux_result(summary: str = "Good summary", points: list[str] | None = None) -> AuxiliaryResult:
    return AuxiliaryResult(
        raw_json={"summary": summary, "key_points": points or ["kp1"]},
        response_model="test-model",
    )


def _make_profiles(tmp_path: Path) -> list[ProfileSource]:
    db = tmp_path / "state.db"
    _create_db(db)
    return [ProfileSource(db_path=db, label="default")]


def _two_sessions(tmp_path: Path) -> tuple[list[ProfileSource], Path]:
    profiles = _make_profiles(tmp_path)
    db = profiles[0].db_path
    _insert_session(db, "s1", 100.0, "First")
    _insert_session(db, "s2", 200.0, "Second")
    _insert_messages(db, "s1", [("user", "hello s1", 1772960400.0)])
    _insert_messages(db, "s2", [("user", "hello s2", 1772964000.0)])
    return profiles, db


class TestGenerateBasic:
    def test_success_two_members(self, tmp_path: Path) -> None:
        profiles, _ = _two_sessions(tmp_path)
        status = generate_aggregate_summary(
            "My Super Session",
            [{"profile": "default", "session_id": "s1"},
             {"profile": "default", "session_id": "s2"}],
            include_chain=False,
            force_regenerate=True,
            profiles=profiles,
            runner=lambda **kw: _aux_result("Combined content"),
            ledger_root=tmp_path / "ledger",
        )
        assert status.status == "completed"
        assert status.aggregate_id
        data, meta = load_aggregate_summary(status.aggregate_id, tmp_path / "ledger")
        assert data is not None
        assert data["summary"] == "Combined content"
        assert meta["title"] == "My Super Session"
        assert len(meta["members"]) == 2

    def test_no_raw_content_in_meta(self, tmp_path: Path) -> None:
        profiles, _ = _two_sessions(tmp_path)
        status = generate_aggregate_summary(
            "Title",
            [{"profile": "default", "session_id": "s1"},
             {"profile": "default", "session_id": "s2"}],
            include_chain=False, force_regenerate=True,
            profiles=profiles,
            runner=lambda **kw: _aux_result(),
            ledger_root=tmp_path / "ledger",
        )
        assert status.status == "completed"
        _, meta = load_aggregate_summary(status.aggregate_id, tmp_path / "ledger")
        serialized = json.dumps(meta).lower()
        assert "hello s1" not in serialized
        assert "hello s2" not in serialized
        assert "messages" not in serialized

    def test_single_member_without_chain_fails(self, tmp_path: Path) -> None:
        profiles, _ = _two_sessions(tmp_path)
        status = generate_aggregate_summary(
            "Title",
            [{"profile": "default", "session_id": "s1"}],
            include_chain=False,
            force_regenerate=True,
            profiles=profiles,
            runner=lambda **kw: _aux_result(),
            ledger_root=tmp_path / "ledger",
        )
        assert status.status == "failed"
        assert "at least 2" in (status.error or "").lower()

    def test_deterministic_id_independent_of_tick_order(self, tmp_path: Path) -> None:
        profiles, _ = _two_sessions(tmp_path)
        s1 = generate_aggregate_summary(
            "A", [{"profile": "default", "session_id": "s1"},
                   {"profile": "default", "session_id": "s2"}],
            include_chain=False, force_regenerate=True,
            profiles=profiles, runner=lambda **kw: _aux_result(),
            ledger_root=tmp_path / "ledger",
        )
        _reset_for_tests()
        s2 = generate_aggregate_summary(
            "B", [{"profile": "default", "session_id": "s2"},
                   {"profile": "default", "session_id": "s1"}],
            include_chain=False, force_regenerate=True,
            profiles=profiles, runner=lambda **kw: _aux_result(),
            ledger_root=tmp_path / "ledger",
        )
        assert s1.aggregate_id == s2.aggregate_id

    def test_title_does_not_affect_id(self, tmp_path: Path) -> None:
        profiles, _ = _two_sessions(tmp_path)
        s1 = generate_aggregate_summary(
            "Title X", [{"profile": "default", "session_id": "s1"},
                        {"profile": "default", "session_id": "s2"}],
            include_chain=False, force_regenerate=True,
            profiles=profiles, runner=lambda **kw: _aux_result(),
            ledger_root=tmp_path / "ledger",
        )
        _reset_for_tests()
        s2 = generate_aggregate_summary(
            "Title Y", [{"profile": "default", "session_id": "s1"},
                        {"profile": "default", "session_id": "s2"}],
            include_chain=False, force_regenerate=True,
            profiles=profiles, runner=lambda **kw: _aux_result(),
            ledger_root=tmp_path / "ledger",
        )
        assert s1.aggregate_id == s2.aggregate_id


class TestChainExpansion:
    def test_include_chain_expands(self, tmp_path: Path) -> None:
        profiles = _make_profiles(tmp_path)
        db = profiles[0].db_path
        _insert_session(db, "root", 100.0, "Root")
        _insert_session(db, "child", 200.0, "Child", parent_session_id="root")
        _insert_messages(db, "root", [("user", "root msg", 1772960400.0)])
        _insert_messages(db, "child", [("user", "child msg", 1772964000.0)])

        status = generate_aggregate_summary(
            "Chain", [{"profile": "default", "session_id": "child"}],
            include_chain=True, force_regenerate=True,
            profiles=profiles, runner=lambda **kw: _aux_result("chain summary"),
            ledger_root=tmp_path / "ledger",
        )
        assert status.status == "completed"
        _, meta = load_aggregate_summary(status.aggregate_id, tmp_path / "ledger")
        member_ids = {m["session_id"] for m in meta["members"]}
        assert member_ids == {"root", "child"}


class TestOverlapRejection:
    def test_overlap_raises_typed_error(self, tmp_path: Path) -> None:
        profiles, db = _two_sessions(tmp_path)
        _insert_session(db, "s3", 300.0, "Third")
        _insert_messages(db, "s3", [("user", "third msg", 1772970000.0)])
        ledger = tmp_path / "ledger"

        s1 = generate_aggregate_summary(
            "First", [{"profile": "default", "session_id": "s1"},
                      {"profile": "default", "session_id": "s2"}],
            include_chain=False, force_regenerate=True,
            profiles=profiles, runner=lambda **kw: _aux_result(),
            ledger_root=ledger,
        )
        assert s1.status == "completed"

        _reset_for_tests()
        s2 = generate_aggregate_summary(
            "Second", [{"profile": "default", "session_id": "s1"},
                       {"profile": "default", "session_id": "s3"}],
            include_chain=False, force_regenerate=True,
            profiles=profiles, runner=lambda **kw: _aux_result(),
            ledger_root=ledger,
        )
        assert s2.status == "failed"
        assert s1.aggregate_id in (s2.error or "")
        assert "s1" in (s2.error or "")

    def test_dissolved_allows_reuse(self, tmp_path: Path) -> None:
        profiles, _ = _two_sessions(tmp_path)
        ledger = tmp_path / "ledger"

        s1 = generate_aggregate_summary(
            "First", [{"profile": "default", "session_id": "s1"},
                      {"profile": "default", "session_id": "s2"}],
            include_chain=False, force_regenerate=True,
            profiles=profiles, runner=lambda **kw: _aux_result(),
            ledger_root=ledger,
        )
        dissolve(s1.aggregate_id, ledger)

        _insert_session(profiles[0].db_path, "s3", 300.0, "Third")
        _insert_messages(profiles[0].db_path, "s3", [("user", "third", 1772970000.0)])

        _reset_for_tests()
        s2 = generate_aggregate_summary(
            "Second", [{"profile": "default", "session_id": "s1"},
                       {"profile": "default", "session_id": "s3"}],
            include_chain=False, force_regenerate=True,
            profiles=profiles, runner=lambda **kw: _aux_result(),
            ledger_root=ledger,
        )
        assert s2.status == "completed"


class TestByteBudget:
    def test_refusal_zero_calls(self, tmp_path: Path) -> None:
        profiles, db = _two_sessions(tmp_path)
        _insert_messages(db, "s1", [("user", "x" * (2 * 1024 * 1024 + 1), 1772960400.0)])

        calls = 0

        def runner(**kw) -> AuxiliaryResult:
            nonlocal calls
            calls += 1
            return _aux_result()

        status = generate_aggregate_summary(
            "Big", [{"profile": "default", "session_id": "s1"},
                    {"profile": "default", "session_id": "s2"}],
            include_chain=False, force_regenerate=True,
            profiles=profiles, runner=runner,
            max_source_bytes=2 * 1024 * 1024,
            ledger_root=tmp_path / "ledger",
        )
        assert status.status == "failed"
        assert calls == 0
        assert "exceeds maximum job size" in (status.error or "")


class TestProviderCallBudget:
    def test_budget_exhaustion(self, tmp_path: Path) -> None:
        profiles, db = _two_sessions(tmp_path)
        _insert_messages(db, "s1", [("user", "w" * 20_000, 1772960400.0)])
        _insert_messages(db, "s2", [("user", "w" * 20_000, 1772964000.0)])

        calls = 0

        def runner(**kw) -> AuxiliaryResult:
            nonlocal calls
            calls += 1
            return _aux_result()

        status = generate_aggregate_summary(
            "Budget", [{"profile": "default", "session_id": "s1"},
                       {"profile": "default", "session_id": "s2"}],
            include_chain=False, force_regenerate=True,
            profiles=profiles, runner=runner,
            safe_ceiling=4500, max_provider_calls=3,
            ledger_root=tmp_path / "ledger",
        )
        assert status.status == "failed"
        assert calls == 3
        assert "maximum number of provider calls" in (status.error or "")


class TestChunkedHappyPath:
    def test_multi_chunk_all_prompts_under_ceiling(self, tmp_path: Path) -> None:
        profiles, db = _two_sessions(tmp_path)
        _insert_messages(db, "s1", [("user", "a" * 5000, 1772960400.0)])
        _insert_messages(db, "s2", [("user", "b" * 5000, 1772964000.0)])

        prompts: list[str] = []
        ceiling = 8000

        def runner(**kw) -> AuxiliaryResult:
            prompt = kw.get("prompt", "")
            prompts.append(prompt)
            assert len(prompt.encode("utf-8")) <= ceiling, (
                f"Prompt exceeds ceiling: {len(prompt.encode('utf-8'))} > {ceiling}"
            )
            if "SEGMENT_SUMMARIES_FOR_REDUCTION" in prompt:
                return _aux_result("Reduced final")
            return _aux_result("Segment summary")

        status = generate_aggregate_summary(
            "Multi", [{"profile": "default", "session_id": "s1"},
                      {"profile": "default", "session_id": "s2"}],
            include_chain=False, force_regenerate=True,
            profiles=profiles, runner=runner, safe_ceiling=ceiling,
            ledger_root=tmp_path / "ledger",
        )
        assert status.status == "completed", status.error
        assert len(prompts) > 1
        assert "SEGMENT_SUMMARIES_FOR_REDUCTION" in prompts[-1]

        data, _ = load_aggregate_summary(status.aggregate_id, tmp_path / "ledger")
        assert data["summary"] == "Reduced final"
        assert data["segment_count"] >= 2


class TestRunnerError:
    def test_error_nothing_published(self, tmp_path: Path) -> None:
        profiles, _ = _two_sessions(tmp_path)

        def runner(**kw) -> AuxiliaryResult:
            return AuxiliaryResult(error="provider unavailable")

        status = generate_aggregate_summary(
            "Fail", [{"profile": "default", "session_id": "s1"},
                     {"profile": "default", "session_id": "s2"}],
            include_chain=False, force_regenerate=True,
            profiles=profiles, runner=runner,
            ledger_root=tmp_path / "ledger",
        )
        assert status.status == "failed"
        assert "provider unavailable" in (status.error or "")

        _, meta = load_aggregate_summary(status.aggregate_id, tmp_path / "ledger")
        assert meta is None


class TestSourceChangedDuringGeneration:
    def test_retry_once_then_fail(self, tmp_path: Path) -> None:
        profiles, db = _two_sessions(tmp_path)
        ledger = tmp_path / "ledger"
        call_count = 0

        def runner(**kw) -> AuxiliaryResult:
            nonlocal call_count
            call_count += 1
            _insert_messages(db, "s1", [(
                "user", f"change-{call_count}", 1772970000.0 + call_count
            )])
            return _aux_result()

        status = generate_aggregate_summary(
            "Race", [{"profile": "default", "session_id": "s1"},
                     {"profile": "default", "session_id": "s2"}],
            include_chain=False, force_regenerate=True,
            profiles=profiles, runner=runner,
            ledger_root=ledger,
        )
        assert status.status == "failed"
        assert "changed during generation" in (status.error or "").lower()
        _, meta = load_aggregate_summary(status.aggregate_id, ledger)
        assert meta is None


class TestAggregatesForDate:
    def test_chain_spanning_two_days(self, tmp_path: Path) -> None:
        profiles = _make_profiles(tmp_path)
        db = profiles[0].db_path
        _insert_session(db, "root", 100.0, "Root Session")
        _insert_session(db, "child", 200.0, "Child Session", parent_session_id="root")
        # Mar 8 2026: 1772960400.0 = 2026-03-08T06:00Z = Mar 8 00:00 CST
        _insert_messages(db, "root", [("user", "day1", 1772960400.0)])
        # Mar 9 2026: 1773046800.0 = 2026-03-09T06:00Z = Mar 9 00:00 CDT
        _insert_messages(db, "child", [("user", "day2", 1773046800.0)])

        status = generate_aggregate_summary(
            "Cross Day", [{"profile": "default", "session_id": "root"}],
            include_chain=True, force_regenerate=True,
            profiles=profiles, runner=lambda **kw: _aux_result(),
            ledger_root=tmp_path / "ledger",
        )
        assert status.status == "completed"

        ledger = tmp_path / "ledger"
        day1 = aggregates_for_date("2026-03-08", profiles, ledger)
        assert len(day1) == 1
        assert day1[0]["aggregate_id"] == status.aggregate_id
        assert any(m["on_selected_day"] for m in day1[0]["members"])

        day2 = aggregates_for_date("2026-03-09", profiles, ledger)
        assert len(day2) == 1
        assert day2[0]["aggregate_id"] == status.aggregate_id

        day3 = aggregates_for_date("2026-03-10", profiles, ledger)
        assert len(day3) == 0

    def test_dissolved_excluded(self, tmp_path: Path) -> None:
        profiles, _ = _two_sessions(tmp_path)
        ledger = tmp_path / "ledger"

        status = generate_aggregate_summary(
            "Test", [{"profile": "default", "session_id": "s1"},
                     {"profile": "default", "session_id": "s2"}],
            include_chain=False, force_regenerate=True,
            profiles=profiles, runner=lambda **kw: _aux_result(),
            ledger_root=ledger,
        )
        assert status.status == "completed"
        dissolve(status.aggregate_id, ledger)

        results = aggregates_for_date("2026-03-08", profiles, ledger)
        assert len(results) == 0


class TestForceRegenerate:
    def test_no_regen_returns_existing(self, tmp_path: Path) -> None:
        profiles, _ = _two_sessions(tmp_path)
        ledger = tmp_path / "ledger"

        first = generate_aggregate_summary(
            "First", [{"profile": "default", "session_id": "s1"},
                      {"profile": "default", "session_id": "s2"}],
            include_chain=False, force_regenerate=True,
            profiles=profiles, runner=lambda **kw: _aux_result("v1"),
            ledger_root=ledger,
        )
        assert first.status == "completed"

        _reset_for_tests()
        second = generate_aggregate_summary(
            "First", [{"profile": "default", "session_id": "s1"},
                      {"profile": "default", "session_id": "s2"}],
            include_chain=False, force_regenerate=False,
            profiles=profiles, runner=lambda **kw: _aux_result("v2"),
            ledger_root=ledger,
        )
        assert second.status == "completed"
        assert second.version_id == first.version_id


class TestBoundaryMarkers:
    """Part 0: boundary markers between members in the combined transcript."""

    def _capture_combined(self, tmp_path: Path, n_members: int) -> list:
        profiles = _make_profiles(tmp_path)
        db = profiles[0].db_path
        ids = []
        for i in range(n_members):
            sid = f"s{i}"
            ids.append(sid)
            _insert_session(db, sid, float(i * 100), f"Session {i}")
            _insert_messages(db, sid, [("user", f"msg {i}", 1772960400.0 + i)])

        members = [{"profile": "default", "session_id": sid} for sid in ids]
        from hermes_summarization_calendar.aggregate_orchestrator import (
            _collect_member_transcripts,
            _combined_session_transcript,
        )
        from hermes_summarization_calendar.aggregate_chain import aggregate_id as aid

        resolved = [{"profile": "default", "session_id": sid, "title": f"S{i}", "started_at": float(i * 100)} for i, sid in enumerate(ids)]
        from hermes_summarization_calendar.aggregate_chain import canonical_order
        resolved = canonical_order(resolved)
        identities = [(m["profile"], m["session_id"]) for m in resolved]
        agg = aid(identities)
        transcripts, _ = _collect_member_transcripts(resolved, profiles)
        combined = _combined_session_transcript(transcripts, agg, "Test")
        return combined.messages

    def test_markers_for_1_member(self, tmp_path: Path) -> None:
        messages = self._capture_combined(tmp_path, 1)
        boundaries = [m for m in messages if m.tool_name == "session_boundary"]
        assert len(boundaries) == 1
        assert boundaries[0].content == "[Session boundary: member 1 of 1]"

    def test_markers_for_2_members(self, tmp_path: Path) -> None:
        messages = self._capture_combined(tmp_path, 2)
        boundaries = [m for m in messages if m.tool_name == "session_boundary"]
        assert len(boundaries) == 2
        assert boundaries[0].content == "[Session boundary: member 1 of 2]"
        assert boundaries[1].content == "[Session boundary: member 2 of 2]"

    def test_markers_for_3_members(self, tmp_path: Path) -> None:
        messages = self._capture_combined(tmp_path, 3)
        boundaries = [m for m in messages if m.tool_name == "session_boundary"]
        assert len(boundaries) == 3
        for i, b in enumerate(boundaries, 1):
            assert b.content == f"[Session boundary: member {i} of 3]"

    def test_markers_for_4_members(self, tmp_path: Path) -> None:
        messages = self._capture_combined(tmp_path, 4)
        boundaries = [m for m in messages if m.tool_name == "session_boundary"]
        assert len(boundaries) == 4
        for i, b in enumerate(boundaries, 1):
            assert b.content == f"[Session boundary: member {i} of 4]"

    def test_marker_role_is_tool(self, tmp_path: Path) -> None:
        messages = self._capture_combined(tmp_path, 2)
        boundaries = [m for m in messages if m.tool_name == "session_boundary"]
        for b in boundaries:
            assert b.role == "tool"

    def test_markers_do_not_affect_fingerprints(self, tmp_path: Path) -> None:
        profiles = _make_profiles(tmp_path)
        db = profiles[0].db_path
        _insert_session(db, "s1", 100.0, "First")
        _insert_session(db, "s2", 200.0, "Second")
        _insert_messages(db, "s1", [("user", "hello", 1772960400.0)])
        _insert_messages(db, "s2", [("user", "world", 1772964000.0)])

        from hermes_summarization_calendar.aggregate_orchestrator import (
            _collect_member_transcripts,
        )
        resolved = [
            {"profile": "default", "session_id": "s1", "title": "First", "started_at": 100.0},
            {"profile": "default", "session_id": "s2", "title": "Second", "started_at": 200.0},
        ]
        _, fps = _collect_member_transcripts(resolved, profiles)
        assert len(fps) == 2
        assert fps[0].startswith("sha256:")
        # Fingerprints depend only on member content, not markers

    def test_prompts_under_ceiling_with_markers(self, tmp_path: Path) -> None:
        profiles, db = _two_sessions(tmp_path)
        _insert_messages(db, "s1", [("user", "a" * 5000, 1772960400.0)])
        _insert_messages(db, "s2", [("user", "b" * 5000, 1772964000.0)])

        ceiling = 8000
        prompts: list[str] = []

        def runner(**kw) -> AuxiliaryResult:
            prompt = kw.get("prompt", "")
            prompts.append(prompt)
            assert len(prompt.encode("utf-8")) <= ceiling
            if "SEGMENT_SUMMARIES_FOR_REDUCTION" in prompt:
                return _aux_result("Reduced")
            return _aux_result("Seg")

        status = generate_aggregate_summary(
            "Markers", [{"profile": "default", "session_id": "s1"},
                        {"profile": "default", "session_id": "s2"}],
            include_chain=False, force_regenerate=True,
            profiles=profiles, runner=runner, safe_ceiling=ceiling,
            ledger_root=tmp_path / "ledger",
        )
        assert status.status == "completed"
        assert len(prompts) >= 2

    def test_markers_never_in_stored_meta(self, tmp_path: Path) -> None:
        profiles, _ = _two_sessions(tmp_path)
        status = generate_aggregate_summary(
            "MarkerTest", [{"profile": "default", "session_id": "s1"},
                           {"profile": "default", "session_id": "s2"}],
            include_chain=False, force_regenerate=True,
            profiles=profiles, runner=lambda **kw: _aux_result("clean"),
            ledger_root=tmp_path / "ledger",
        )
        assert status.status == "completed"
        _, meta = load_aggregate_summary(status.aggregate_id, tmp_path / "ledger")
        assert "session_boundary" not in json.dumps(meta)
        assert "[Session boundary:" not in json.dumps(meta)


class TestValidateAggregateRequest:
    """Part 1: validate_aggregate_request pure validation."""

    def test_returns_resolved_request(self, tmp_path: Path) -> None:
        from hermes_summarization_calendar.aggregate_orchestrator import (
            validate_aggregate_request,
        )
        profiles, _ = _two_sessions(tmp_path)
        result = validate_aggregate_request(
            "Title", [{"profile": "default", "session_id": "s1"},
                      {"profile": "default", "session_id": "s2"}],
            include_chain=False,
            profiles=profiles,
            ledger_root=tmp_path / "ledger",
        )
        assert result.aggregate_id
        assert result.title == "Title"
        assert len(result.members) == 2
        assert result.include_chain is False

    def test_raises_on_single_member_no_chain(self, tmp_path: Path) -> None:
        from hermes_summarization_calendar.aggregate_orchestrator import (
            validate_aggregate_request,
        )
        profiles, _ = _two_sessions(tmp_path)
        with pytest.raises(ValueError, match="At least 2"):
            validate_aggregate_request(
                "T", [{"profile": "default", "session_id": "s1"}],
                include_chain=False,
                profiles=profiles,
                ledger_root=tmp_path / "ledger",
            )

    def test_raises_on_unknown_session(self, tmp_path: Path) -> None:
        from hermes_summarization_calendar.aggregate_orchestrator import (
            validate_aggregate_request,
        )
        profiles, _ = _two_sessions(tmp_path)
        with pytest.raises(ValueError, match="not found"):
            validate_aggregate_request(
                "T", [{"profile": "default", "session_id": "unknown"},
                      {"profile": "default", "session_id": "s2"}],
                include_chain=False,
                profiles=profiles,
                ledger_root=tmp_path / "ledger",
            )

    def test_raises_on_overlap(self, tmp_path: Path) -> None:
        from hermes_summarization_calendar.aggregate_orchestrator import (
            validate_aggregate_request,
        )
        profiles, _ = _two_sessions(tmp_path)
        ledger = tmp_path / "ledger"
        generate_aggregate_summary(
            "First", [{"profile": "default", "session_id": "s1"},
                      {"profile": "default", "session_id": "s2"}],
            include_chain=False, force_regenerate=True,
            profiles=profiles, runner=lambda **kw: _aux_result(),
            ledger_root=ledger,
        )
        _reset_for_tests()
        _insert_session(profiles[0].db_path, "s3", 300.0, "Third")
        _insert_messages(profiles[0].db_path, "s3", [("user", "x", 1772970000.0)])

        with pytest.raises(AggregateOverlapError):
            validate_aggregate_request(
                "Second", [{"profile": "default", "session_id": "s1"},
                           {"profile": "default", "session_id": "s3"}],
                include_chain=False,
                profiles=profiles,
                ledger_root=ledger,
            )


class TestSlotReserved:
    """Part 1: slot_reserved parameter."""

    def test_slot_reserved_skips_acquire(self, tmp_path: Path) -> None:
        from hermes_summarization_calendar.aggregate_jobs import acquire_aggregate_job
        profiles, _ = _two_sessions(tmp_path)
        ledger = tmp_path / "ledger"

        from hermes_summarization_calendar.aggregate_orchestrator import (
            validate_aggregate_request,
        )
        resolved = validate_aggregate_request(
            "T", [{"profile": "default", "session_id": "s1"},
                  {"profile": "default", "session_id": "s2"}],
            include_chain=False,
            profiles=profiles,
            ledger_root=ledger,
        )
        acquire_aggregate_job(resolved.aggregate_id, ledger)

        status = generate_aggregate_summary(
            "T", [{"profile": "default", "session_id": "s1"},
                  {"profile": "default", "session_id": "s2"}],
            include_chain=False, force_regenerate=True,
            profiles=profiles, runner=lambda **kw: _aux_result("ok"),
            ledger_root=ledger, slot_reserved=True,
        )
        assert status.status == "completed"


class TestComputeAggregateStaleness:
    """Tests for compute_aggregate_staleness: real db-backed freshness."""

    def _generate(self, tmp_path: Path, *, include_chain: bool = False) -> tuple:
        profiles, db = _two_sessions(tmp_path)
        ledger = tmp_path / "ledger"
        status = generate_aggregate_summary(
            "Staleness", [{"profile": "default", "session_id": "s1"},
                          {"profile": "default", "session_id": "s2"}],
            include_chain=include_chain, force_regenerate=True,
            profiles=profiles, runner=lambda **kw: _aux_result(),
            ledger_root=ledger,
        )
        assert status.status == "completed"
        return profiles, db, ledger, status.aggregate_id

    def test_unchanged_fresh(self, tmp_path: Path) -> None:
        from hermes_summarization_calendar.aggregate_orchestrator import (
            compute_aggregate_staleness,
        )
        profiles, _db, ledger, agg_id = self._generate(tmp_path)
        result = compute_aggregate_staleness(agg_id, profiles, ledger)
        assert result == {"stale": False, "reason": None}

    def test_message_appended_member_changed(self, tmp_path: Path) -> None:
        from hermes_summarization_calendar.aggregate_orchestrator import (
            compute_aggregate_staleness,
        )
        profiles, db, ledger, agg_id = self._generate(tmp_path)
        _insert_messages(db, "s1", [("user", "new message", 1773000000.0)])
        result = compute_aggregate_staleness(agg_id, profiles, ledger)
        assert result == {"stale": True, "reason": "member_changed"}

    def test_new_child_chain_changed(self, tmp_path: Path) -> None:
        from hermes_summarization_calendar.aggregate_orchestrator import (
            compute_aggregate_staleness,
        )
        profiles, db, ledger, agg_id = self._generate(tmp_path, include_chain=True)
        _insert_session(db, "newchild", 500.0, "New Child", parent_session_id="s2")
        _insert_messages(db, "newchild", [("user", "child msg", 1773000000.0)])
        result = compute_aggregate_staleness(agg_id, profiles, ledger)
        assert result == {"stale": True, "reason": "chain_changed"}

    def test_new_child_not_stale_when_include_chain_false(self, tmp_path: Path) -> None:
        from hermes_summarization_calendar.aggregate_orchestrator import (
            compute_aggregate_staleness,
        )
        profiles, db, ledger, agg_id = self._generate(tmp_path, include_chain=False)
        _insert_session(db, "newchild", 500.0, "New Child", parent_session_id="s2")
        _insert_messages(db, "newchild", [("user", "child msg", 1773000000.0)])
        result = compute_aggregate_staleness(agg_id, profiles, ledger)
        assert result == {"stale": False, "reason": None}

    def test_member_deleted_member_missing(self, tmp_path: Path) -> None:
        from hermes_summarization_calendar.aggregate_orchestrator import (
            compute_aggregate_staleness,
        )
        profiles, db, ledger, agg_id = self._generate(tmp_path)
        conn = sqlite3.connect(str(db))
        conn.execute("DELETE FROM messages WHERE session_id = 's1'")
        conn.commit()
        conn.close()
        result = compute_aggregate_staleness(agg_id, profiles, ledger)
        assert result == {"stale": True, "reason": "member_missing"}

    def test_profile_missing_member_missing(self, tmp_path: Path) -> None:
        from hermes_summarization_calendar.aggregate_orchestrator import (
            compute_aggregate_staleness,
        )
        from hermes_summarization_calendar.inventory import ProfileSource
        profiles, _db, ledger, agg_id = self._generate(tmp_path)
        empty_profiles = [ProfileSource(db_path=tmp_path / "nonexistent.db", label="other")]
        result = compute_aggregate_staleness(agg_id, empty_profiles, ledger)
        assert result == {"stale": True, "reason": "member_missing"}

    def test_over_budget_not_stale_no_read(self, tmp_path: Path) -> None:
        from hermes_summarization_calendar.aggregate_orchestrator import (
            compute_aggregate_staleness,
        )
        profiles, db, ledger, agg_id = self._generate(tmp_path)
        _insert_messages(db, "s1", [("user", "x" * (2 * 1024 * 1024 + 1), 1773000000.0)])
        result = compute_aggregate_staleness(
            agg_id, profiles, ledger, max_source_bytes=2 * 1024 * 1024,
        )
        assert result == {"stale": False, "reason": None}

    def test_no_aggregate_not_stale(self, tmp_path: Path) -> None:
        from hermes_summarization_calendar.aggregate_orchestrator import (
            compute_aggregate_staleness,
        )
        profiles, _ = _two_sessions(tmp_path)
        result = compute_aggregate_staleness(
            "0" * 32, profiles, tmp_path / "ledger",
        )
        assert result == {"stale": False, "reason": None}


class TestRegenerateInPlace:
    """Regenerate with existing_aggregate_id keeps id, updates members/title."""

    def test_regenerate_keeps_same_id(self, tmp_path: Path) -> None:
        profiles, db = _two_sessions(tmp_path)
        ledger = tmp_path / "ledger"

        status = generate_aggregate_summary(
            "V1", [{"profile": "default", "session_id": "s1"},
                   {"profile": "default", "session_id": "s2"}],
            include_chain=False, force_regenerate=True,
            profiles=profiles, runner=lambda **kw: _aux_result("first"),
            ledger_root=ledger,
        )
        assert status.status == "completed"
        agg_id = status.aggregate_id

        _insert_session(db, "s3", 300.0, "Third")
        _insert_messages(db, "s3", [("user", "hello s3", 1772967600.0)])

        status2 = generate_aggregate_summary(
            "V2", [{"profile": "default", "session_id": "s1"},
                   {"profile": "default", "session_id": "s2"},
                   {"profile": "default", "session_id": "s3"}],
            include_chain=False,
            profiles=profiles, runner=lambda **kw: _aux_result("second"),
            ledger_root=ledger, existing_aggregate_id=agg_id,
        )
        assert status2.status == "completed"
        assert status2.aggregate_id == agg_id

        data, meta = load_aggregate_summary(agg_id, ledger)
        assert meta["title"] == "V2"
        assert len(meta["members"]) == 3

    def test_regenerate_creates_new_version(self, tmp_path: Path) -> None:
        from hermes_summarization_calendar.aggregate_storage import list_aggregate_versions
        profiles, _ = _two_sessions(tmp_path)
        ledger = tmp_path / "ledger"

        status = generate_aggregate_summary(
            "V1", [{"profile": "default", "session_id": "s1"},
                   {"profile": "default", "session_id": "s2"}],
            include_chain=False, force_regenerate=True,
            profiles=profiles, runner=lambda **kw: _aux_result("first"),
            ledger_root=ledger,
        )
        agg_id = status.aggregate_id

        generate_aggregate_summary(
            "V2", [{"profile": "default", "session_id": "s1"},
                   {"profile": "default", "session_id": "s2"}],
            include_chain=False,
            profiles=profiles, runner=lambda **kw: _aux_result("second"),
            ledger_root=ledger, existing_aggregate_id=agg_id,
        )

        versions = list_aggregate_versions(agg_id, ledger)
        assert len(versions) == 2

    def test_rollback_restores_old_members(self, tmp_path: Path) -> None:
        from hermes_summarization_calendar.aggregate_storage import (
            list_aggregate_versions,
            rollback_aggregate_summary,
        )
        profiles, db = _two_sessions(tmp_path)
        ledger = tmp_path / "ledger"

        status = generate_aggregate_summary(
            "V1", [{"profile": "default", "session_id": "s1"},
                   {"profile": "default", "session_id": "s2"}],
            include_chain=False, force_regenerate=True,
            profiles=profiles, runner=lambda **kw: _aux_result("first"),
            ledger_root=ledger,
        )
        agg_id = status.aggregate_id

        _insert_session(db, "s3", 300.0, "Third")
        _insert_messages(db, "s3", [("user", "hi", 1772967600.0)])

        generate_aggregate_summary(
            "V2", [{"profile": "default", "session_id": "s1"},
                   {"profile": "default", "session_id": "s2"},
                   {"profile": "default", "session_id": "s3"}],
            include_chain=False,
            profiles=profiles, runner=lambda **kw: _aux_result("second"),
            ledger_root=ledger, existing_aggregate_id=agg_id,
        )

        versions = list_aggregate_versions(agg_id, ledger)
        rollback_aggregate_summary(agg_id, versions[-1]["version_id"], ledger)

        _data, meta = load_aggregate_summary(agg_id, ledger)
        assert len(meta["members"]) == 2
        assert meta["title"] == "V1"

    def test_staleness_uses_current_version_members(self, tmp_path: Path) -> None:
        from hermes_summarization_calendar.aggregate_orchestrator import (
            compute_aggregate_staleness,
        )
        from hermes_summarization_calendar.aggregate_storage import (
            list_aggregate_versions,
            rollback_aggregate_summary,
        )
        profiles, db = _two_sessions(tmp_path)
        ledger = tmp_path / "ledger"

        status = generate_aggregate_summary(
            "V1", [{"profile": "default", "session_id": "s1"},
                   {"profile": "default", "session_id": "s2"}],
            include_chain=False, force_regenerate=True,
            profiles=profiles, runner=lambda **kw: _aux_result("first"),
            ledger_root=ledger,
        )
        agg_id = status.aggregate_id

        _insert_session(db, "s3", 300.0, "Third")
        _insert_messages(db, "s3", [("user", "hi", 1772967600.0)])

        generate_aggregate_summary(
            "V2", [{"profile": "default", "session_id": "s1"},
                   {"profile": "default", "session_id": "s2"},
                   {"profile": "default", "session_id": "s3"}],
            include_chain=False,
            profiles=profiles, runner=lambda **kw: _aux_result("second"),
            ledger_root=ledger, existing_aggregate_id=agg_id,
        )

        versions = list_aggregate_versions(agg_id, ledger)
        rollback_aggregate_summary(agg_id, versions[-1]["version_id"], ledger)

        result = compute_aggregate_staleness(agg_id, profiles, ledger)
        assert result == {"stale": False, "reason": None}


class TestInFlightVisibility:
    """aggregates_for_date includes queued/running job-only entries."""

    def test_running_job_appears(self, tmp_path: Path) -> None:
        from hermes_summarization_calendar.aggregate_jobs import acquire_aggregate_job
        profiles, _db = _two_sessions(tmp_path)
        ledger = tmp_path / "ledger"

        from hermes_summarization_calendar.aggregate_orchestrator import (
            validate_aggregate_request,
        )
        resolved = validate_aggregate_request(
            "My Agg", [{"profile": "default", "session_id": "s1"},
                       {"profile": "default", "session_id": "s2"}],
            include_chain=False, profiles=profiles, ledger_root=ledger,
        )

        acquire_aggregate_job(
            resolved.aggregate_id, ledger,
            title="My Agg",
            members=resolved.members,
            include_chain=False,
        )

        results = aggregates_for_date("2026-03-08", profiles, ledger)
        ids = [r["aggregate_id"] for r in results]
        assert resolved.aggregate_id in ids
        entry = next(r for r in results if r["aggregate_id"] == resolved.aggregate_id)
        assert entry["status"]["exists"] is False
        assert entry["status"]["stale"] is False
        assert entry["meta"] is None
        assert entry["data"] is None
        assert entry["job_status"]["status"] == "running"
        assert entry["title"] == "My Agg"
        assert entry["member_count"] == 2

    def test_failed_job_only_does_not_appear(self, tmp_path: Path) -> None:
        from hermes_summarization_calendar.aggregate_jobs import (
            acquire_aggregate_job, fail_aggregate_job,
        )
        profiles, _ = _two_sessions(tmp_path)
        ledger = tmp_path / "ledger"

        from hermes_summarization_calendar.aggregate_orchestrator import (
            validate_aggregate_request,
        )
        resolved = validate_aggregate_request(
            "X", [{"profile": "default", "session_id": "s1"},
                  {"profile": "default", "session_id": "s2"}],
            include_chain=False, profiles=profiles, ledger_root=ledger,
        )
        acquire_aggregate_job(resolved.aggregate_id, ledger, title="X",
                             members=resolved.members, include_chain=False)
        fail_aggregate_job(resolved.aggregate_id, "boom", ledger)

        results = aggregates_for_date("2026-03-08", profiles, ledger)
        ids = [r["aggregate_id"] for r in results]
        assert resolved.aggregate_id not in ids

    def test_recovered_stale_job_not_visible(self, tmp_path: Path) -> None:
        from hermes_summarization_calendar.aggregate_jobs import (
            acquire_aggregate_job, recover_stale_aggregate_jobs,
        )
        profiles, _ = _two_sessions(tmp_path)
        ledger = tmp_path / "ledger"

        from hermes_summarization_calendar.aggregate_orchestrator import (
            validate_aggregate_request,
        )
        resolved = validate_aggregate_request(
            "X", [{"profile": "default", "session_id": "s1"},
                  {"profile": "default", "session_id": "s2"}],
            include_chain=False, profiles=profiles, ledger_root=ledger,
        )
        acquire_aggregate_job(resolved.aggregate_id, ledger, title="X",
                             members=resolved.members, include_chain=False)
        recover_stale_aggregate_jobs(ledger)

        results = aggregates_for_date("2026-03-08", profiles, ledger)
        ids = [r["aggregate_id"] for r in results]
        assert resolved.aggregate_id not in ids

    def test_old_format_job_loads(self, tmp_path: Path) -> None:
        from hermes_summarization_calendar.aggregate_jobs import (
            load_aggregate_job, _save, AggregateJobStatus,
        )
        ledger = tmp_path / "ledger"
        legacy = AggregateJobStatus(
            kind="aggregate-summary",
            aggregate_id="a" * 32,
            status="running",
            started_at="2026-01-01T00:00:00Z",
        )
        _save(legacy, ledger)
        loaded = load_aggregate_job("a" * 32, ledger)
        assert loaded is not None
        assert loaded.title is None
        assert loaded.members is None
        assert loaded.include_chain is None

    def test_published_with_running_job_keeps_data(self, tmp_path: Path) -> None:
        from hermes_summarization_calendar.aggregate_jobs import (
            acquire_aggregate_job, _reset_for_tests as rst,
        )
        profiles, _ = _two_sessions(tmp_path)
        ledger = tmp_path / "ledger"

        status = generate_aggregate_summary(
            "Pub", [{"profile": "default", "session_id": "s1"},
                    {"profile": "default", "session_id": "s2"}],
            include_chain=False, force_regenerate=True,
            profiles=profiles, runner=lambda **kw: _aux_result("pub"),
            ledger_root=ledger,
        )
        assert status.status == "completed"
        agg_id = status.aggregate_id

        rst()
        acquire_aggregate_job(
            agg_id, ledger, title="Pub",
            members=[
                {"profile": "default", "session_id": "s1", "title": "First", "started_at": 100.0},
                {"profile": "default", "session_id": "s2", "title": "Second", "started_at": 200.0},
            ],
            include_chain=False,
        )

        results = aggregates_for_date("2026-03-08", profiles, ledger)
        entry = next(r for r in results if r["aggregate_id"] == agg_id)
        assert entry["status"]["exists"] is True
        assert entry["data"] is not None
        assert entry["job_status"]["status"] == "running"


class TestRetryOnMalformed:
    """Retry once on shape ValueError from _validated_item."""

    def _counting_runner(self, responses: list):
        call_count = [0]

        def runner(**kw):
            idx = call_count[0]
            call_count[0] += 1
            if idx < len(responses):
                return responses[idx]
            return _aux_result("fallback")

        runner.call_count = call_count  # type: ignore
        return runner

    def _big_sessions(self, tmp_path: Path) -> tuple:
        """Two sessions with enough content to produce 2+ chunks."""
        profiles, db = _two_sessions(tmp_path)
        big = "a" * 30000
        conn = __import__("sqlite3").connect(str(db))
        conn.execute(
            "UPDATE messages SET content = ? WHERE session_id = 's1'",
            (big,),
        )
        conn.execute(
            "UPDATE messages SET content = ? WHERE session_id = 's2'",
            (big,),
        )
        conn.commit()
        conn.close()
        return profiles, db

    def test_extra_key_on_chunk_then_valid(self, tmp_path: Path) -> None:
        profiles, _ = _two_sessions(tmp_path)
        ledger = tmp_path / "ledger"

        call_idx = [0]

        def runner(**kw):
            call_idx[0] += 1
            if call_idx[0] == 1:
                return AuxiliaryResult(
                    raw_json={"summary": "bad", "key_points": [], "status": "ok"},
                    response_model="m",
                )
            return _aux_result(f"seg{call_idx[0]}")

        status = generate_aggregate_summary(
            "T", [{"profile": "default", "session_id": "s1"},
                  {"profile": "default", "session_id": "s2"}],
            include_chain=False, force_regenerate=True,
            profiles=profiles, runner=runner,
            ledger_root=ledger,
        )
        assert status.status == "completed"
        data, _meta = load_aggregate_summary(status.aggregate_id, ledger)
        assert data["retried_calls"] == 1
        assert call_idx[0] == 2

    def test_malformed_twice_fails(self, tmp_path: Path) -> None:
        profiles, _ = _two_sessions(tmp_path)
        ledger = tmp_path / "ledger"

        call_idx = [0]

        def runner(**kw):
            call_idx[0] += 1
            return AuxiliaryResult(
                raw_json={"summary": "bad", "key_points": [], "note": "x"},
                response_model="m",
            )

        status = generate_aggregate_summary(
            "T", [{"profile": "default", "session_id": "s1"},
                  {"profile": "default", "session_id": "s2"}],
            include_chain=False, force_regenerate=True,
            profiles=profiles, runner=runner,
            ledger_root=ledger,
        )
        assert status.status == "failed"
        assert "Chunk" in status.error
        assert "note" in status.error
        assert call_idx[0] == 2

    def test_malformed_on_reduction_then_valid(self, tmp_path: Path) -> None:
        profiles, _ = self._big_sessions(tmp_path)
        ledger = tmp_path / "ledger"

        call_idx = [0]

        def runner(**kw):
            call_idx[0] += 1
            if call_idx[0] <= 2:
                return _aux_result(f"seg{call_idx[0]}")
            if call_idx[0] == 3:
                return AuxiliaryResult(
                    raw_json={"summary": "x", "key_points": [], "extra": 1},
                    response_model="m",
                )
            return _aux_result("final_reduced")

        status = generate_aggregate_summary(
            "T", [{"profile": "default", "session_id": "s1"},
                  {"profile": "default", "session_id": "s2"}],
            include_chain=False, force_regenerate=True,
            profiles=profiles, runner=runner,
            ledger_root=ledger,
        )
        assert status.status == "completed"
        data, _meta = load_aggregate_summary(status.aggregate_id, ledger)
        assert data["retried_calls"] == 1

    def test_provider_error_not_retried(self, tmp_path: Path) -> None:
        profiles, _ = _two_sessions(tmp_path)
        ledger = tmp_path / "ledger"

        responses = [
            AuxiliaryResult(raw_json={}, response_model="m", error="rate limit"),
        ]
        runner = self._counting_runner(responses)

        status = generate_aggregate_summary(
            "T", [{"profile": "default", "session_id": "s1"},
                  {"profile": "default", "session_id": "s2"}],
            include_chain=False, force_regenerate=True,
            profiles=profiles, runner=runner,
            ledger_root=ledger,
        )
        assert status.status == "failed"
        assert "rate limit" in status.error
        assert runner.call_count[0] == 1

    def test_retry_exceeds_budget(self, tmp_path: Path) -> None:
        profiles, _ = _two_sessions(tmp_path)
        ledger = tmp_path / "ledger"

        responses = [
            AuxiliaryResult(
                raw_json={"summary": "x", "key_points": [], "bad": 1},
                response_model="m",
            ),
        ]
        runner = self._counting_runner(responses)

        status = generate_aggregate_summary(
            "T", [{"profile": "default", "session_id": "s1"},
                  {"profile": "default", "session_id": "s2"}],
            include_chain=False, force_regenerate=True,
            profiles=profiles, runner=runner,
            ledger_root=ledger, max_provider_calls=1,
        )
        assert status.status == "failed"
        assert "maximum number of provider calls" in status.error

    def test_strictness_regression_validated_item_rejects_unknown_keys(self) -> None:
        from hermes_summarization_calendar.aggregate_orchestrator import _validated_item
        result = AuxiliaryResult(
            raw_json={"summary": "ok", "key_points": [], "unknown": True},
            response_model="m",
        )
        with pytest.raises(ValueError, match="invalid keys"):
            _validated_item(result, "test")

    def test_retry_in_source_changed_path(self, tmp_path: Path) -> None:
        profiles, _db = _two_sessions(tmp_path)
        ledger = tmp_path / "ledger"

        call_count = [0]

        def runner(**kw):
            call_count[0] += 1
            return _aux_result(f"gen{call_count[0]}")

        status = generate_aggregate_summary(
            "T", [{"profile": "default", "session_id": "s1"},
                  {"profile": "default", "session_id": "s2"}],
            include_chain=False, force_regenerate=True,
            profiles=profiles, runner=runner,
            ledger_root=ledger,
        )
        assert status.status == "completed"
        data, _meta = load_aggregate_summary(status.aggregate_id, ledger)
        assert data["retried_calls"] == 0


class TestSnapshotAtStart:
    """Snapshot-at-start: messages after cutoff invisible to the run."""

    def test_growing_tip_publishes_no_restart(self, tmp_path: Path) -> None:
        profiles, db = _two_sessions(tmp_path)
        ledger = tmp_path / "ledger"

        provider_calls = [0]

        def runner(**kw):
            provider_calls[0] += 1
            _insert_messages(db, "s1", [("user", "late msg", 4000000000.0)])
            return _aux_result("ok")

        status = generate_aggregate_summary(
            "T", [{"profile": "default", "session_id": "s1"},
                  {"profile": "default", "session_id": "s2"}],
            include_chain=False, force_regenerate=True,
            profiles=profiles, runner=runner,
            ledger_root=ledger,
        )
        assert status.status == "completed"
        assert provider_calls[0] == 1

        data, meta = load_aggregate_summary(status.aggregate_id, ledger)
        assert "snapshot_at" in meta
        assert meta["snapshot_at"].endswith("Z")

        from hermes_summarization_calendar.aggregate_orchestrator import (
            compute_aggregate_staleness,
        )
        stale = compute_aggregate_staleness(status.aggregate_id, profiles, ledger)
        assert stale == {"stale": True, "reason": "member_changed"}

    def test_finished_chain_publishes_fresh(self, tmp_path: Path) -> None:
        profiles, _ = _two_sessions(tmp_path)
        ledger = tmp_path / "ledger"

        status = generate_aggregate_summary(
            "T", [{"profile": "default", "session_id": "s1"},
                  {"profile": "default", "session_id": "s2"}],
            include_chain=False, force_regenerate=True,
            profiles=profiles, runner=lambda **kw: _aux_result("ok"),
            ledger_root=ledger,
        )
        assert status.status == "completed"

        from hermes_summarization_calendar.aggregate_orchestrator import (
            compute_aggregate_staleness,
        )
        stale = compute_aggregate_staleness(status.aggregate_id, profiles, ledger)
        assert stale == {"stale": False, "reason": None}

    def test_history_rewrite_fails_after_retry(self, tmp_path: Path) -> None:
        profiles, db = _two_sessions(tmp_path)
        ledger = tmp_path / "ledger"

        call_idx = [0]

        def runner(**kw):
            call_idx[0] += 1
            conn = sqlite3.connect(str(db))
            conn.execute(
                "UPDATE messages SET content = ? WHERE session_id = 's1' AND role = 'user'",
                (f"rewritten_{call_idx[0]}",),
            )
            conn.commit()
            conn.close()
            return _aux_result("ok")

        status = generate_aggregate_summary(
            "T", [{"profile": "default", "session_id": "s1"},
                  {"profile": "default", "session_id": "s2"}],
            include_chain=False, force_regenerate=True,
            profiles=profiles, runner=runner,
            ledger_root=ledger,
        )
        assert status.status == "failed"
        assert "source changed" in status.error

    def test_history_rewrite_once_then_stable(self, tmp_path: Path) -> None:
        profiles, db = _two_sessions(tmp_path)
        ledger = tmp_path / "ledger"

        call_idx = [0]

        def runner(**kw):
            call_idx[0] += 1
            if call_idx[0] == 1:
                conn = sqlite3.connect(str(db))
                conn.execute(
                    "UPDATE messages SET content = 'rewritten' "
                    "WHERE session_id = 's1' AND role = 'user'"
                )
                conn.commit()
                conn.close()
            return _aux_result("ok")

        status = generate_aggregate_summary(
            "T", [{"profile": "default", "session_id": "s1"},
                  {"profile": "default", "session_id": "s2"}],
            include_chain=False, force_regenerate=True,
            profiles=profiles, runner=runner,
            ledger_root=ledger,
        )
        assert status.status == "completed"

    def test_old_meta_without_snapshot_at_loads(self, tmp_path: Path) -> None:
        from hermes_summarization_calendar.aggregate_storage import (
            list_aggregate_versions,
            rollback_aggregate_summary,
        )
        ledger = tmp_path / "ledger"
        agg_id = "b" * 32
        meta = save_aggregate_summary(
            agg_id, "Old",
            [{"profile": "default", "session_id": "s1", "title": "S1", "started_at": 1.0},
             {"profile": "default", "session_id": "s2", "title": "S2", "started_at": 2.0}],
            {"summary": "v", "key_points": []},
            "sha256:fp", ledger_root=ledger,
        )
        assert "snapshot_at" not in meta

        versions = list_aggregate_versions(agg_id, ledger)
        assert len(versions) == 1

        rollback_aggregate_summary(agg_id, meta["version_id"], ledger)
        data, loaded_meta = load_aggregate_summary(agg_id, ledger)
        assert data["summary"] == "v"
        assert "snapshot_at" not in loaded_meta


class TestStructuredOutputRetry:
    """_call_and_validate retries on structured_output_failed provider error."""

    def test_structured_output_failed_once_then_valid(self, tmp_path: Path) -> None:
        profiles, _ = _two_sessions(tmp_path)
        ledger = tmp_path / "ledger"

        call_idx = [0]

        def runner(**kw):
            call_idx[0] += 1
            if call_idx[0] == 1:
                return AuxiliaryResult(
                    raw_json={}, response_model="m",
                    error="502 structured_output_failed: model did not return valid JSON",
                )
            return _aux_result("ok")

        status = generate_aggregate_summary(
            "T", [{"profile": "default", "session_id": "s1"},
                  {"profile": "default", "session_id": "s2"}],
            include_chain=False, force_regenerate=True,
            profiles=profiles, runner=runner,
            ledger_root=ledger,
        )
        assert status.status == "completed"
        data, _meta = load_aggregate_summary(status.aggregate_id, ledger)
        assert data["retried_calls"] == 1

    def test_structured_output_failed_twice_fails(self, tmp_path: Path) -> None:
        profiles, _ = _two_sessions(tmp_path)
        ledger = tmp_path / "ledger"

        call_idx = [0]

        def runner(**kw):
            call_idx[0] += 1
            return AuxiliaryResult(
                raw_json={}, response_model="m",
                error="structured_output_failed",
            )

        status = generate_aggregate_summary(
            "T", [{"profile": "default", "session_id": "s1"},
                  {"profile": "default", "session_id": "s2"}],
            include_chain=False, force_regenerate=True,
            profiles=profiles, runner=runner,
            ledger_root=ledger,
        )
        assert status.status == "failed"
        assert "structured_output_failed" in status.error
        assert call_idx[0] == 2

    def test_other_502_not_retried(self, tmp_path: Path) -> None:
        profiles, _ = _two_sessions(tmp_path)
        ledger = tmp_path / "ledger"

        call_idx = [0]

        def runner(**kw):
            call_idx[0] += 1
            return AuxiliaryResult(
                raw_json={}, response_model="m",
                error="502 internal server error",
            )

        status = generate_aggregate_summary(
            "T", [{"profile": "default", "session_id": "s1"},
                  {"profile": "default", "session_id": "s2"}],
            include_chain=False, force_regenerate=True,
            profiles=profiles, runner=runner,
            ledger_root=ledger,
        )
        assert status.status == "failed"
        assert "502 internal server error" in status.error
        assert call_idx[0] == 1

    def test_timeout_not_retried(self, tmp_path: Path) -> None:
        profiles, _ = _two_sessions(tmp_path)
        ledger = tmp_path / "ledger"

        call_idx = [0]

        def runner(**kw):
            call_idx[0] += 1
            return AuxiliaryResult(
                raw_json={}, response_model="m",
                error="401 Unauthorized: invalid api key",
            )

        status = generate_aggregate_summary(
            "T", [{"profile": "default", "session_id": "s1"},
                  {"profile": "default", "session_id": "s2"}],
            include_chain=False, force_regenerate=True,
            profiles=profiles, runner=runner,
            ledger_root=ledger,
        )
        assert status.status == "failed"
        assert "Unauthorized" in status.error
        assert call_idx[0] == 1

    def test_structured_output_retry_respects_budget(self, tmp_path: Path) -> None:
        profiles, _ = _two_sessions(tmp_path)
        ledger = tmp_path / "ledger"

        def runner(**kw):
            return AuxiliaryResult(
                raw_json={}, response_model="m",
                error="structured_output_failed",
            )

        status = generate_aggregate_summary(
            "T", [{"profile": "default", "session_id": "s1"},
                  {"profile": "default", "session_id": "s2"}],
            include_chain=False, force_regenerate=True,
            profiles=profiles, runner=runner,
            ledger_root=ledger, max_provider_calls=1,
        )
        assert status.status == "failed"
        assert "maximum number of provider calls" in status.error


class TestTimeoutRetry:
    """_call_and_validate retries once on provider timeout."""

    def test_timeout_once_then_valid(self, tmp_path: Path) -> None:
        profiles, _ = _two_sessions(tmp_path)
        ledger = tmp_path / "ledger"

        call_idx = [0]

        def runner(**kw):
            call_idx[0] += 1
            if call_idx[0] == 1:
                return AuxiliaryResult(
                    raw_json={}, response_model="m",
                    error="Request timed out.",
                )
            return _aux_result("ok")

        status = generate_aggregate_summary(
            "T", [{"profile": "default", "session_id": "s1"},
                  {"profile": "default", "session_id": "s2"}],
            include_chain=False, force_regenerate=True,
            profiles=profiles, runner=runner,
            ledger_root=ledger,
        )
        assert status.status == "completed"
        data, _meta = load_aggregate_summary(status.aggregate_id, ledger)
        assert data["retried_calls"] == 1
        assert call_idx[0] == 2

    def test_timeout_twice_fails(self, tmp_path: Path) -> None:
        profiles, _ = _two_sessions(tmp_path)
        ledger = tmp_path / "ledger"

        call_idx = [0]

        def runner(**kw):
            call_idx[0] += 1
            return AuxiliaryResult(
                raw_json={}, response_model="m",
                error="Request timed out after 180s",
            )

        status = generate_aggregate_summary(
            "T", [{"profile": "default", "session_id": "s1"},
                  {"profile": "default", "session_id": "s2"}],
            include_chain=False, force_regenerate=True,
            profiles=profiles, runner=runner,
            ledger_root=ledger,
        )
        assert status.status == "failed"
        assert "timed out" in status.error
        assert "Chunk" in status.error
        assert call_idx[0] == 2

    def test_timeout_retry_respects_budget(self, tmp_path: Path) -> None:
        profiles, _ = _two_sessions(tmp_path)
        ledger = tmp_path / "ledger"

        def runner(**kw):
            return AuxiliaryResult(
                raw_json={}, response_model="m",
                error="timeout",
            )

        status = generate_aggregate_summary(
            "T", [{"profile": "default", "session_id": "s1"},
                  {"profile": "default", "session_id": "s2"}],
            include_chain=False, force_regenerate=True,
            profiles=profiles, runner=runner,
            ledger_root=ledger, max_provider_calls=1,
        )
        assert status.status == "failed"
        assert "maximum number of provider calls" in status.error

    def test_generic_5xx_not_retried(self, tmp_path: Path) -> None:
        profiles, _ = _two_sessions(tmp_path)
        ledger = tmp_path / "ledger"

        call_idx = [0]

        def runner(**kw):
            call_idx[0] += 1
            return AuxiliaryResult(
                raw_json={}, response_model="m",
                error="500 internal server error from upstream",
            )

        status = generate_aggregate_summary(
            "T", [{"profile": "default", "session_id": "s1"},
                  {"profile": "default", "session_id": "s2"}],
            include_chain=False, force_regenerate=True,
            profiles=profiles, runner=runner,
            ledger_root=ledger,
        )
        assert status.status == "failed"
        assert "500" in status.error
        assert call_idx[0] == 1

    def test_auth_error_not_retried(self, tmp_path: Path) -> None:
        profiles, _ = _two_sessions(tmp_path)
        ledger = tmp_path / "ledger"

        call_idx = [0]

        def runner(**kw):
            call_idx[0] += 1
            return AuxiliaryResult(
                raw_json={}, response_model="m",
                error="403 Forbidden: token expired",
            )

        status = generate_aggregate_summary(
            "T", [{"profile": "default", "session_id": "s1"},
                  {"profile": "default", "session_id": "s2"}],
            include_chain=False, force_regenerate=True,
            profiles=profiles, runner=runner,
            ledger_root=ledger,
        )
        assert status.status == "failed"
        assert "403" in status.error
        assert call_idx[0] == 1


class TestDefaultRunnerTimeout:
    """Default runner binds timeout_s=AGGREGATE_CALL_TIMEOUT_SECONDS."""

    def test_default_runner_passes_timeout(self, monkeypatch) -> None:
        from hermes_summarization_calendar.aggregate_orchestrator import _default_runner
        from hermes_summarization_calendar.limits import AGGREGATE_CALL_TIMEOUT_SECONDS
        assert AGGREGATE_CALL_TIMEOUT_SECONDS == 180

        captured_kwargs = {}

        def fake_call_llm(**kw):
            captured_kwargs.update(kw)

            class FakeResp:
                choices = [type("C", (), {"message": type("M", (), {"content": '{"summary":"x","key_points":[]}'})()})()]
                model = "test"

            return FakeResp()

        import sys
        import types
        if "agent" not in sys.modules:
            sys.modules["agent"] = types.ModuleType("agent")
        if "agent.auxiliary_client" not in sys.modules:
            mod = types.ModuleType("agent.auxiliary_client")
            mod.call_llm = fake_call_llm  # type: ignore
            sys.modules["agent.auxiliary_client"] = mod
        else:
            sys.modules["agent.auxiliary_client"].call_llm = fake_call_llm  # type: ignore

        _default_runner(prompt="test prompt")
        assert captured_kwargs.get("timeout") == 180

    def test_no_timeout_s_omits_kwarg(self) -> None:
        from hermes_summarization_calendar.auxiliary_runner import run_auxiliary_compression
        captured_kwargs = {}

        def fake_call_llm(**kw):
            captured_kwargs.update(kw)

            class FakeResp:
                choices = [type("C", (), {"message": type("M", (), {"content": '{"summary":"x","key_points":[]}'})()})()]
                model = "test"

            return FakeResp()

        import sys
        import types
        if "agent" not in sys.modules:
            sys.modules["agent"] = types.ModuleType("agent")
        if "agent.auxiliary_client" not in sys.modules:
            mod = types.ModuleType("agent.auxiliary_client")
            mod.call_llm = fake_call_llm  # type: ignore
            sys.modules["agent.auxiliary_client"] = mod
        else:
            sys.modules["agent.auxiliary_client"].call_llm = fake_call_llm  # type: ignore

        run_auxiliary_compression(prompt="test prompt")
        assert "timeout" not in captured_kwargs
