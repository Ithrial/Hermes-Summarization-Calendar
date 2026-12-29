"""Tests for ACTIVE-profile scoping of discovery, inventory, and the ledger.

Teknium review fix: when the desktop app scopes a request to a profile
(``HERMES_HOME=<root>/profiles/<name>``), inventory/profile discovery, cron
reads, and the summary ledger must use ONLY that active profile.  Enumerating
every profile — the previous behaviour — is now an explicit cross-profile
opt-in with selected profiles.
"""

from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "dashboard"))

import pytest

from hermes_summarization_calendar.hermes_root import (
    active_profile_label,
    resolve_active_profile_home,
    resolve_hermes_root,
)
from hermes_summarization_calendar.inventory import (
    discover_all,
    discover_cron_roots,
    discover_profiles,
    discover_selected,
    build_day_inventory,
)
from hermes_summarization_calendar.recap_storage import get_ledger_root


# ---------------------------------------------------------------------------
# Unit tests: resolve_active_profile_home
# ---------------------------------------------------------------------------


class TestResolveActiveProfileHome:
    def test_none_returns_none(self):
        assert resolve_active_profile_home(None) is None

    def test_empty_string_returns_none(self):
        assert resolve_active_profile_home("") is None

    def test_plain_root_unchanged(self):
        assert resolve_active_profile_home("/home/user/.hermes") == Path(
            "/home/user/.hermes"
        )

    def test_profile_scoped_is_preserved(self):
        # No stripping: the profile directory IS the active home.
        result = resolve_active_profile_home("/root/profiles/work")
        assert result == Path("/root/profiles/work")

    def test_tilde_expansion(self, monkeypatch):
        monkeypatch.setenv("HOME", "/fake-home")
        assert resolve_active_profile_home("~/.hermes") == Path("/fake-home/.hermes")

    def test_tilde_profile_scoped_preserved(self, monkeypatch):
        monkeypatch.setenv("HOME", "/fake-home")
        result = resolve_active_profile_home("~/.hermes/profiles/work")
        assert result == Path("/fake-home/.hermes/profiles/work")


# ---------------------------------------------------------------------------
# Unit tests: active_profile_label
# ---------------------------------------------------------------------------


class TestActiveProfileLabel:
    def test_none_is_default(self):
        assert active_profile_label(None) == "default"

    def test_empty_is_default(self):
        assert active_profile_label("") == "default"

    def test_plain_root_is_default(self):
        assert active_profile_label("/root/.hermes") == "default"

    def test_profiles_dir_itself_is_default(self):
        assert active_profile_label("/root/profiles") == "default"

    def test_named_profile(self):
        assert active_profile_label("/root/profiles/work") == "work"

    def test_path_input_named(self):
        assert active_profile_label(Path("/root/profiles/work")) == "work"

    def test_path_input_default(self):
        assert active_profile_label(Path("/root/.hermes")) == "default"


# ---------------------------------------------------------------------------
# Unit tests: resolve_hermes_root (cross-profile enumeration only)
# ---------------------------------------------------------------------------


class TestResolveHermesRoot:
    def test_none_returns_none(self):
        assert resolve_hermes_root(None) is None

    def test_empty_returns_none(self):
        assert resolve_hermes_root("") is None

    def test_plain_root_unchanged(self):
        assert resolve_hermes_root("/home/user/.hermes") == Path("/home/user/.hermes")

    def test_profile_scoped_returns_grandparent(self):
        assert resolve_hermes_root("/root/profiles/work") == Path("/root")

    def test_profiles_dir_itself_unchanged(self):
        assert resolve_hermes_root("/root/profiles") == Path("/root/profiles")

    def test_trailing_slash(self):
        assert resolve_hermes_root("/root/profiles/work/") == Path("/root")

    def test_path_input_profile_scoped(self):
        assert resolve_hermes_root(Path("/root/profiles/work")) == Path("/root")

    def test_grandparent_contains_word_profiles(self):
        # Only an exact "profiles" parent segment is stripped.
        assert resolve_hermes_root("/x/myprofiles/p") == Path("/x/myprofiles/p")


# ---------------------------------------------------------------------------
# Fixtures: temp Hermes home with default + one named profile + cron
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


