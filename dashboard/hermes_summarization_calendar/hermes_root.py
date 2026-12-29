"""Resolve the ACTIVE Hermes profile home, its label, and the Hermes ROOT.

The desktop app scopes a request to a profile by setting
``HERMES_HOME=<root>/profiles/<name>`` (the default profile runs with the
plain ``<root>``).  By default inventory, cron reads, and the summary ledger
operate only on that **active profile** — the directory ``HERMES_HOME``
points at — so one profile's Calendar never silently sees another profile's
sessions, cron runs, or ledger.

Cross-profile viewing is an explicit opt-in: the Hermes ROOT (the directory
that holds ``profiles/``) and each sibling profile are resolved separately
via :func:`resolve_hermes_root`, and only enumerated when a caller explicitly
selects them.

Pure string/path logic only: no filesystem access, no ``resolve()``, no
external imports.  Every helper is safe to call per request so the active
profile is always read from the current environment rather than a value
captured at import time.
"""

from __future__ import annotations

from pathlib import Path


def resolve_active_profile_home(raw: str | None) -> Path | None:
    """Return the ACTIVE profile's home directory derived from *raw*.

    * ``None`` / empty string → ``None`` (caller falls back to ``~/.hermes``)
    * ``<root>/profiles/<name>`` → that profile directory, unchanged
    * Everything else → returned unchanged (after ``expanduser``)

    Unlike the retired root-normalisation, the profile segment is preserved:
    this IS the directory whose ``state.db``, ``cron/`` and ledger we use.
    """
    if not raw:
        return None
    return Path(raw).expanduser()


def active_profile_label(raw: str | Path | None) -> str:
    """Return the canonical label of the ACTIVE profile at *raw*.

    * ``<root>/profiles/<name>`` → ``<name>``
    * ``None`` / empty / anything else → ``"default"``
    """
    if raw is None or (isinstance(raw, str) and not raw):
        return "default"
    path = raw if isinstance(raw, Path) else Path(raw).expanduser()
    if path.parent.name == "profiles":
        return path.name
    return "default"


def resolve_hermes_root(active_home: str | Path | None) -> Path | None:
    """Return the Hermes ROOT that owns *active_home* (opt-in enumeration).

    Used only when cross-profile viewing is explicitly requested.

    * ``None`` / empty string → ``None``
    * ``<root>/profiles/<name>`` → ``<root>`` (strip the profile segment)
    * Everything else → returned unchanged (after ``expanduser``); the
      default profile's home *is* the root.
    """
    if not active_home:
        return None
    path = (
        active_home
        if isinstance(active_home, Path)
        else Path(active_home).expanduser()
    )
    if path.parent.name == "profiles":
        return path.parent.parent
    return path
