# Changelog

All notable changes to Hermes Summarization Calendar are documented here.

## 1.3.1 — 2026-12-29

### Fixed
- **Active-profile scoping:** the Calendar now defaults to the **active profile** — the directory `HERMES_HOME` points at — instead of normalising every request up to the Hermes ROOT. One profile's Calendar no longer silently sees another profile's sessions, cron runs, or summary ledger (`hermes_root.resolve_active_profile_home`, `active_profile_label`; `tests/test_profile_scope_root.py`).
- **Session inventory:** discovery is scoped to the active profile's `state.db` by default; the previous root-wide scan that pulled in sibling profiles is gone.
- **Cron:** cron runs are read from the active profile's `cron/` store rather than a shared root location, so per-profile routines stay separate.
- **Per-call profile-home:** the profile home is resolved fresh on every request from the current environment, not captured once at import time, so profile-scoped desktop requests always read the profile they were routed to.
- **Ledger:** the summary/recap ledger reads stay scoped to the active profile, keeping stored daily roll-ups and session summaries separated per profile.
- **Cross-profile opt-in:** the Hermes ROOT and sibling profiles are still resolvable, but now only enumerated when a caller explicitly selects cross-profile viewing; it is no longer the default behaviour.

## 1.3.0 — 2026-12-13

### Added
- **Super Sessions** (Desktop page; additive backend routes `GET/POST /aggregate-summary(ies)`, `/aggregate-summary/rollback`, `/aggregate-summary/ungroup`): combine the sessions of one conversation that Hermes split through context compression into a single logical session, summarised across the whole chain and shown on every day any member was active. Tick sessions and press **Combine**; *Include whole chain* (default on) pulls in every earlier and later session linked through `parent_session_id`. Super Sessions are summarised from the raw transcripts (not from saved per-session summaries) using the same lossless chunking, 48 KiB prompt cap and call budget as session summaries, with server-authored session-boundary markers. Regenerate appends a version to the same Super Session; **History** and **Restore** work as for sessions; **Ungroup** is a soft, reversible dissolve (re-combining the same sessions revives it and keeps its history). Daily roll-ups deliberately ignore Super Sessions. Design: `docs/super-session-design.md`.
- Super Session reliability: one retry per model call on malformed output, on the router's `structured_output_failed` 502 and on a timeout; a 180 s per-call timeout on this path only (the global `auxiliary.compression.timeout` is unchanged); a snapshot taken at the start of a run so a chat that keeps growing can still be summarised (the result is then reported **Stale** until regenerated). Output validation is unchanged: unknown keys are still rejected.
- **Desktop / web-hosted app front end** (`desktop/plugin.js`, single-file ESM on the Hermes Desktop plugin SDK) with a root `plugin.yaml` manifest. It reproduces the Web Dashboard page against the same backend routes and ledger: month grid, day detail (sessions, cron runs, agent-generated-session filter, open-chat link), per-session summary generate/regenerate with polling, staleness badge, version history with restore, batch summarization (selection, progress, status chips, resume after reopen), and the daily roll-up (generate, history, restore).
- Node tests for the Desktop page's pure helpers (`desktop/test/helpers.test.mjs`).
- `docs/desktop-port-plan.md` and per-step briefs under `docs/desktop-port-refs/` recording how the port was built.

### Fixed
- Backend: daily roll-ups no longer fail on busy days. A day whose single roll-up prompt exceeded the 48 KiB safety ceiling (for example 17 summaries plus ~100 per-run cron lines = 72 KB) was rejected outright. Oversized days are now reduced hierarchically (grouped partial roll-ups, then one final reduction that receives cron status counts instead of per-run lines), bounded by the existing provider-call budget; every prompt stays under the ceiling. Small days behave exactly as before (one call, same prompt).
- Backend: a roll-up whose inputs change while the model runs is retried once from fresh inputs before failing. Output computed from superseded inputs is still never published.
- Backend: Hermes root is now resolved correctly when requests are profile-scoped, so profile discovery and the ledger no longer follow a profile directory instead of the real Hermes home (`tests/test_profile_scope_root.py`).

