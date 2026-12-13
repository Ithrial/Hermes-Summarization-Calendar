"""Tests for HERMES_HOME root normalisation (profile-scoped → root).

Verifies that when the desktop app scopes a request to a profile
(HERMES_HOME=<root>/profiles/<name>), both profile discovery and the
summary ledger always operate on the ROOT.
"""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "dashboard"))

import pytest

from hermes_summarization_calendar.hermes_root import resolve_hermes_root
from hermes_summarization_calendar.inventory import (
    discover_all,
    build_day_inventory,
)
from hermes_summarization_calendar.recap_storage import get_ledger_root


# ---------------------------------------------------------------------------
# Unit tests for resolve_hermes_root
# ---------------------------------------------------------------------------


class TestResolveHermesRoot:
    def test_none_returns_none(self):
        assert resolve_hermes_root(None) is None

    def test_empty_string_returns_none(self):
        assert resolve_hermes_root("") is None

    def test_plain_root_unchanged(self):
        result = resolve_hermes_root("/home/user/.hermes")
        assert result == Path("/home/user/.hermes")

    def test_profile_scoped_returns_grandparent(self):
        result = resolve_hermes_root("/root/profiles/work")
        assert result == Path("/root")

    def test_profiles_dir_itself_unchanged(self):
        result = resolve_hermes_root("/root/profiles")
        assert result == Path("/root/profiles")

    def test_trailing_slash(self):
        result = resolve_hermes_root("/root/profiles/work/")
        assert result == Path("/root")

    def test_tilde_expansion(self, monkeypatch):
        monkeypatch.setenv("HOME", "/fake-home")
        result = resolve_hermes_root("~/.hermes")
        assert result == Path("/fake-home/.hermes")

    def test_tilde_profile_scoped(self, monkeypatch):
        monkeypatch.setenv("HOME", "/fake-home")
        result = resolve_hermes_root("~/.hermes/profiles/work")
        assert result == Path("/fake-home/.hermes")

    def test_grandparent_contains_word_profiles(self):
        result = resolve_hermes_root("/x/myprofiles/p")
        assert result == Path("/x/myprofiles/p")


# ---------------------------------------------------------------------------
# Integration: discover_all and build_day_inventory with profile-scoped env
# ---------------------------------------------------------------------------


