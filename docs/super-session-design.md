# Super Session (aggregate of a split chat) — design

Why: Hermes compresses long chats by ending the session and starting a child (`sessions.end_reason='compression'`, child.`parent_session_id` = parent). One real conversation becomes N sessions, often across midnight. The goal is to let a user combine them and summarise them as ONE logical session.

## Product decisions
1. MANUAL creation. Never auto-group. (A "looks like a continuation" hint is a possible later add; not in scope.)
2. WHOLE CHAIN, not one day. The combined summary covers every message of every member, and the same summary is shown on EVERY day on which a member was active.

## Design decisions (reversible)
- Identity = hash of the ordered member identities `(profile, session_id)`; date-independent. Order = member `started_at`, ties by id.
- Members = the ticked sessions, plus (default ON, user-toggle "Include whole chain") every ancestor/descendant reachable via `parent_session_id` in the SAME profile db. Without the toggle at least 2 ticked sessions are required.
- A session belongs to at most one active Super Session. Creating one that overlaps -> 409 naming the existing aggregate. "Ungroup" dissolves the grouping (tombstone; versions kept) so mistakes are undoable.
- Input = raw transcripts (never child summaries), whole sessions (window 0..2100), `user|assistant|tool` only — exactly the v1.0 exclusions. Reuse the lossless chunker + hierarchical reduction. Same size/call budgets as a single session (2 MiB source, 64 provider calls); over budget fails with a stable message, nothing published.
- Daily roll-ups are UNCHANGED and ignore Super Sessions — the roll-up is what happened that day, drawn from per-session summaries; a Super Session is the same kind of thing narrowly scoped to one subject, so it is a separate lens, not a roll-up input. Lower roll-up coverage on a day mostly covered by a Super Session is accepted.
- Staleness: stale if any member's source fingerprint changed OR the chain now expands to a different member set (chain grew).
- Per-session summaries stay independent; members keep their own Generate/History.
- Web Dashboard page (`dashboard/dist`) and existing routes/artifacts are untouched. New routes only; `/day` is NOT modified.

## API (additive, `dashboard/plugin_api.py`)
- `GET  /aggregate-summaries?date=D` -> aggregates having >=1 member active on D: `{aggregates:[{aggregate_id,title,member_count,members:[{profile,session_id,title,first_active_date,last_active_date,active_dates,on_selected_day}],active_dates,span:{first,last},status:{exists,stale,stale_reason},job_status,meta,data?}]}`
- `POST /aggregate-summary` body `{title, members:[{profile,session_id}], include_chain, force_regenerate}` -> 202 `{status:'queued',aggregate_id}`; 400 bad input, 409 overlap/concurrent, 503 capacity.
- `GET  /aggregate-summary?aggregate_id=A` -> detail + `versions`.
- `POST /aggregate-summary/rollback?aggregate_id=A&version=V`, `POST /aggregate-summary/ungroup?aggregate_id=A`.

## Build steps (each gated by review and a live check)
A. Backend core: chain resolution, active-date computation, aggregate storage/versions/jobs, orchestrator (+tests). No routes.
B. Routes in plugin_api.py (+tests); restart gateway; live read-only check.
C. Desktop UI: "Combine into one session" toolbar action, Super Session card on each active day, status/generate/history/restore/ungroup. Verified live by a user (generation writes to the ledger, so it is only ever started by an explicit click).
