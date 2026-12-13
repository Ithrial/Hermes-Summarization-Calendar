"""Durable job state for aggregate (Super Session) generation.

Single-flight per aggregate_id: a second acquire while running returns None
(caller reports conflict). Stale-running recovery mirrors summary_jobs:
on process restart any ``running`` entry is marked ``failed``.

Persisted at ``<ledger_root>/running/aggregates/<aggregate_id>.json``.
"""

from __future__ import annotations

import json
import threading
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .concurrency import _sanitize_error
from .recap_storage import _atomic_write_json, get_ledger_root
from .session_storage import _ensure_private_dir

_MAX_ACTIVE = 4
_registry_lock = threading.Lock()
_active_jobs: set[str] = set()


@dataclass(frozen=True)
class AggregateJobStatus:
    kind: str
    aggregate_id: str
    status: str  # queued | running | completed | failed
    started_at: str | None = None
    finished_at: str | None = None
    error: str | None = None
    version_id: str | None = None
    title: str | None = None
    members: list[dict[str, Any]] | None = None
    include_chain: bool | None = None


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _root(ledger_root: Path | None) -> Path:
    return ledger_root or get_ledger_root()


def _status_path(aggregate_id: str, ledger_root: Path | None) -> Path:
    return _root(ledger_root) / "running" / "aggregates" / f"{aggregate_id}.json"


def _save(status: AggregateJobStatus, ledger_root: Path | None) -> None:
    path = _status_path(status.aggregate_id, ledger_root)
    root = _root(ledger_root)
    _ensure_private_dir(root, path.parent)
    _atomic_write_json(path, asdict(status))


def _load(aggregate_id: str, ledger_root: Path | None) -> AggregateJobStatus | None:
    path = _status_path(aggregate_id, ledger_root)
    if path.is_symlink() or not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        status = AggregateJobStatus(**data)
    except (OSError, json.JSONDecodeError, TypeError):
        return None
    if (
        status.kind != "aggregate-summary"
        or status.aggregate_id != aggregate_id
        or status.status not in {"running", "completed", "failed"}
    ):
        return None
    return status


def acquire_aggregate_job(
    aggregate_id: str,
    ledger_root: Path | None = None,
    *,
    title: str | None = None,
    members: list[dict[str, Any]] | None = None,
    include_chain: bool | None = None,
) -> AggregateJobStatus | None:
    """Attempt to acquire the single-flight slot for an aggregate.

    Returns the running status on success, or None if already running
    or the global capacity is exhausted.
    """
    with _registry_lock:
        if aggregate_id in _active_jobs or len(_active_jobs) >= _MAX_ACTIVE:
            return None
        _active_jobs.add(aggregate_id)

    status = AggregateJobStatus(
        kind="aggregate-summary",
        aggregate_id=aggregate_id,
        status="running",
        started_at=_now(),
        title=title,
        members=members,
        include_chain=include_chain,
    )
    try:
        _save(status, ledger_root)
    except BaseException:
        _release(aggregate_id)
        raise
    return status


def _release(aggregate_id: str) -> None:
    with _registry_lock:
        _active_jobs.discard(aggregate_id)


def load_aggregate_job(
    aggregate_id: str,
    ledger_root: Path | None = None,
) -> AggregateJobStatus | None:
    return _load(aggregate_id, ledger_root)


def _finish(
    aggregate_id: str,
    *,
    version_id: str | None,
    error: str | None,
    ledger_root: Path | None,
) -> AggregateJobStatus:
    existing = _load(aggregate_id, ledger_root)
    status = AggregateJobStatus(
        kind="aggregate-summary",
        aggregate_id=aggregate_id,
        status="failed" if error is not None else "completed",
        started_at=existing.started_at if existing else _now(),
        finished_at=_now(),
        error=_sanitize_error(error or "") if error is not None else None,
        version_id=version_id if error is None else None,
    )
    try:
        _save(status, ledger_root)
    finally:
        _release(aggregate_id)
    return status


def complete_aggregate_job(
    aggregate_id: str,
    version_id: str,
    ledger_root: Path | None = None,
) -> AggregateJobStatus:
    return _finish(
        aggregate_id, version_id=version_id, error=None, ledger_root=ledger_root,
    )


def fail_aggregate_job(
    aggregate_id: str,
    error: str,
    ledger_root: Path | None = None,
) -> AggregateJobStatus:
    return _finish(
        aggregate_id, version_id=None, error=error, ledger_root=ledger_root,
    )


def recover_stale_aggregate_jobs(ledger_root: Path | None = None) -> list[str]:
    """Mark stale 'running' entries as 'failed' on process restart."""
    root = _root(ledger_root)
    directory = root / "running" / "aggregates"
    if directory.is_symlink() or not directory.is_dir():
        return []
    recovered: list[str] = []
    for path in directory.glob("*.json"):
        if path.is_symlink() or not path.is_file():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            status = AggregateJobStatus(**data)
        except (OSError, json.JSONDecodeError, TypeError):
            continue
        if status.status != "running":
            continue
        failed = AggregateJobStatus(
            kind=status.kind,
            aggregate_id=status.aggregate_id,
            status="failed",
            started_at=status.started_at,
            finished_at=_now(),
            error="Previous generation terminated unexpectedly (stale job recovery)",
            title=status.title,
            members=status.members,
            include_chain=status.include_chain,
        )
        try:
            _save(failed, root)
        except (OSError, ValueError):
            continue
        recovered.append(status.aggregate_id)
    return recovered


def list_active_aggregate_job_ids(ledger_root: Path | None = None) -> list[str]:
    """Return aggregate_ids with status 'queued' or 'running'."""
    root = _root(ledger_root)
    directory = root / "running" / "aggregates"
    if directory.is_symlink() or not directory.is_dir():
        return []
    ids: list[str] = []
    for path in directory.glob("*.json"):
        if path.is_symlink() or not path.is_file():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            status = AggregateJobStatus(**data)
        except (OSError, json.JSONDecodeError, TypeError):
            continue
        if status.status in ("queued", "running"):
            ids.append(status.aggregate_id)
    return ids


def _reset_for_tests() -> None:
    with _registry_lock:
        _active_jobs.clear()