def _create_state_db_with_sessions(db_path: Path, session_ids: list[str]) -> None:
    """Create a state.db with the live schema and insert given session ids."""
    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL PRIMARY KEY);
        INSERT OR IGNORE INTO schema_version VALUES (1);

        CREATE TABLE IF NOT EXISTS sessions (
            id TEXT PRIMARY KEY,
            source TEXT NOT NULL,
            user_id TEXT,
            model TEXT,
            model_config TEXT,
            system_prompt TEXT,
            parent_session_id TEXT,
            started_at REAL NOT NULL,
            ended_at REAL,
            end_reason TEXT,
            message_count INTEGER DEFAULT 0,
            tool_call_count INTEGER DEFAULT 0,
            input_tokens INTEGER DEFAULT 0,
            output_tokens INTEGER DEFAULT 0,
            cache_read_tokens INTEGER DEFAULT 0,
            cache_write_tokens INTEGER DEFAULT 0,
            reasoning_tokens INTEGER DEFAULT 0,
            billing_provider TEXT,
            billing_base_url TEXT,
            billing_mode TEXT,
            estimated_cost_usd REAL,
            actual_cost_usd REAL,
            cost_status TEXT,
            cost_source TEXT,
            pricing_version TEXT,
            title TEXT,
            api_call_count INTEGER DEFAULT 0,
            handoff_state TEXT,
            handoff_platform TEXT,
            handoff_error TEXT,
            cwd TEXT,
            rewind_count INTEGER DEFAULT 0,
            archived INTEGER DEFAULT 0,
            git_branch TEXT,
            git_repo_root TEXT,
            session_key TEXT,
            chat_id TEXT,
            chat_type TEXT,
            thread_id TEXT,
            compression_failure_cooldown_until REAL,
            compression_failure_error TEXT,
            display_name TEXT,
            origin_json TEXT,
            expiry_finalized INTEGER DEFAULT 0,
            compression_fallback_streak INTEGER DEFAULT 0,
            profile_name TEXT,
            compression_ineffective_count INTEGER DEFAULT 0,
            pinned INTEGER DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL REFERENCES sessions(id),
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
            reasoning_details TEXT,
            codex_reasoning_items TEXT,
            codex_message_items TEXT,
            active INTEGER NOT NULL DEFAULT 1,
            compacted INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS state_meta (key TEXT PRIMARY KEY, value TEXT);
    """)
    for sid in session_ids:
        conn.execute(
            """INSERT INTO sessions (id, source, model, title, started_at, ended_at,
               profile_name, message_count, tool_call_count)
               VALUES (?, 'cli', 'test/model', ?, ?, ?, 'default', 1, 0)""",
            (sid, f"Session {sid}", 1772960400.0, 1772970000.0),
        )
        conn.execute(
            "INSERT INTO messages (session_id, role, content, timestamp, active) VALUES (?, 'user', ?, ?, 1)",
            (sid, f"msg for {sid}", 1772960400.0),
        )
    conn.commit()
    conn.close()


@pytest.fixture
def hermes_root(tmp_path: Path) -> Path:
    """Build a temp root with default state.db (1 session) and profiles/work/state.db (2 sessions)."""
    root = tmp_path / "hermes-root"
    root.mkdir()

    default_session = "20260308_default_001"
    _create_state_db_with_sessions(root / "state.db", [default_session])

    work_dir = root / "profiles" / "work"
    work_dir.mkdir(parents=True)
    work_sessions = ["20260308_work_001", "20260308_work_002"]
    _create_state_db_with_sessions(work_dir / "state.db", work_sessions)

    return root


class TestDiscoverAllProfileScope:
    def test_identical_labels_root_env(self, hermes_root: Path, monkeypatch):
        monkeypatch.setenv("HERMES_HOME", str(hermes_root))
        monkeypatch.delenv("LEDGER_ROOT", raising=False)
        profiles, _ = discover_all()
        labels = sorted(p.label for p in profiles)
        assert labels == ["default", "work"]

    def test_identical_labels_profile_scoped_env(self, hermes_root: Path, monkeypatch):
        monkeypatch.setenv("HERMES_HOME", str(hermes_root / "profiles" / "work"))
        monkeypatch.delenv("LEDGER_ROOT", raising=False)
        profiles, _ = discover_all()
        labels = sorted(p.label for p in profiles)
        assert labels == ["default", "work"]

    def test_both_envs_return_same_labels(self, hermes_root: Path, monkeypatch):
        monkeypatch.delenv("LEDGER_ROOT", raising=False)

        monkeypatch.setenv("HERMES_HOME", str(hermes_root))
        profiles_root, _ = discover_all()
        labels_root = sorted(p.label for p in profiles_root)

        monkeypatch.setenv("HERMES_HOME", str(hermes_root / "profiles" / "work"))
        profiles_scoped, _ = discover_all()
        labels_scoped = sorted(p.label for p in profiles_scoped)

        assert labels_root == labels_scoped

    def test_build_day_inventory_same_sessions_both_envs(self, hermes_root: Path, monkeypatch):
        monkeypatch.delenv("LEDGER_ROOT", raising=False)
        date_str = "2026-03-08"

        monkeypatch.setenv("HERMES_HOME", str(hermes_root))
        profiles_root, cron_root = discover_all()
        inv_root = build_day_inventory(date_str, profiles_root, cron_root)
        ids_root = sorted(s.session_id for s in inv_root.sessions)

        monkeypatch.setenv("HERMES_HOME", str(hermes_root / "profiles" / "work"))
        profiles_scoped, cron_scoped = discover_all()
        inv_scoped = build_day_inventory(date_str, profiles_scoped, cron_scoped)
        ids_scoped = sorted(s.session_id for s in inv_scoped.sessions)

        assert ids_root == ids_scoped
        assert len(ids_root) == 3


# ---------------------------------------------------------------------------
# Integration: ledger root normalisation
# ---------------------------------------------------------------------------


class TestLedgerRootProfileScope:
    def test_ledger_root_under_root_when_profile_scoped(self, hermes_root: Path, monkeypatch):
        monkeypatch.setenv("HERMES_HOME", str(hermes_root / "profiles" / "work"))
        monkeypatch.delenv("LEDGER_ROOT", raising=False)
        result = get_ledger_root()
        expected = (hermes_root / "summarization-calendar").resolve()
        assert result == expected
        assert "profiles" not in str(result)

    def test_ledger_root_under_root_when_plain(self, hermes_root: Path, monkeypatch):
        monkeypatch.setenv("HERMES_HOME", str(hermes_root))
        monkeypatch.delenv("LEDGER_ROOT", raising=False)
        result = get_ledger_root()
        expected = (hermes_root / "summarization-calendar").resolve()
        assert result == expected

    def test_ledger_root_env_override_wins(self, hermes_root: Path, monkeypatch, tmp_path: Path):
        custom = tmp_path / "custom-ledger"
        monkeypatch.setenv("HERMES_HOME", str(hermes_root / "profiles" / "work"))
        monkeypatch.setenv("LEDGER_ROOT", str(custom))
        result = get_ledger_root()
        assert result == custom.resolve()
