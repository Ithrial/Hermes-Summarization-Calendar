"""Immutable storage for aggregate (Super Session) summaries.

Keyed by aggregate_id only (NOT by date). Lives under the same ledger root
as session summaries (``get_ledger_root()``) in sibling directories
``aggregate-summaries/<id>/`` and ``aggregate-versions/<id>/``.

Same guarantees as session_storage: atomic writes, current pointer, immutable
versions, path-safe ids, file-lock serialization, and rejection of raw
transcript shapes.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .recap_storage import (
    _atomic_write_json,
    _atomic_write_text,
    _version_timestamp,
    get_ledger_root,
    validate_version_id,
)
from .session_storage import (
    _artifact_lock,
    _ensure_private_dir,
    _install_strict_current_pointer,
    _is_safe_existing_dir_chain,
    _reject_raw_transcript_shapes,
)

_AGGREGATE_ID_RE = re.compile(r"^[0-9a-f]{32}$")


def validate_aggregate_id(aggregate_id: str) -> str:
    """Validate and return a path-safe aggregate identifier.

    Raises
    ------
    ValueError
        If the id is not a 32-character lowercase hex string.
    """
    if not isinstance(aggregate_id, str) or not _AGGREGATE_ID_RE.fullmatch(aggregate_id):
        raise ValueError(
            "aggregate_id must be a 32-character lowercase hex string"
        )
    return aggregate_id


def _paths(root: Path, aggregate_id: str) -> tuple[Path, Path]:
    validate_aggregate_id(aggregate_id)
    return (
        root / "aggregate-summaries" / aggregate_id,
        root / "aggregate-versions" / aggregate_id,
    )


def _new_version_id() -> str:
    return _version_timestamp()


def _expected_meta(aggregate_id: str) -> dict[str, str]:
    return {"artifact_kind": "aggregate-summary", "aggregate_id": aggregate_id}


def _read_complete(
    directory: Path,
    expected: dict[str, str],
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    if directory.is_symlink() or not directory.is_dir():
        return None, None
    try:
        for filename in ("meta.json", "raw.json", "summary.md"):
            path = directory / filename
            if path.is_symlink() or not path.is_file():
                return None, None
        meta = json.loads((directory / "meta.json").read_text(encoding="utf-8"))
        raw = json.loads((directory / "raw.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError):
        return None, None
    if not isinstance(meta, dict) or not isinstance(raw, dict):
        return None, None
    if any(meta.get(field) != value for field, value in expected.items()):
        return None, None
    if not validate_version_id(str(meta.get("version_id", ""))):
        return None, None
    try:
        _reject_raw_transcript_shapes(raw)
    except ValueError:
        return None, None
    return raw, meta


def _resolve_current(root: Path, aggregate_id: str) -> Path | None:
    current, version_parent = _paths(root, aggregate_id)
    if not _is_safe_existing_dir_chain(root, current.parent):
        return None
    if not _is_safe_existing_dir_chain(root, version_parent):
        return None
    if not current.is_symlink():
        return None
    try:
        target = current.resolve(strict=True)
        expected_parent = version_parent.resolve(strict=True)
        target.relative_to(expected_parent)
    except (OSError, RuntimeError, ValueError):
        return None
    if target.parent != expected_parent or not target.is_dir() or target.is_symlink():
        return None
    return target


def _render_markdown(data: dict[str, Any], meta: dict[str, Any]) -> str:
    members = meta.get("members", [])
    member_lines = "\n".join(
        f"  - {m.get('title', m.get('session_id', ''))} ({m.get('profile', '')})"
        for m in members
    )
    lines = [
        f"# Super Session: {meta.get('title', '')}",
        "",
        f"- Aggregate ID: {meta.get('aggregate_id', '')}",
        f"- Generated: {meta.get('generated_at', '')}",
        f"- Members: {len(members)}",
        f"- Model: {meta.get('model', '')}",
        f"- Version: {meta.get('version_id', '')}",
        "",
        member_lines,
        "",
        str(data.get("summary", "")).strip(),
    ]
    key_points = data.get("key_points")
    if isinstance(key_points, list) and key_points:
        lines.extend(["", "## Key points", ""])
        lines.extend(
            f"- {str(point).strip()}"
            for point in key_points
            if str(point).strip()
        )
    return "\n".join(lines).rstrip() + "\n"


def dissolve(aggregate_id: str, ledger_root: Path | None = None) -> None:
    """Mark an aggregate as dissolved (tombstone). Versions are preserved."""
    root = ledger_root or get_ledger_root()
    validate_aggregate_id(aggregate_id)
    current, _ = _paths(root, aggregate_id)
    _ensure_private_dir(root, current.parent)
    marker = current / ".dissolved"
    with _artifact_lock(root, "aggregate-summary", aggregate_id):
        _atomic_write_text(
            marker,
            datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        )


def is_dissolved(aggregate_id: str, ledger_root: Path | None = None) -> bool:
    """Return True if the aggregate has been dissolved."""
    root = ledger_root or get_ledger_root()
    validate_aggregate_id(aggregate_id)
    current, _ = _paths(root, aggregate_id)
    return (current / ".dissolved").is_file()


def undissolve(aggregate_id: str, ledger_root: Path | None = None) -> bool:
    """Remove the dissolved tombstone, reviving the aggregate.

    Returns True if a tombstone was removed; False if none existed (idempotent).
    Validates the aggregate id. Uses the same artifact lock as ``dissolve``.
    """
    root = ledger_root or get_ledger_root()
    validate_aggregate_id(aggregate_id)
    current, _ = _paths(root, aggregate_id)
    marker = current / ".dissolved"
    with _artifact_lock(root, "aggregate-summary", aggregate_id):
        if marker.is_file():
            marker.unlink()
            return True
    return False


def save_aggregate_summary(
    aggregate_id: str,
    title: str,
    members: list[dict[str, Any]],
    data: dict[str, Any],
    source_fingerprint: str,
    *,
    per_member_fingerprints: list[str] | None = None,
    include_chain: bool = True,
    generated_at: str | None = None,
    model_profile: str = "auxiliary.compression",
    model: str = "",
    segment_count: int = 1,
    snapshot_at: str | None = None,
    ledger_root: Path | None = None,
) -> dict[str, Any]:
    """Atomically save a new aggregate summary version.

    Returns the version meta dict (including ``version_id``).

    Raises
    ------
    ValueError
        On invalid inputs or raw transcript shapes in data.
    OSError
        On unsafe paths or write failures.
    """
    validate_aggregate_id(aggregate_id)
    if not isinstance(data, dict):
        raise ValueError("summary data must be an object")
    _reject_raw_transcript_shapes(data)
    if not isinstance(source_fingerprint, str) or not source_fingerprint:
        raise ValueError("source_fingerprint must be non-empty")
    if not isinstance(members, list) or not members:
        raise ValueError("members must be a non-empty list")

    root = ledger_root or get_ledger_root()
    current, version_parent = _paths(root, aggregate_id)
    _ensure_private_dir(root, current.parent)
    _ensure_private_dir(root, version_parent)

    if generated_at is None:
        generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    with _artifact_lock(root, "aggregate-summary", aggregate_id):
        version_id = _new_version_id()
        if not validate_version_id(version_id):
            raise ValueError("generated unsafe version ID")
        version_dir = version_parent / version_id
        version_dir.mkdir(mode=0o700, exist_ok=False)
        try:
            version_dir.chmod(0o700)
        except OSError:
            pass

        meta: dict[str, Any] = {
            "artifact_kind": "aggregate-summary",
            "aggregate_id": aggregate_id,
            "title": title,
            "members": members,
            "per_member_fingerprints": per_member_fingerprints or [],
            "source_fingerprint": source_fingerprint,
            "include_chain": include_chain,
            "model_profile": model_profile,
            "model": model,
            "segment_count": segment_count,
            "generated_at": generated_at,
            "version_id": version_id,
        }
        if snapshot_at is not None:
            meta["snapshot_at"] = snapshot_at

        try:
            _atomic_write_json(version_dir / "meta.json", meta)
            _atomic_write_json(version_dir / "raw.json", data)
            _atomic_write_text(version_dir / "summary.md", _render_markdown(data, meta))
        except BaseException:
            shutil.rmtree(version_dir, ignore_errors=True)
            raise

        relative_target = os.path.relpath(version_dir, current.parent)
        temporary = current.with_name(
            f".{current.name}.tmp-link-{version_id}-{os.getpid()}-{secrets.token_hex(4)}"
        )
        try:
            os.symlink(relative_target, temporary)
            _install_strict_current_pointer(current, temporary)
        except BaseException:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass
            raise

    return meta


def load_aggregate_summary(
    aggregate_id: str,
    ledger_root: Path | None = None,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Load the current aggregate summary. Returns ``(data, meta)`` or ``(None, None)``."""
    root = ledger_root or get_ledger_root()
    validate_aggregate_id(aggregate_id)
    directory = _resolve_current(root, aggregate_id)
    if directory is None:
        return None, None
    return _read_complete(directory, _expected_meta(aggregate_id))