### Changed
- Desktop page: cron runs are no longer shown in the month grid or day panel (the app's Routines view lists them by day); the Daily Roll-up controls moved to the top of the day panel, with the roll-up text in a scrollable block. The Web Dashboard page is unchanged.
- Documentation: README describes both front ends; the root `plugin.yaml` is now part of the package (it declares no tools or hooks). `dashboard/` behavior, routes and stored data formats are unchanged; the Web Dashboard page remains the behavioral reference for the Desktop page.

### Known issues
- `hermes plugins validate` warns that the backend imports `agent.auxiliary_client.call_llm`, an internal Hermes module (catalog rule 9). Unchanged from 1.2.x; tracked for a follow-up if Hermes exposes a public seam.
- One malformed model output in any chunk of a very long session fails that session's summary; retrying normally succeeds. (Super Session summaries retry once automatically.)
- A Super Session is limited by the existing per-job call and prompt budgets; a very long chain fails with a clear message rather than publishing a partial summary.
- Super Session summaries send raw transcripts of every member session to the configured compression model; see `SECURITY.md`.

## 1.2.4 — 2026-08-16

### Security
- Replaced raw exception text in public worker-start error responses (batch and legacy recap routes) with fixed messages; full diagnostics are server-side logs only (QA finding 2).
- **Retired legacy raw-transcript recap generation (QA finding 3):** `POST /recap` now returns a stable `410` (`recap_generation_retired`) and never invokes the summary model, closing the last route that bypassed the summary-only roll-up boundary. Read access (`GET /recap`, `GET /recap/versions`) and version management (`POST /recap/rollback`) for existing recaps are preserved; the daily roll-up is the only supported day-level generation.
- Stopped embedding the Dashboard process ID in public job identifiers; queue responses now return an opaque random identifier (scan finding 3, CWE-200).
- Added a shared boundary redactor (`error_policy`) for API-visible job error text, covering Linux and macOS paths, bearer and keyed credentials, credential-bearing URLs, PIDs, and long opaque secrets; all job-state errors are stored redacted (scan finding 6).
- Created recap status directories and files with explicit owner-only permissions (0700/0600) instead of relying on the process umask (scan finding 5, CWE-276).

### Fixed
- Oversized session summaries no longer fail during multi-chunk reduction: segment summaries are now reduced hierarchically (packed into prompt-sized groups, reduced level by level), so sessions with five or more near-limit segment summaries complete instead of failing (QA finding 1).
- Added cumulative per-job budgets: transcripts above the maximum source byte budget are rejected before the first provider call, and jobs exceeding the maximum provider call count are stopped with a stable error (scan finding 1, CWE-770).

### Changed
- The batch-toolbar generation UX (session-card checkboxes + shared `Summarize selected` toolbar) is now the approved interface, as recorded in `PROJECT-BRIEF.md`. This supersedes the v1.0 per-card `Generate summary` button, which was removed as clunky; the selection/batch scaffolding is retained in preparation for aggregate multi-session summarization (QA finding 4 resolved by brief amendment — no frontend change).

### Verification
- 483 backend tests pass, including new regressions for reduction, job budgets, worker-start hygiene, opaque batch job IDs, and the legacy-recap retirement contract; frontend suite 172 pass; full release gate passes for v1.2.4 without external network access.

## 1.2.3 — 2026-08-16

### Documentation
- Documented the complete checksum-verified release update flow, atomic plugin replacement, backup/rollback behavior, and Dashboard restart step.
- Updated active release procedures and compatibility statements from v1.0/v1.1 to the current release line.
- Marked historical release notes and implementation plans so legacy names and design contracts are not mistaken for current behavior.

## 1.2.2 — 2026-08-16

### Security
- Prevented batch-creation failures from returning raw internal exception text, filesystem paths, or credential-like values in API responses.
- Added a regression test covering path and credential-like value disclosure.
- Corrected the security policy's supported-version, sanitization, Windows-scope, and private-reporting guidance.

## 1.2.1 — 2026-08-16

### Fixed
- Made batch finalization idempotent so a coordinator retry or concurrent finalizer returns immutable terminal state instead of surfacing a misleading failure.
- Replaced the batch worker's `None`/`unknown` failure diagnostic with the failed-member count for normal all-failed batches.
- Resolved generated ledger roots from the active `HERMES_HOME` at runtime while preserving the explicit `LEDGER_ROOT` override and legacy `daily-ledger` fallback.

### Documentation
- Clarified that `AGENTS.md` restrictions apply to automated workers, not maintainer-directed installation, rollback, restart, or publication.
- Documented the exact `plugins.enabled` manifest-name requirement for standalone Dashboard extensions.

## 1.2.0 — 2026-08-15

### Changed
- Renamed the plugin identity from "Daily Ledger" to "Hermes Summarization Calendar". The plugin id, API route, Python package, install directory, data root, archive prefix, and CI artifact are now all `summarization-calendar` (package `hermes_summarization_calendar`). This is a cosmetic-plus-path rename: the feature set is unchanged from 1.1.0.

### Compatibility
- Backward compatible with v1.1.0-and-earlier data. Existing installs keep their recaps:
  - **Data root fallback** — if `$HERMES_HOME/summarization-calendar` has no stored data but the legacy `$HERMES_HOME/daily-ledger` does, the backend follows the legacy store in place (no split-brain, no copy). Fresh installs land on the new root.
  - **Legacy source exclusion** — plugin-internal sessions tagged `source='daily-ledger'` (written by pre-rename Hermes core) are still excluded from inventory and recap input, alongside the current `source='summarization-calendar'` tag.
  - **Legacy install migration** — `install-local.sh` snapshots and removes any pre-rename `plugins/daily-ledger` install (into the new backup root) so it cannot coexist or double-load; it is fully restorable via `rollback-local.sh`.
  - **Legacy backup discovery** — `rollback-local.sh` lists and restores v1.1.0-era backups found under the legacy `backups/daily-ledger-install` root.
  - **Legacy UI preference** — the browser `showAutoTitled` preference written under the old `hermes.daily-ledger.showAutoTitled` localStorage key is still honored (read-only fallback; toggling writes the new key).
- `status-local.sh` reports the *effective* data store (new root, or the legacy root if that is what holds data).
- Day boundaries remain `America/Chicago`.

## 1.1.0 — 2026-08-02

### Added
- Exact profile-scoped session links in the Calendar dashboard.
- Durable server-side batch generator for independent session summaries with persistent status, sequential processing, refresh recovery, and immutable history/rollback retained.
- Restored session model metadata in the detail row.
- Browser-local persisted "Show agent-generated sessions" filter with exact fallback-title classification; canonical counts and roll-up coverage remain unchanged; hidden sessions excluded from selection and submission.

### Improved/Fixed
- Calendar titles navigate directly to `/chat?resume=<session_id>&profile=<profile>` with sanitized text and exact URL encoding.
- Per-card generation buttons replaced by shared batch toolbar; one batch request handles multiple sessions sequentially through the existing per-session pipeline.
- Auto-titled session filter (`Session YYYYMMDD_HHMMSS_<identifier>`) defaults to visible and persists locally; toggling off hides rows without affecting canonical inventory or artifacts.

### Compatibility
- Backward compatible with v1.0 API routes and artifacts; new batch and visibility features are additive.
- Day boundaries remain `America/Chicago`.
- Existing session summaries, roll-ups, and immutable version history remain readable and unmodified.

### Upgrade/Rollback
- Upgrade: Extract release archive and run `install-local.sh --copy`; restart the Hermes Dashboard.
- Rollback: Use `rollback-local.sh <backup-id>` from the pre-upgrade snapshot or re-install v1.0.0 archive; restart the Dashboard.
- Generated ledger data is preserved during both upgrade and rollback.

### Verification
- All v1.0 backend tests pass.
- New batch and frontend visibility tests added; full release gate passes with no external network access.
- Archive integrity and structure verified.

## 1.0.0 — 2026-07-28

First stable, community-shareable release.

### Added

- Calendar Dashboard page with month navigation and per-day Hermes activity.
- Multi-profile session inventory and cron execution inventory.
- Manual per-session summary generation through `auxiliary.compression`.
- Lossless transcript chunking and deterministic multi-chunk reduction.
- Optional summary-only daily roll-ups with explicit coverage.
- Immutable JSON and Markdown artifact versions, source fingerprints, and staleness detection.
- Durable queued/running/completed/failed job state.
- Atomic publication, rollback, install, status, and uninstall tooling.
- Provider-enforced JSON-object requests with a bounded one-terminal-closer compatibility repair.
- Backend, frontend, loader-contract, security, storage, installation, and release tests.

### Compatibility

- Tested with Hermes Agent v0.19.0 (2026.7.20) and Python 3.11.
- Linux is the supported v1.0 runtime platform.
- Day boundaries are fixed to `America/Chicago` in v1.0.