def _create_cron_root(cron_dir: Path, execution_id: str) -> None:
    """Create a cron root with a single 2026-03-08 (Chicago) execution."""
    cron_dir.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(cron_dir / "executions.db"))
    conn.execute("""
        CREATE TABLE executions (
            id TEXT PRIMARY KEY,
            job_id TEXT NOT NULL,
            source TEXT NOT NULL,
            process_id TEXT NOT NULL,
            pid INTEGER NOT NULL,
            status TEXT NOT NULL,
            claimed_at TEXT NOT NULL,
            started_at TEXT,
            finished_at TEXT,
            error TEXT
        )
    """)
    conn.execute(
        """INSERT INTO executions (id, job_id, source, process_id, pid, status,
           claimed_at, started_at, finished_at, error)
           VALUES (?, ?, 'builtin', 'proc', 1, 'completed',
           '2026-03-08T09:00:00.000000-06:00', NULL, NULL, NULL)""",
        (execution_id, f"job-{execution_id}"),
    )
    conn.commit()
    conn.close()
    (cron_dir / "jobs.json").write_text(
        json.dumps({"jobs": [{"id": f"job-{execution_id}", "name": "Job"}]})
    )


@pytest.fixture
def hermes_root(tmp_path: Path) -> Path:
    """Root with default state.db (1 session) + profiles/work/state.db (2)."""
    root = tmp_path / "hermes-root"
    root.mkdir()

    _create_state_db_with_sessions(root / "state.db", ["20260308_default_001"])
    _create_cron_root(root / "cron", "exec_default")

    work_dir = root / "profiles" / "work"
    work_dir.mkdir(parents=True)
    _create_state_db_with_sessions(
        work_dir / "state.db", ["20260308_work_001", "20260308_work_002"]
    )
    _create_cron_root(work_dir / "cron", "exec_work")

    return root


DATE = "2026-03-08"


# ---------------------------------------------------------------------------
# Default discovery: ACTIVE profile only
# ---------------------------------------------------------------------------


class TestDiscoverProfilesActiveScope:
    def test_plain_root_env_sees_only_default(self, hermes_root: Path, monkeypatch):
        monkeypatch.setenv("HERMES_HOME", str(hermes_root))
        monkeypatch.delenv("LEDGER_ROOT", raising=False)
        profiles, _ = discover_all()
        assert sorted(p.label for p in profiles) == ["default"]

    def test_profile_scoped_env_sees_only_named(self, hermes_root: Path, monkeypatch):
        monkeypatch.setenv("HERMES_HOME", str(hermes_root / "profiles" / "work"))
        monkeypatch.delenv("LEDGER_ROOT", raising=False)
        profiles, _ = discover_all()
        assert sorted(p.label for p in profiles) == ["work"]

    def test_default_discovery_no_sibling_leak(
        self, hermes_root: Path, monkeypatch
    ):
        """The named profile must NOT appear when the default profile is active."""
        monkeypatch.setenv("HERMES_HOME", str(hermes_root))
        labels = [p.label for p in discover_profiles()]
        assert "work" not in labels


class TestDiscoverCronActiveScope:
    def test_plain_root_env_default_cron_only(self, hermes_root: Path, monkeypatch):
        monkeypatch.setenv("HERMES_HOME", str(hermes_root))
        _, cron_roots = discover_all()
        assert sorted(cr.label for cr in cron_roots) == ["default"]

    def test_profile_scoped_env_named_cron_only(
        self, hermes_root: Path, monkeypatch
    ):
        monkeypatch.setenv("HERMES_HOME", str(hermes_root / "profiles" / "work"))
        _, cron_roots = discover_all()
        assert sorted(cr.label for cr in cron_roots) == ["work"]


class TestBuildDayInventoryScope:
    def test_plain_root_env_default_sessions_only(
        self, hermes_root: Path, monkeypatch
    ):
        monkeypatch.setenv("HERMES_HOME", str(hermes_root))
        profiles, cron_roots = discover_all()
        inv = build_day_inventory(DATE, profiles, cron_roots)
        assert sorted(s.session_id for s in inv.sessions) == ["20260308_default_001"]

    def test_profile_scoped_env_named_sessions_only(
        self, hermes_root: Path, monkeypatch
    ):
        monkeypatch.setenv("HERMES_HOME", str(hermes_root / "profiles" / "work"))
        profiles, cron_roots = discover_all()
        inv = build_day_inventory(DATE, profiles, cron_roots)
        assert sorted(s.session_id for s in inv.sessions) == [
            "20260308_work_001",
            "20260308_work_002",
        ]


# ---------------------------------------------------------------------------
# Explicit cross-profile opt-in with selected profiles
# ---------------------------------------------------------------------------


