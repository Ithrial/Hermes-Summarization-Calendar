"""Chain resolution and identity helpers for aggregate (Super Session) summaries.

Resolves parent/child session chains within a single profile database,
computes per-member active dates in America/Chicago, provides deterministic
canonical ordering, and derives a stable path-safe aggregate identifier that
depends only on the ordered member identities (never on titles).
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .dates import CHICAGO
from .inventory import open_readonly

_MAX_CHAIN_MEMBERS = 200
_FULL_WINDOW_START = 0.0
_FULL_WINDOW_END = 4102444800.0  # 2100-01-01T00:00:00Z


class ChainLimitExceeded(ValueError):
    """Raised when chain expansion exceeds the maximum allowed member count."""


def expand_chain(db_path: Path, seed_session_ids: list[str]) -> list[str]:
    """Expand a set of seed session IDs to the full parent/child chain.

    Walks ``parent_session_id`` upward from every seed to the root, then
    downward to every reachable descendant. Cycle-safe and bounded at
    ``_MAX_CHAIN_MEMBERS`` (fails closed beyond). Operates on one database
    file only (same profile).

    Parameters
    ----------
    db_path:
        Path to the profile's ``state.db``.
    seed_session_ids:
        One or more session IDs that anchor the expansion.

    Returns
    -------
    Sorted list of unique session IDs comprising the full chain.

    Raises
    ------
    ChainLimitExceeded
        If the expanded chain exceeds 200 members.
    """
    conn = open_readonly(db_path)
    try:
        members: set[str] = set()

        for sid in seed_session_ids:
            current: str | None = sid
            visited: set[str] = set()
            while current is not None:
                if current in visited or current in members:
                    break
                visited.add(current)
                members.add(current)
                if len(members) > _MAX_CHAIN_MEMBERS:
                    raise ChainLimitExceeded(
                        f"Chain expansion exceeded {_MAX_CHAIN_MEMBERS} members"
                    )
                row = conn.execute(
                    "SELECT parent_session_id FROM sessions WHERE id = ?",
                    (current,),
                ).fetchone()
                if row is None:
                    break
                current = row["parent_session_id"]

        queue = list(members)
        while queue:
            parent_id = queue.pop(0)
            children = conn.execute(
                "SELECT id FROM sessions WHERE parent_session_id = ?",
                (parent_id,),
            ).fetchall()
            for child in children:
                cid = child["id"]
                if cid not in members:
                    members.add(cid)
                    if len(members) > _MAX_CHAIN_MEMBERS:
                        raise ChainLimitExceeded(
                            f"Chain expansion exceeded {_MAX_CHAIN_MEMBERS} members"
                        )
                    queue.append(cid)

        return sorted(members)
    finally:
        conn.close()


def member_active_dates(db_path: Path, session_id: str) -> list[str]:
    """Return sorted America/Chicago calendar dates with active messages.

    Queries only ``timestamp`` (never content) to determine on which Chicago
    dates the session had user/assistant/tool messages with ``active=1``.

    Parameters
    ----------
    db_path:
        Path to the profile's ``state.db``.
    session_id:
        The session to check.

    Returns
    -------
    Sorted list of ``YYYY-MM-DD`` strings.
    """
    conn = open_readonly(db_path)
    try:
        rows = conn.execute(
            "SELECT timestamp FROM messages "
            "WHERE session_id = ? AND active = 1 "
            "AND role IN ('user', 'assistant', 'tool')",
            (session_id,),
        ).fetchall()
        dates: set[str] = set()
        for row in rows:
            ts = row["timestamp"]
            if ts is None:
                continue
            dt = datetime.fromtimestamp(float(ts), tz=timezone.utc).astimezone(CHICAGO)
            dates.add(dt.strftime("%Y-%m-%d"))
        return sorted(dates)
    finally:
        conn.close()


def canonical_order(members: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Sort members deterministically by ``started_at`` then ``session_id``.

    Parameters
    ----------
    members:
        List of member dicts with at least ``started_at`` (float) and
        ``session_id`` (str) keys.

    Returns
    -------
    New list sorted by (started_at, session_id).
    """
    return sorted(members, key=lambda m: (m.get("started_at", 0.0), m.get("session_id", "")))


def aggregate_id(ordered_member_identities: list[tuple[str, str]]) -> str:
    """Derive a deterministic path-safe aggregate identifier.

    The identifier depends ONLY on the ordered (profile, session_id) pairs.
    Titles, dates, and other metadata never affect it.

    Parameters
    ----------
    ordered_member_identities:
        List of (profile, session_id) tuples in canonical order.

    Returns
    -------
    32-character lowercase hex string (SHA-256 prefix).
    """
    blob = "\x00".join(
        f"{profile}\x01{session_id}"
        for profile, session_id in ordered_member_identities
    )
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:32]


def combined_fingerprint(per_member_fingerprints: list[str]) -> str:
    """Compute a deterministic combined fingerprint from ordered member fingerprints.

    Parameters
    ----------
    per_member_fingerprints:
        Ordered list of per-member ``source_fingerprint`` strings.

    Returns
    -------
    ``sha256:<hex>`` string.
    """
    blob = "\n".join(per_member_fingerprints)
    return "sha256:" + hashlib.sha256(blob.encode("utf-8")).hexdigest()