def list_aggregate_versions(
    aggregate_id: str,
    ledger_root: Path | None = None,
) -> list[dict[str, Any]]:
    """List all immutable versions for an aggregate (newest first)."""
    root = ledger_root or get_ledger_root()
    validate_aggregate_id(aggregate_id)
    _, version_parent = _paths(root, aggregate_id)
    if not _is_safe_existing_dir_chain(root, version_parent):
        return []
    expected = _expected_meta(aggregate_id)
    versions: list[dict[str, Any]] = []
    for directory in sorted(version_parent.iterdir(), reverse=True):
        if not validate_version_id(directory.name):
            continue
        _, meta = _read_complete(directory, expected)
        if meta is not None and meta.get("version_id") == directory.name:
            versions.append(meta)
    return versions


def rollback_aggregate_summary(
    aggregate_id: str,
    version_id: str,
    ledger_root: Path | None = None,
) -> dict[str, Any] | None:
    """Repoint current to a previously saved immutable version."""
    root = ledger_root or get_ledger_root()
    validate_aggregate_id(aggregate_id)
    if not validate_version_id(version_id):
        return None
    current, version_parent = _paths(root, aggregate_id)
    if not _is_safe_existing_dir_chain(root, version_parent):
        return None
    source = version_parent / version_id
    expected = _expected_meta(aggregate_id)
    _, meta = _read_complete(source, expected)
    if meta is None or meta.get("version_id") != version_id:
        return None

    _ensure_private_dir(root, current.parent)
    with _artifact_lock(root, "aggregate-summary", aggregate_id):
        relative_target = os.path.relpath(source, current.parent)
        temporary = current.with_name(
            f".{current.name}.tmp-rollback-{version_id}-{os.getpid()}-{secrets.token_hex(4)}"
        )
        try:
            os.symlink(relative_target, temporary)
            _install_strict_current_pointer(current, temporary)
        except BaseException:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass
            raise
    return meta