class TestCrossProfileOptIn:
    def test_select_sibling_from_default(self, hermes_root: Path, monkeypatch):
        monkeypatch.setenv("HERMES_HOME", str(hermes_root))
        profiles, cron_roots = discover_all(selected=["work"])
        assert sorted(p.label for p in profiles) == ["default", "work"]
        assert sorted(cr.label for cr in cron_roots) == ["default", "work"]

    def test_active_profile_always_included(self, hermes_root: Path, monkeypatch):
        monkeypatch.setenv("HERMES_HOME", str(hermes_root))
        # Selecting only work still includes the active default profile.
        profiles, _ = discover_all(selected=["work"])
        labels = {p.label for p in profiles}
        assert "default" in labels
        assert "work" in labels

    def test_select_default_from_named_profile(self, hermes_root: Path, monkeypatch):
        monkeypatch.setenv("HERMES_HOME", str(hermes_root / "profiles" / "work"))
        profiles, _ = discover_all(selected=["default"])
        assert sorted(p.label for p in profiles) == ["default", "work"]

    def test_opt_in_day_inventory_includes_both(
        self, hermes_root: Path, monkeypatch
    ):
        monkeypatch.setenv("HERMES_HOME", str(hermes_root))
        profiles, cron_roots = discover_all(selected=["work"])
        inv = build_day_inventory(DATE, profiles, cron_roots)
        assert sorted(s.session_id for s in inv.sessions) == [
            "20260308_default_001",
            "20260308_work_001",
            "20260308_work_002",
        ]

    def test_unknown_label_skipped(self, hermes_root: Path, monkeypatch):
        monkeypatch.setenv("HERMES_HOME", str(hermes_root))
        profiles, _ = discover_all(selected=["ghost"])
        # Only the active default profile survives; unknown label is dropped.
        assert [p.label for p in profiles] == ["default"]

    def test_traversal_label_rejected(self, hermes_root: Path, monkeypatch):
        monkeypatch.setenv("HERMES_HOME", str(hermes_root))
        profiles, _ = discover_all(selected=["../escape", ".."])
        assert [p.label for p in profiles] == ["default"]

    def test_discover_selected_includes_active_when_empty(
        self, hermes_root: Path, monkeypatch
    ):
        monkeypatch.setenv("HERMES_HOME", str(hermes_root / "profiles" / "work"))
        # Empty selection via discover_selected still yields the active profile.
        profiles, _ = discover_selected([], hermes_root / "profiles" / "work")
        assert [p.label for p in profiles] == ["work"]


# ---------------------------------------------------------------------------
# Ledger root: per ACTIVE profile, resolved per call
# ---------------------------------------------------------------------------


class TestLedgerRootProfileScope:
    def test_ledger_under_named_profile_home_when_scoped(
        self, hermes_root: Path, monkeypatch
    ):
        monkeypatch.setenv("HERMES_HOME", str(hermes_root / "profiles" / "work"))
        monkeypatch.delenv("LEDGER_ROOT", raising=False)
        result = get_ledger_root()
        expected = (hermes_root / "profiles" / "work" / "summarization-calendar").resolve()
        assert result == expected

    def test_ledger_under_root_when_plain(
        self, hermes_root: Path, monkeypatch
    ):
        monkeypatch.setenv("HERMES_HOME", str(hermes_root))
        monkeypatch.delenv("LEDGER_ROOT", raising=False)
        result = get_ledger_root()
        expected = (hermes_root / "summarization-calendar").resolve()
        assert result == expected

    def test_ledger_roots_are_isolated_between_profiles(
        self, hermes_root: Path, monkeypatch
    ):
        monkeypatch.delenv("LEDGER_ROOT", raising=False)
        monkeypatch.setenv("HERMES_HOME", str(hermes_root))
        default_ledger = get_ledger_root()
        monkeypatch.setenv("HERMES_HOME", str(hermes_root / "profiles" / "work"))
        work_ledger = get_ledger_root()
        assert default_ledger != work_ledger

    def test_ledger_root_env_override_wins(
        self, hermes_root: Path, monkeypatch, tmp_path: Path
    ):
        custom = tmp_path / "custom-ledger"
        monkeypatch.setenv("HERMES_HOME", str(hermes_root / "profiles" / "work"))
        monkeypatch.setenv("LEDGER_ROOT", str(custom))
        assert get_ledger_root() == custom.resolve()
