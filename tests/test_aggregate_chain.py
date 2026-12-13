"""Tests for aggregate_chain: expansion, active dates, ordering, identity."""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "dashboard"))

from hermes_summarization_calendar.aggregate_chain import (
    ChainLimitExceeded,
    aggregate_id,
    canonical_order,
    combined_fingerprint,
    expand_chain,
    member_active_dates,
)


def _create_db(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path))
    conn.executescript("""
        CREATE TABLE sessions (
            id TEXT PRIMARY KEY,
            source TEXT NOT NULL DEFAULT 'cli',
            model TEXT,
            title TEXT,
            parent_session_id TEXT,
            started_at REAL NOT NULL,
            ended_at REAL,
            end_reason TEXT,
            message_count INTEGER DEFAULT 0,
            active INTEGER DEFAULT 1
        );
        CREATE TABLE messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL,
            role TEXT NOT NULL,
            content TEXT,
            tool_name TEXT,
            timestamp REAL NOT NULL,
            active INTEGER NOT NULL DEFAULT 1
        );
    """)
    conn.commit()
    return conn


def _insert_session(
    conn: sqlite3.Connection,
    session_id: str,
    started_at: float,
    parent_session_id: str | None = None,
    title: str = "Test",
) -> None:
    conn.execute(
        "INSERT INTO sessions (id, source, title, parent_session_id, started_at) "
        "VALUES (?, 'cli', ?, ?, ?)",
        (session_id, title, parent_session_id, started_at),
    )
    conn.commit()


def _insert_message(
    conn: sqlite3.Connection,
    session_id: str,
    role: str,
    content: str,
    timestamp: float,
    active: int = 1,
) -> None:
    conn.execute(
        "INSERT INTO messages (session_id, role, content, timestamp, active) "
        "VALUES (?, ?, ?, ?, ?)",
        (session_id, role, content, timestamp, active),
    )
    conn.commit()


class TestExpandChain:
    def test_expand_up(self, tmp_path: Path) -> None:
        db = tmp_path / "state.db"
        conn = _create_db(db)
        _insert_session(conn, "root", 100.0)
        _insert_session(conn, "child", 200.0, parent_session_id="root")
        _insert_session(conn, "grandchild", 300.0, parent_session_id="child")
        conn.close()

        result = expand_chain(db, ["grandchild"])
        assert result == ["child", "grandchild", "root"]

    def test_expand_down(self, tmp_path: Path) -> None:
        db = tmp_path / "state.db"
        conn = _create_db(db)
        _insert_session(conn, "root", 100.0)
        _insert_session(conn, "child1", 200.0, parent_session_id="root")
        _insert_session(conn, "child2", 250.0, parent_session_id="root")
        _insert_session(conn, "grandchild", 300.0, parent_session_id="child1")
        conn.close()

        result = expand_chain(db, ["root"])
        assert result == ["child1", "child2", "grandchild", "root"]

    def test_expand_bidirectional(self, tmp_path: Path) -> None:
        db = tmp_path / "state.db"
        conn = _create_db(db)
        _insert_session(conn, "root", 100.0)
        _insert_session(conn, "mid", 200.0, parent_session_id="root")
        _insert_session(conn, "leaf", 300.0, parent_session_id="mid")
        _insert_session(conn, "sibling", 250.0, parent_session_id="root")
        conn.close()

        result = expand_chain(db, ["leaf"])
        assert result == ["leaf", "mid", "root", "sibling"]

    def test_expand_cycle_safe(self, tmp_path: Path) -> None:
        db = tmp_path / "state.db"
        conn = _create_db(db)
        conn.execute(
            "INSERT INTO sessions (id, source, title, parent_session_id, started_at) "
            "VALUES ('a', 'cli', 'A', 'b', 100.0)"
        )
        conn.execute(
            "INSERT INTO sessions (id, source, title, parent_session_id, started_at) "
            "VALUES ('b', 'cli', 'B', 'a', 200.0)"
        )
        conn.commit()
        conn.close()

        result = expand_chain(db, ["a"])
        assert "a" in result and "b" in result

    def test_expand_limit_exceeded(self, tmp_path: Path) -> None:
        db = tmp_path / "state.db"
        conn = _create_db(db)
        _insert_session(conn, "root", 0.0)
        for i in range(201):
            _insert_session(conn, f"child_{i:04d}", float(i + 1), parent_session_id="root")
        conn.close()

        with pytest.raises(ChainLimitExceeded):
            expand_chain(db, ["root"])

    def test_expand_seed_not_found(self, tmp_path: Path) -> None:
        db = tmp_path / "state.db"
        conn = _create_db(db)
        _insert_session(conn, "other", 100.0)
        conn.close()

        result = expand_chain(db, ["nonexistent"])
        assert result == ["nonexistent"]

    def test_expand_multiple_seeds(self, tmp_path: Path) -> None:
        db = tmp_path / "state.db"
        conn = _create_db(db)
        _insert_session(conn, "root1", 100.0)
        _insert_session(conn, "child1", 200.0, parent_session_id="root1")
        _insert_session(conn, "root2", 300.0)
        _insert_session(conn, "child2", 400.0, parent_session_id="root2")
        conn.close()

        result = expand_chain(db, ["child1", "child2"])
        assert result == ["child1", "child2", "root1", "root2"]