def check_staleness(
    aggregate_id: str,
    current_member_fingerprints: list[str],
    current_chain_ids: list[str],
    stored_member_ids: list[str],
    ledger_root: Path | None = None,
) -> dict[str, Any]:
    """Check if the stored aggregate is stale.

    Returns ``{"stale": bool, "reason": str | None}`` with reason in
    ``member_changed | member_missing | chain_changed | None``.

    Parameters
    ----------
    aggregate_id:
        The aggregate to check.
    current_member_fingerprints:
        Current per-member source fingerprints in canonical order.
    current_chain_ids:
        Currently expanded chain session_ids (sorted).
    stored_member_ids:
        Session IDs from the stored meta members list (sorted).
    """
    root = ledger_root or get_ledger_root()
    validate_aggregate_id(aggregate_id)
    _, meta = load_aggregate_summary(aggregate_id, root)
    if meta is None:
        return {"stale": False, "reason": None}

    stored_fingerprints = meta.get("per_member_fingerprints", [])
    stored_ids = sorted(
        m.get("session_id", "") for m in meta.get("members", [])
    )

    if sorted(current_chain_ids) != stored_ids:
        return {"stale": True, "reason": "chain_changed"}

    for sid in stored_ids:
        if sid not in current_chain_ids:
            return {"stale": True, "reason": "member_missing"}

    if stored_fingerprints and stored_fingerprints != current_member_fingerprints:
        return {"stale": True, "reason": "member_changed"}

    return {"stale": False, "reason": None}


def list_all_aggregate_ids(ledger_root: Path | None = None) -> list[str]:
    """Return all aggregate_ids that have a versions directory."""
    root = ledger_root or get_ledger_root()
    versions_dir = root / "aggregate-versions"
    if versions_dir.is_symlink() or not versions_dir.is_dir():
        return []
    ids: list[str] = []
    for entry in versions_dir.iterdir():
        if entry.is_dir() and not entry.is_symlink():
            if _AGGREGATE_ID_RE.fullmatch(entry.name):
                ids.append(entry.name)
    return sorted(ids)
