"""Tests for aggregate_storage: save/load/versions/rollback/dissolve/staleness."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "dashboard"))

from hermes_summarization_calendar.aggregate_storage import (
    check_staleness,
    dissolve,
    is_dissolved,
    list_aggregate_versions,
    list_all_aggregate_ids,
    load_aggregate_summary,
    rollback_aggregate_summary,
    save_aggregate_summary,
    validate_aggregate_id,
)

AGG_ID = "a" * 32


@pytest.fixture
def ledger_root(tmp_path: Path) -> Path:
    root = tmp_path / "ledger"
    root.mkdir(mode=0o700)
    return root


def _members() -> list[dict]:
    return [
        {"profile": "default", "session_id": "s1", "title": "First", "started_at": 100.0},
        {"profile": "default", "session_id": "s2", "title": "Second", "started_at": 200.0},
    ]


def _data(summary: str = "Combined summary") -> dict:
    return {"summary": summary, "key_points": ["point1", "point2"]}


class TestValidateAggregateId:
    def test_valid_id(self) -> None:
        assert validate_aggregate_id(AGG_ID) == AGG_ID

    def test_rejects_traversal(self) -> None:
        with pytest.raises(ValueError, match="32-character"):
            validate_aggregate_id("../../etc/passwd")

    def test_rejects_short(self) -> None:
        with pytest.raises(ValueError):
            validate_aggregate_id("abc")

    def test_rejects_uppercase(self) -> None:
        with pytest.raises(ValueError):
            validate_aggregate_id("A" * 32)

    def test_rejects_empty(self) -> None:
        with pytest.raises(ValueError):
            validate_aggregate_id("")


class TestSaveAndLoad:
    def test_save_and_load(self, ledger_root: Path) -> None:
        meta = save_aggregate_summary(
            AGG_ID, "My Super Session", _members(), _data(),
            "sha256:fp1", per_member_fingerprints=["sha256:a", "sha256:b"],
            include_chain=True, model="gpt-4", segment_count=2,
            ledger_root=ledger_root,
        )
        assert meta["aggregate_id"] == AGG_ID
        assert meta["title"] == "My Super Session"
        assert meta["version_id"]
        assert validate_aggregate_id(meta["aggregate_id"])

        data, loaded_meta = load_aggregate_summary(AGG_ID, ledger_root)
        assert data == _data()
        assert loaded_meta["title"] == "My Super Session"
        assert loaded_meta["include_chain"] is True
        assert loaded_meta["segment_count"] == 2
        assert len(loaded_meta["members"]) == 2

    def test_path_traversal_rejected(self, ledger_root: Path) -> None:
        with pytest.raises(ValueError):
            save_aggregate_summary(
                "../../evil", "Title", _members(), _data(), "sha256:fp",
                ledger_root=ledger_root,
            )

    def test_no_raw_transcript_in_meta(self, ledger_root: Path) -> None:
        save_aggregate_summary(
            AGG_ID, "Title", _members(), _data(), "sha256:fp",
            ledger_root=ledger_root,
        )
        data, meta = load_aggregate_summary(AGG_ID, ledger_root)
        serialized = json.dumps(meta).lower()
        assert "messages" not in serialized
        assert "transcript" not in serialized
        assert "system_prompt" not in serialized

    def test_rejects_raw_transcript_in_data(self, ledger_root: Path) -> None:
        with pytest.raises(ValueError, match="raw transcript"):
            save_aggregate_summary(
                AGG_ID, "Title", _members(),
                {"summary": "ok", "messages": [{"content": "raw"}]},
                "sha256:fp", ledger_root=ledger_root,
            )

    def test_rejects_empty_members(self, ledger_root: Path) -> None:
        with pytest.raises(ValueError, match="non-empty"):
            save_aggregate_summary(
                AGG_ID, "Title", [], _data(), "sha256:fp",
                ledger_root=ledger_root,
            )

    def test_current_is_symlink(self, ledger_root: Path) -> None:
        save_aggregate_summary(
            AGG_ID, "Title", _members(), _data(), "sha256:fp",
            ledger_root=ledger_root,
        )
        current = ledger_root / "aggregate-summaries" / AGG_ID
        assert current.is_symlink()
        assert (ledger_root / "aggregate-versions" / AGG_ID).is_dir()


class TestVersions:
    def test_multiple_versions_preserved(self, ledger_root: Path) -> None:
        first = save_aggregate_summary(
            AGG_ID, "Title", _members(), _data("v1"), "sha256:fp1",
            ledger_root=ledger_root,
        )
        second = save_aggregate_summary(
            AGG_ID, "Title", _members(), _data("v2"), "sha256:fp2",
            ledger_root=ledger_root,
        )
        assert first["version_id"] != second["version_id"]

        versions = list_aggregate_versions(AGG_ID, ledger_root)
        assert len(versions) == 2
        version_ids = {v["version_id"] for v in versions}
        assert version_ids == {first["version_id"], second["version_id"]}

        data, _ = load_aggregate_summary(AGG_ID, ledger_root)
        assert data == _data("v2")

    def test_rollback(self, ledger_root: Path) -> None:
        first = save_aggregate_summary(
            AGG_ID, "Title", _members(), _data("v1"), "sha256:fp1",
            ledger_root=ledger_root,
        )
        save_aggregate_summary(
            AGG_ID, "Title", _members(), _data("v2"), "sha256:fp2",
            ledger_root=ledger_root,
        )
        restored = rollback_aggregate_summary(
            AGG_ID, first["version_id"], ledger_root
        )
        assert restored is not None
        assert restored["version_id"] == first["version_id"]

        data, _ = load_aggregate_summary(AGG_ID, ledger_root)
        assert data == _data("v1")

    def test_rollback_invalid_version_id(self, ledger_root: Path) -> None:
        save_aggregate_summary(
            AGG_ID, "Title", _members(), _data(), "sha256:fp",
            ledger_root=ledger_root,
        )
        assert rollback_aggregate_summary(AGG_ID, "../../evil", ledger_root) is None

    def test_load_nonexistent(self, ledger_root: Path) -> None:
        data, meta = load_aggregate_summary(AGG_ID, ledger_root)
        assert data is None and meta is None


class TestDissolve:
    def test_dissolve_marks_tombstone(self, ledger_root: Path) -> None:
        save_aggregate_summary(
            AGG_ID, "Title", _members(), _data(), "sha256:fp",
            ledger_root=ledger_root,
        )
        assert not is_dissolved(AGG_ID, ledger_root)
        dissolve(AGG_ID, ledger_root)
        assert is_dissolved(AGG_ID, ledger_root)

    def test_dissolve_preserves_versions(self, ledger_root: Path) -> None:
        save_aggregate_summary(
            AGG_ID, "Title", _members(), _data(), "sha256:fp",
            ledger_root=ledger_root,
        )
        dissolve(AGG_ID, ledger_root)
        versions = list_aggregate_versions(AGG_ID, ledger_root)
        assert len(versions) == 1

    def test_dissolved_still_loadable(self, ledger_root: Path) -> None:
        save_aggregate_summary(
            AGG_ID, "Title", _members(), _data("keep"), "sha256:fp",
            ledger_root=ledger_root,
        )
        dissolve(AGG_ID, ledger_root)
        data, meta = load_aggregate_summary(AGG_ID, ledger_root)
        assert data == _data("keep")


class TestListAllIds:
    def test_returns_all_ids(self, ledger_root: Path) -> None:
        id1 = "a" * 32
        id2 = "b" * 32
        save_aggregate_summary(
            id1, "A", _members(), _data(), "sha256:fp", ledger_root=ledger_root
        )
        save_aggregate_summary(
            id2, "B", _members(), _data(), "sha256:fp", ledger_root=ledger_root
        )
        ids = list_all_aggregate_ids(ledger_root)
        assert id1 in ids and id2 in ids

    def test_empty_when_no_aggregates(self, ledger_root: Path) -> None:
        assert list_all_aggregate_ids(ledger_root) == []


class TestCheckStaleness:
    def test_not_stale(self, ledger_root: Path) -> None:
        save_aggregate_summary(
            AGG_ID, "Title", _members(), _data(), "sha256:combined",
            per_member_fingerprints=["sha256:a", "sha256:b"],
            ledger_root=ledger_root,
        )
        result = check_staleness(
            AGG_ID,
            ["sha256:a", "sha256:b"],
            ["s1", "s2"],
            ["s1", "s2"],
            ledger_root,
        )
        assert result == {"stale": False, "reason": None}

    def test_member_changed(self, ledger_root: Path) -> None:
        save_aggregate_summary(
            AGG_ID, "Title", _members(), _data(), "sha256:combined",
            per_member_fingerprints=["sha256:a", "sha256:b"],
            ledger_root=ledger_root,
        )
        result = check_staleness(
            AGG_ID,
            ["sha256:a", "sha256:CHANGED"],
            ["s1", "s2"],
            ["s1", "s2"],
            ledger_root,
        )
        assert result == {"stale": True, "reason": "member_changed"}

    def test_chain_changed(self, ledger_root: Path) -> None:
        save_aggregate_summary(
            AGG_ID, "Title", _members(), _data(), "sha256:combined",
            per_member_fingerprints=["sha256:a", "sha256:b"],
            ledger_root=ledger_root,
        )
        result = check_staleness(
            AGG_ID,
            ["sha256:a", "sha256:b"],
            ["s1", "s2", "s3"],
            ["s1", "s2"],
            ledger_root,
        )
        assert result == {"stale": True, "reason": "chain_changed"}

    def test_no_aggregate_not_stale(self, ledger_root: Path) -> None:
        result = check_staleness(AGG_ID, [], [], [], ledger_root)
        assert result == {"stale": False, "reason": None}


class TestUndissolve:
    def test_undissolve_removes_tombstone(self, ledger_root: Path) -> None:
        from hermes_summarization_calendar.aggregate_storage import undissolve
        save_aggregate_summary(AGG_ID, "T", _members(), _data(), "sha256:fp", ledger_root=ledger_root)
        dissolve(AGG_ID, ledger_root)
        assert is_dissolved(AGG_ID, ledger_root) is True
        result = undissolve(AGG_ID, ledger_root)
        assert result is True
        assert is_dissolved(AGG_ID, ledger_root) is False

    def test_undissolve_idempotent(self, ledger_root: Path) -> None:
        from hermes_summarization_calendar.aggregate_storage import undissolve
        save_aggregate_summary(AGG_ID, "T", _members(), _data(), "sha256:fp", ledger_root=ledger_root)
        dissolve(AGG_ID, ledger_root)
        undissolve(AGG_ID, ledger_root)
        result = undissolve(AGG_ID, ledger_root)
        assert result is False

    def test_undissolve_never_dissolved(self, ledger_root: Path) -> None:
        from hermes_summarization_calendar.aggregate_storage import undissolve
        save_aggregate_summary(AGG_ID, "T", _members(), _data(), "sha256:fp", ledger_root=ledger_root)
        result = undissolve(AGG_ID, ledger_root)
        assert result is False

    def test_undissolve_validates_id(self, ledger_root: Path) -> None:
        from hermes_summarization_calendar.aggregate_storage import undissolve
        with pytest.raises(ValueError):
            undissolve("not-valid", ledger_root)
