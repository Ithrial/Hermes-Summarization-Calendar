"""Normalise HERMES_HOME to the Hermes ROOT, not a profile-scoped path.

When the desktop app scopes a request to a profile it sets
``HERMES_HOME=<root>/profiles/<name>``.  Both profile discovery and the
summary ledger must always operate on the ROOT so they see every profile
and never write into a profile-scoped directory.
"""

from __future__ import annotations

from pathlib import Path


def resolve_hermes_root(raw: str | None) -> Path | None:
    """Return the Hermes ROOT derived from *raw*.

    * ``None`` / empty string → ``None``
    * ``<root>/profiles/<name>`` → ``<root>`` (strip the profile segment)
    * Everything else → returned unchanged (after ``expanduser``)

    Pure string/path logic only: no filesystem access, no ``resolve()``,
    no external imports.
    """
    if not raw:
        return None
    path = Path(raw).expanduser()
    if path.parent.name == "profiles":
        return path.parent.parent
    return path