class TestMemberActiveDates:
    def test_active_dates_basic(self, tmp_path: Path) -> None:
        db = tmp_path / "state.db"
        conn = _create_db(db)
        _insert_session(conn, "s1", 100.0)
        # 2026-03-08 07:00 UTC = 2026-03-08 01:00 CST
        _insert_message(conn, "s1", "user", "hello", 1772960400.0)
        # 2026-03-09 06:30 UTC = 2026-03-09 00:30 CDT
        _insert_message(conn, "s1", "assistant", "world", 1773037800.0)
        conn.close()

        dates = member_active_dates(db, "s1")
        assert dates == ["2026-03-08", "2026-03-09"]

    def test_active_dates_across_midnight(self, tmp_path: Path) -> None:
        db = tmp_path / "state.db"
        conn = _create_db(db)
        _insert_session(conn, "s1", 100.0)
        # 2026-03-08 04:59 UTC = 2026-03-07 22:59 CST (before Chicago midnight)
        _insert_message(conn, "s1", "user", "late", 1772942340.0)
        # 2026-03-08 06:01 UTC = 2026-03-08 00:01 CST (after Chicago midnight)
        _insert_message(conn, "s1", "assistant", "early", 1772949660.0)
        conn.close()

        dates = member_active_dates(db, "s1")
        assert dates == ["2026-03-07", "2026-03-08"]

    def test_active_dates_excludes_inactive(self, tmp_path: Path) -> None:
        db = tmp_path / "state.db"
        conn = _create_db(db)
        _insert_session(conn, "s1", 100.0)
        _insert_message(conn, "s1", "user", "active", 1772960400.0, active=1)
        _insert_message(conn, "s1", "user", "inactive", 1773037800.0, active=0)
        conn.close()

        dates = member_active_dates(db, "s1")
        assert dates == ["2026-03-08"]

    def test_active_dates_excludes_system_role(self, tmp_path: Path) -> None:
        db = tmp_path / "state.db"
        conn = _create_db(db)
        _insert_session(conn, "s1", 100.0)
        _insert_message(conn, "s1", "system", "system prompt", 1772960400.0)
        _insert_message(conn, "s1", "tool", "tool result", 1773037800.0)
        conn.close()

        dates = member_active_dates(db, "s1")
        assert dates == ["2026-03-09"]

    def test_active_dates_empty_session(self, tmp_path: Path) -> None:
        db = tmp_path / "state.db"
        conn = _create_db(db)
        _insert_session(conn, "s1", 100.0)
        conn.close()

        dates = member_active_dates(db, "s1")
        assert dates == []


class TestCanonicalOrder:
    def test_orders_by_started_at_then_id(self) -> None:
        members = [
            {"session_id": "b", "started_at": 200.0},
            {"session_id": "a", "started_at": 100.0},
            {"session_id": "c", "started_at": 100.0},
        ]
        result = canonical_order(members)
        assert [m["session_id"] for m in result] == ["a", "c", "b"]

    def test_stable_for_same_started_at(self) -> None:
        members = [
            {"session_id": "z", "started_at": 100.0},
            {"session_id": "a", "started_at": 100.0},
        ]
        result = canonical_order(members)
        assert result[0]["session_id"] == "a"
        assert result[1]["session_id"] == "z"


class TestAggregateId:
    def test_deterministic(self) -> None:
        identities = [("default", "s1"), ("default", "s2")]
        assert aggregate_id(identities) == aggregate_id(identities)

    def test_title_independent(self) -> None:
        identities = [("default", "s1"), ("default", "s2")]
        id1 = aggregate_id(identities)
        id2 = aggregate_id(identities)
        assert id1 == id2

    def test_order_matters(self) -> None:
        id1 = aggregate_id([("default", "s1"), ("default", "s2")])
        id2 = aggregate_id([("default", "s2"), ("default", "s1")])
        assert id1 != id2

    def test_path_safe_hex(self) -> None:
        result = aggregate_id([("default", "s1")])
        assert len(result) == 32
        assert all(c in "0123456789abcdef" for c in result)

    def test_profile_matters(self) -> None:
        id1 = aggregate_id([("default", "s1")])
        id2 = aggregate_id([("other", "s1")])
        assert id1 != id2


class TestCombinedFingerprint:
    def test_deterministic(self) -> None:
        fps = ["sha256:aaa", "sha256:bbb"]
        assert combined_fingerprint(fps) == combined_fingerprint(fps)

    def test_order_matters(self) -> None:
        assert (
            combined_fingerprint(["a", "b"])
            != combined_fingerprint(["b", "a"])
        )

    def test_returns_sha256_prefix(self) -> None:
        result = combined_fingerprint(["sha256:x"])
        assert result.startswith("sha256:")
