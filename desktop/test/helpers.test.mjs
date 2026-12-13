import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

const src = readFileSync(resolve(import.meta.dirname, '..', 'plugin.js'), 'utf-8')

const START = '// ==== pure-helpers:start ===='
const END = '// ==== pure-helpers:end ===='

const startIdx = src.indexOf(START)
const endIdx = src.indexOf(END)
assert.ok(startIdx !== -1, 'pure-helpers:start marker found')
assert.ok(endIdx !== -1, 'pure-helpers:end marker found')

const block = src.slice(startIdx + START.length, endIdx)
const helpers = new Function(block + '; return { getChicagoNow, formatDate, parseDate, getDaysInMonth, getFirstDayOfWeek, buildCalendarGrid, MONTH_NAMES, WEEKDAY_SHORT, monthTitle, sanitize, truncate, isAutoTitledSession, getVisibleSessions, sessionKey, JOB_POLL_MAX_ATTEMPTS, evaluatePoll, nextPollDelay, summaryTextOf, decodeHtmlEntities, describeVersions, shouldShowVersions, batchSelectionKey, buildBatchRequest, summarizeBatchProgress, batchMemberStatusMap, isBatchLocked, newestBatchForDate, batchProgressText, rollupTextOf, currentSummaryCount, rollupButtonLabel, rollupCoverage, MONTH_SHORT, shortDateLabel, aggregateMemberKey, partitionSessions, applyVisibilityFilter, countVisibilityItems, normalizeSequenceTitle, suggestAggregateTitle, buildAggregateRequest, aggregateSpanText, aggregateButtonLabel, aggregateStaleText, canCombine, keyPointsOf, describeAggregateError, parseErrorJsonObject, errorStatusOf, errorBodyOf }')()

const { formatDate, getDaysInMonth, getFirstDayOfWeek, buildCalendarGrid, MONTH_NAMES, WEEKDAY_SHORT, monthTitle, sanitize, truncate, isAutoTitledSession, getVisibleSessions, sessionKey, JOB_POLL_MAX_ATTEMPTS, evaluatePoll, nextPollDelay, summaryTextOf, decodeHtmlEntities, describeVersions, shouldShowVersions, batchSelectionKey, buildBatchRequest, summarizeBatchProgress, batchMemberStatusMap, isBatchLocked, newestBatchForDate, batchProgressText, rollupTextOf, currentSummaryCount, rollupButtonLabel, rollupCoverage, MONTH_SHORT, shortDateLabel, aggregateMemberKey, partitionSessions, applyVisibilityFilter, countVisibilityItems, normalizeSequenceTitle, suggestAggregateTitle, buildAggregateRequest, aggregateSpanText, aggregateButtonLabel, aggregateStaleText, canCombine, keyPointsOf, describeAggregateError, parseErrorJsonObject, errorStatusOf, errorBodyOf } = helpers

test('formatDate zero-pads month and day', () => {
  assert.equal(formatDate(2026, 0, 1), '2026-01-01')
  assert.equal(formatDate(2026, 11, 25), '2026-12-25')
  assert.equal(formatDate(2026, 1, 9), '2026-02-09')
  assert.equal(formatDate(2028, 1, 29), '2028-02-29')
})

test('monthTitle returns correct string', () => {
  assert.equal(monthTitle(2026, 0), 'January 2026')
  assert.equal(monthTitle(2026, 11), 'December 2026')
  assert.equal(monthTitle(2028, 1), 'February 2028')
})

test('WEEKDAY_SHORT starts with Mon', () => {
  assert.equal(WEEKDAY_SHORT[0], 'Mon')
  assert.equal(WEEKDAY_SHORT[6], 'Sun')
  assert.equal(WEEKDAY_SHORT.length, 7)
})

test('MONTH_NAMES has 12 entries', () => {
  assert.equal(MONTH_NAMES.length, 12)
  assert.equal(MONTH_NAMES[0], 'January')
  assert.equal(MONTH_NAMES[11], 'December')
})

test('Feb 2026 grid is Monday-first, length multiple of 7', () => {
  const cells = buildCalendarGrid(2026, 1)
  assert.equal(cells.length % 7, 0)

  const firstCurrent = cells.find(c => c.current)
  assert.equal(firstCurrent.day, 1)
  assert.equal(firstCurrent.month, 1)
  assert.equal(firstCurrent.year, 2026)

  const lastCurrent = [...cells].reverse().find(c => c.current)
  assert.equal(lastCurrent.day, 28)
  assert.equal(lastCurrent.month, 1)
  assert.equal(lastCurrent.year, 2026)

  const firstCell = cells[0]
  assert.equal(firstCell.current, false)
  assert.equal(firstCell.month, 0)
  assert.equal(firstCell.year, 2026)

  const lastCell = cells[cells.length - 1]
  assert.equal(lastCell.current, false)
})

test('Dec 2026 grid is Monday-first, length multiple of 7', () => {
  const cells = buildCalendarGrid(2026, 11)
  assert.equal(cells.length % 7, 0)

  const firstCurrent = cells.find(c => c.current)
  assert.equal(firstCurrent.day, 1)
  assert.equal(firstCurrent.month, 11)
  assert.equal(firstCurrent.year, 2026)

  const lastCurrent = [...cells].reverse().find(c => c.current)
  assert.equal(lastCurrent.day, 31)
  assert.equal(lastCurrent.month, 11)
  assert.equal(lastCurrent.year, 2026)

  const lastCell = cells[cells.length - 1]
  assert.equal(lastCell.current, false)
  assert.equal(lastCell.month, 0)
  assert.equal(lastCell.year, 2027)
})

test('January prev-year wrap: prev cells belong to Dec of prior year', () => {
  const cells = buildCalendarGrid(2026, 0)
  const prevCells = cells.filter(c => !c.current && c.month === 11)
  assert.ok(prevCells.length > 0)
  assert.equal(prevCells[0].year, 2025)
  assert.equal(prevCells[0].month, 11)
})

test('December next-year wrap: trailing cells belong to Jan of next year', () => {
  const cells = buildCalendarGrid(2026, 11)
  const nextCells = cells.filter(c => !c.current && c.month === 0)
  assert.ok(nextCells.length > 0)
  assert.equal(nextCells[0].year, 2027)
  assert.equal(nextCells[0].month, 0)
  assert.equal(nextCells[0].day, 1)
})

test('Leap-year Feb 2028 has exactly 29 current cells', () => {
  const cells = buildCalendarGrid(2028, 1)
  const current = cells.filter(c => c.current)
  assert.equal(current.length, 29)
  assert.equal(getDaysInMonth(2028, 1), 29)
})

test('getFirstDayOfWeek Monday=0 Sun=6', () => {
  assert.equal(getFirstDayOfWeek(2026, 0), 3)
  assert.equal(getFirstDayOfWeek(2026, 1), 6)
})

test('helper block contains no import, ctx, or jsx( tokens', () => {
  assert.ok(!block.includes('import'), 'block has no import')
  assert.ok(!block.includes('ctx'), 'block has no ctx')
  assert.ok(!block.includes('jsx('), 'block has no jsx(')
})

// --- sanitize ---

test('sanitize strips control characters (\\x00-\\x1f, \\x7f-\\x9f)', () => {
  assert.equal(sanitize('hello\x00world'), 'helloworld')
  assert.equal(sanitize('a\x1fb\x7fc\x9fd'), 'abcd')
  assert.equal(sanitize('clean string'), 'clean string')
})

test('sanitize returns empty string for non-string input', () => {
  assert.equal(sanitize(null), '')
  assert.equal(sanitize(undefined), '')
  assert.equal(sanitize(123), '')
  assert.equal(sanitize({}), '')
})

test('sanitize preserves printable characters including newline-like visible chars', () => {
  assert.equal(sanitize('a b c'), 'a b c')
  assert.equal(sanitize('caf\u00e9'), 'caf\u00e9')
})

// --- truncate ---

test('truncate returns original when length <= maxLen', () => {
  assert.equal(truncate('short', 10), 'short')
  assert.equal(truncate('exact', 5), 'exact')
})

test('truncate appends ellipsis when exceeding maxLen', () => {
  assert.equal(truncate('abcdefghij', 5), 'abcde\u2026')
  assert.equal(truncate('hello world', 5), 'hello\u2026')
})

test('truncate returns falsy input as-is', () => {
  assert.equal(truncate('', 10), '')
  assert.equal(truncate(null, 10), null)
  assert.equal(truncate(undefined, 10), undefined)
})

// --- isAutoTitledSession ---

test('isAutoTitledSession matches auto-generated pattern', () => {
  assert.equal(isAutoTitledSession('Session 20261212_103000_abc123'), true)
  assert.equal(isAutoTitledSession('Session 20230101_000000_X'), true)
  assert.equal(isAutoTitledSession('Session 20261231_235959_a-b_C'), true)
})

test('isAutoTitledSession returns false for normal titles', () => {
  assert.equal(isAutoTitledSession('My Project Chat'), false)
  assert.equal(isAutoTitledSession('Session 2026-12-12'), false)
  assert.equal(isAutoTitledSession(''), false)
})

test('isAutoTitledSession returns false for non-string', () => {
  assert.equal(isAutoTitledSession(null), false)
  assert.equal(isAutoTitledSession(undefined), false)
  assert.equal(isAutoTitledSession(123), false)
})

// --- getVisibleSessions ---

test('getVisibleSessions returns all when showAutoTitled is true', () => {
  const sessions = [
    { title: 'Session 20261212_103000_abc123' },
    { title: 'Normal Chat' }
  ]
  assert.deepEqual(getVisibleSessions(sessions, true), sessions)
})

test('getVisibleSessions returns all when showAutoTitled is undefined', () => {
  const sessions = [
    { title: 'Session 20261212_103000_abc123' },
    { title: 'Normal Chat' }
  ]
  assert.deepEqual(getVisibleSessions(sessions, undefined), sessions)
})

test('getVisibleSessions filters auto-titled when showAutoTitled is false', () => {
  const sessions = [
    { title: 'Session 20261212_103000_abc123' },
    { title: 'Normal Chat' },
    { title: 'Session 20260101_120000_xyz' }
  ]
  const result = getVisibleSessions(sessions, false)
  assert.equal(result.length, 1)
  assert.equal(result[0].title, 'Normal Chat')
})

test('getVisibleSessions returns empty array for non-array input', () => {
  assert.deepEqual(getVisibleSessions(null, true), [])
  assert.deepEqual(getVisibleSessions(undefined, false), [])
  assert.deepEqual(getVisibleSessions('string', true), [])
})

// --- sessionKey ---

test('sessionKey encodes dateStr, profile, and session_id', () => {
  const key = sessionKey({ profile: 'default', session_id: 'abc-123' }, '2026-12-12')
  assert.equal(key, '2026-12-12/default/abc-123')
})

test('sessionKey encodes special characters', () => {
  const key = sessionKey({ profile: 'my profile', session_id: 'id/with/slashes' }, '2026-12-12')
  assert.equal(key, '2026-12-12/my%20profile/id%2Fwith%2Fslashes')
})

test('sessionKey handles missing fields gracefully', () => {
  const key = sessionKey({}, '')
  assert.equal(key, '//')
})

// --- evaluatePoll ---

test('evaluatePoll returns failed when job_status.status is failed', () => {
  const data = { exists: true, meta: { version_id: 'v2' }, job_status: { status: 'failed', error: 'LLM timeout' } };
  const result = evaluatePoll(data, 'v1', 5, 180);
  assert.equal(result.state, 'failed');
  assert.equal(result.error, 'LLM timeout');
});

test('evaluatePoll failed uses default error when job.error missing', () => {
  const data = { exists: true, meta: { version_id: 'v2' }, job_status: { status: 'failed' } };
  const result = evaluatePoll(data, 'v1', 5, 180);
  assert.equal(result.state, 'failed');
  assert.equal(result.error, 'Generation failed');
});

test('evaluatePoll returns done when exists, new version, and job completed', () => {
  const data = { exists: true, meta: { version_id: 'v2' }, job_status: { status: 'completed' } };
  const result = evaluatePoll(data, 'v1', 3, 180);
  assert.equal(result.state, 'done');
});

test('evaluatePoll returns done when no previousVersion', () => {
  const data = { exists: true, meta: { version_id: 'v1' }, job_status: null };
  const result = evaluatePoll(data, null, 3, 180);
  assert.equal(result.state, 'done');
});

test('evaluatePoll returns done when no job_status', () => {
  const data = { exists: true, meta: { version_id: 'v2' } };
  const result = evaluatePoll(data, 'v1', 3, 180);
  assert.equal(result.state, 'done');
});

test('evaluatePoll returns continue when same version (regeneration keeps old visible)', () => {
  const data = { exists: true, meta: { version_id: 'v1' }, job_status: { status: 'running' } };
  const result = evaluatePoll(data, 'v1', 3, 180);
  assert.equal(result.state, 'continue');
});

test('evaluatePoll returns continue when job still running', () => {
  const data = { exists: true, meta: { version_id: 'v2' }, job_status: { status: 'running' } };
  const result = evaluatePoll(data, 'v1', 3, 180);
  assert.equal(result.state, 'continue');
});

test('evaluatePoll returns continue when not yet exists', () => {
  const data = { exists: false, meta: null, job_status: { status: 'running' } };
  const result = evaluatePoll(data, null, 3, 180);
  assert.equal(result.state, 'continue');
});

test('evaluatePoll returns timeout at max attempts', () => {
  const data = { exists: false, meta: null, job_status: { status: 'running' } };
  const result = evaluatePoll(data, null, 180, 180);
  assert.equal(result.state, 'timeout');
  assert.equal(result.error, 'Generation timed out after 180 attempts');
});

// --- nextPollDelay ---

test('nextPollDelay doubles from 2000 starting at attempt 1', () => {
  assert.equal(nextPollDelay(1), 4000);
  assert.equal(nextPollDelay(2), 8000);
  assert.equal(nextPollDelay(3), 15000);
  assert.equal(nextPollDelay(4), 15000);
  assert.equal(nextPollDelay(10), 15000);
});

test('nextPollDelay attempt 0 gives 2000', () => {
  assert.equal(nextPollDelay(0), 2000);
});

// --- decodeHtmlEntities ---

test('decodeHtmlEntities decodes named entities', () => {
  assert.equal(decodeHtmlEntities('&amp;'), '&')
  assert.equal(decodeHtmlEntities('&lt;'), '<')
  assert.equal(decodeHtmlEntities('&gt;'), '>')
  assert.equal(decodeHtmlEntities('&quot;'), '"')
  assert.equal(decodeHtmlEntities('&apos;'), "'")
})

test('decodeHtmlEntities decodes hex numeric entities', () => {
  assert.equal(decodeHtmlEntities('&#x27;'), "'")
  assert.equal(decodeHtmlEntities('&#x41;'), 'A')
  assert.equal(decodeHtmlEntities('&#x26;'), '&')
})

test('decodeHtmlEntities decodes decimal numeric entities', () => {
  assert.equal(decodeHtmlEntities('&#39;'), "'")
  assert.equal(decodeHtmlEntities('&#65;'), 'A')
  assert.equal(decodeHtmlEntities('&#38;'), '&')
})

test('decodeHtmlEntities leaves invalid numeric code points alone', () => {
  assert.equal(decodeHtmlEntities('&#xD800;'), '&#xD800;')
  assert.equal(decodeHtmlEntities('&#1114112;'), '&#1114112;')
  assert.equal(decodeHtmlEntities('&#x110000;'), '&#x110000;')
})

test('decodeHtmlEntities decodes amp last in one pass: &amp;lt; becomes &lt;', () => {
  assert.equal(decodeHtmlEntities('&amp;lt;'), '&lt;')
})

test('decodeHtmlEntities decodes amp last in one pass: &amp;#x27; becomes &#x27;', () => {
  assert.equal(decodeHtmlEntities('&amp;#x27;'), '&#x27;')
})

test('decodeHtmlEntities returns empty for non-string', () => {
  assert.equal(decodeHtmlEntities(null), '')
  assert.equal(decodeHtmlEntities(undefined), ''),
  assert.equal(decodeHtmlEntities(123), '')
})

test('decodeHtmlEntities leaves plain text unchanged', () => {
  assert.equal(decodeHtmlEntities('hello world'), 'hello world')
  assert.equal(decodeHtmlEntities('no entities here'), 'no entities here')
})

// --- summaryTextOf ---

test('summaryTextOf returns sanitized summary', () => {
  const detail = { data: { summary: 'Hello world' } };
  assert.equal(summaryTextOf(detail), 'Hello world');
});

test('summaryTextOf strips control characters', () => {
  const detail = { data: { summary: 'hello\x00world' } };
  assert.equal(summaryTextOf(detail), 'helloworld');
});

test('summaryTextOf returns empty for missing data', () => {
  assert.equal(summaryTextOf(null), '');
  assert.equal(summaryTextOf(undefined), '');
  assert.equal(summaryTextOf({}), '');
  assert.equal(summaryTextOf({ data: null }), '');
  assert.equal(summaryTextOf({ data: {} }), '');
  assert.equal(summaryTextOf({ data: { summary: '' } }), '');
});

test('summaryTextOf decodes HTML entities end-to-end', () => {
  const detail = { data: { summary: "job f46935f83f99 &#x27;Home Architecture &amp; Docs Reconciliation&#x27;" } };
  assert.equal(summaryTextOf(detail), "job f46935f83f99 'Home Architecture & Docs Reconciliation'");
});

// --- describeVersions ---

test('describeVersions returns ordinals 1-based from oldest, preserving newest-first order', () => {
  const versions = [
    { version_id: 'v3', generated_at: '2026-12-12T10:00:00Z' },
    { version_id: 'v2', generated_at: '2026-12-11T09:00:00Z' },
    { version_id: 'v1', generated_at: '2026-12-10T08:00:00Z' }
  ];
  const result = describeVersions(versions, 'v3');
  assert.equal(result.length, 3);
  assert.equal(result[0].versionId, 'v3');
  assert.equal(result[0].ordinal, 3);
  assert.equal(result[0].isCurrent, true);
  assert.equal(result[1].versionId, 'v2');
  assert.equal(result[1].ordinal, 2);
  assert.equal(result[1].isCurrent, false);
  assert.equal(result[2].versionId, 'v1');
  assert.equal(result[2].ordinal, 1);
  assert.equal(result[2].isCurrent, false);
});

test('describeVersions sets isCurrent for matching version_id', () => {
  const versions = [
    { version_id: 'b', generated_at: '2026-01-02T00:00:00Z' },
    { version_id: 'a', generated_at: '2026-01-01T00:00:00Z' }
  ];
  const result = describeVersions(versions, 'a');
  assert.equal(result[0].isCurrent, false);
  assert.equal(result[1].isCurrent, true);
});

test('describeVersions dedupes by version_id keeping first occurrence', () => {
  const versions = [
    { version_id: 'x', generated_at: '2026-01-03T00:00:00Z' },
    { version_id: 'y', generated_at: '2026-01-02T00:00:00Z' },
    { version_id: 'x', generated_at: '2026-01-01T00:00:00Z' }
  ];
  const result = describeVersions(versions, 'x');
  assert.equal(result.length, 2);
  assert.equal(result[0].versionId, 'x');
  assert.equal(result[0].generatedAt, '2026-01-03T00:00:00Z');
  assert.equal(result[1].versionId, 'y');
});

test('describeVersions skips entries without a string version_id', () => {
  const versions = [
    { version_id: 'c', generated_at: '2026-01-03T00:00:00Z' },
    { version_id: null, generated_at: '2026-01-02T00:00:00Z' },
    { version_id: 123, generated_at: '2026-01-01T00:00:00Z' },
    { generated_at: '2026-01-01T00:00:00Z' },
    { version_id: 'a', generated_at: '2026-01-01T00:00:00Z' }
  ];
  const result = describeVersions(versions, 'a');
  assert.equal(result.length, 2);
  assert.equal(result[0].ordinal, 2);
  assert.equal(result[1].ordinal, 1);
});

test('describeVersions returns empty array for non-array input', () => {
  assert.deepEqual(describeVersions(null, 'x'), []);
  assert.deepEqual(describeVersions(undefined, 'x'), []);
  assert.deepEqual(describeVersions('string', 'x'), []);
  assert.deepEqual(describeVersions({}, 'x'), []);
});

test('describeVersions tolerates missing generated_at', () => {
  const versions = [{ version_id: 'only' }];
  const result = describeVersions(versions, 'only');
  assert.equal(result[0].generatedAt, '');
  assert.equal(result[0].isCurrent, true);
});

// --- shouldShowVersions ---

test('shouldShowVersions returns true for 2 or more valid versions', () => {
  assert.equal(shouldShowVersions([{ version_id: 'b' }, { version_id: 'a' }]), true);
  assert.equal(shouldShowVersions([{ version_id: 'c' }, { version_id: 'b' }, { version_id: 'a' }]), true);
});

test('shouldShowVersions returns false for 1 version', () => {
  assert.equal(shouldShowVersions([{ version_id: 'only' }]), false);
});

test('shouldShowVersions returns false for empty or invalid input', () => {
  assert.equal(shouldShowVersions([]), false);
  assert.equal(shouldShowVersions(null), false);
  assert.equal(shouldShowVersions(undefined), false);
});

test('shouldShowVersions returns false after dedupe leaves fewer than 2', () => {
  assert.equal(shouldShowVersions([{ version_id: 'x' }, { version_id: 'x' }]), false);
});

// --- batchSelectionKey ---

test('batchSelectionKey encodes dateStr, profile, session_id', () => {
  assert.equal(batchSelectionKey('2026-12-12', { profile: 'default', session_id: 'abc' }), '2026-12-12/default/abc');
});

test('batchSelectionKey encodes special characters', () => {
  assert.equal(batchSelectionKey('2026-12-12', { profile: 'my profile', session_id: 'id/1' }), '2026-12-12/my%20profile/id%2F1');
});

// --- buildBatchRequest ---

test('buildBatchRequest preserves session order and includes flag', () => {
  const sessions = [
    { profile: 'a', session_id: '1' },
    { profile: 'b', session_id: '2' },
    { profile: 'c', session_id: '3' }
  ];
  const keys = { '2026-12-12/b/2': true, '2026-12-12/a/1': true };
  const result = buildBatchRequest('2026-12-12', sessions, keys, true);
  assert.equal(result.sessions.length, 2);
  assert.equal(result.sessions[0].profile, 'a');
  assert.equal(result.sessions[1].profile, 'b');
  assert.equal(result.regenerate_current, true);
});

test('buildBatchRequest regenerate_current defaults to false', () => {
  const result = buildBatchRequest('2026-01-01', [{ profile: 'x', session_id: '1' }], { '2026-01-01/x/1': true }, undefined);
  assert.equal(result.regenerate_current, false);
});

// --- summarizeBatchProgress ---

test('summarizeBatchProgress counts completed/failed/partial/skipped/active', () => {
  const batch = { members: [
    { profile: 'a', session_id: '1', status: 'completed' },
    { profile: 'a', session_id: '2', status: 'failed' },
    { profile: 'a', session_id: '3', status: 'partial' },
    { profile: 'a', session_id: '4', status: 'skipped_current' },
    { profile: 'a', session_id: '5', status: 'skipped_running' },
    { profile: 'a', session_id: '6', status: 'running' },
    { profile: 'a', session_id: '7', status: 'queued' }
  ] };
  const p = summarizeBatchProgress(batch);
  assert.equal(p.total, 7);
  assert.equal(p.finished, 5);
  assert.equal(p.completed, 2);
  assert.equal(p.failed, 1);
  assert.equal(p.skipped, 2);
  assert.equal(p.active, 2);
});

test('summarizeBatchProgress skips malformed members', () => {
  const batch = { members: [
    { profile: 'a', session_id: '1', status: 'completed' },
    { profile: '', session_id: '2', status: 'running' },
    { profile: 'a', session_id: '', status: 'queued' },
    null,
    { profile: 'a', session_id: '3', status: 'failed' }
  ] };
  const p = summarizeBatchProgress(batch);
  assert.equal(p.total, 2);
  assert.equal(p.finished, 2);
  assert.equal(p.completed, 1);
  assert.equal(p.failed, 1);
});

test('summarizeBatchProgress returns zeros for invalid input', () => {
  assert.deepEqual(summarizeBatchProgress(null), { total: 0, finished: 0, completed: 0, failed: 0, skipped: 0, active: 0 });
  assert.deepEqual(summarizeBatchProgress({}), { total: 0, finished: 0, completed: 0, failed: 0, skipped: 0, active: 0 });
});

// --- batchMemberStatusMap ---

test('batchMemberStatusMap maps keys to statuses', () => {
  const batch = { members: [
    { profile: 'a', session_id: '1', status: 'running' },
    { profile: 'b', session_id: '2', status: 'completed' },
    { profile: '', session_id: '3', status: 'queued' }
  ] };
  const map = batchMemberStatusMap('2026-12-12', batch);
  assert.equal(map['2026-12-12/a/1'], 'running');
  assert.equal(map['2026-12-12/b/2'], 'completed');
  assert.equal(Object.keys(map).length, 2);
});

test('batchMemberStatusMap returns empty for invalid input', () => {
  assert.deepEqual(batchMemberStatusMap('2026-01-01', null), {});
  assert.deepEqual(batchMemberStatusMap('2026-01-01', {}), {});
});

// --- isBatchLocked ---

test('isBatchLocked returns true for queued and running', () => {
  assert.equal(isBatchLocked({ status: 'queued' }), true);
  assert.equal(isBatchLocked({ status: 'running' }), true);
  assert.equal(isBatchLocked({ status: 'QUEUED' }), true);
});

test('isBatchLocked returns false for terminal and null', () => {
  assert.equal(isBatchLocked({ status: 'completed' }), false);
  assert.equal(isBatchLocked({ status: 'partial' }), false);
  assert.equal(isBatchLocked({ status: 'failed' }), false);
  assert.equal(isBatchLocked(null), false);
  assert.equal(isBatchLocked({}), false);
});

// --- newestBatchForDate ---

test('newestBatchForDate returns first matching batch', () => {
  const response = { batches: [
    { batch_id: 'b2', date: '2026-12-12T10:00:00', status: 'completed' },
    { batch_id: 'b1', date: '2026-12-12', status: 'running' }
  ] };
  const result = newestBatchForDate(response, '2026-12-12');
  assert.equal(result.batch_id, 'b2');
});

test('newestBatchForDate returns null for non-matching date or invalid input', () => {
  assert.equal(newestBatchForDate({ batches: [{ batch_id: 'x', date: '2026-01-01' }] }, '2026-12-12'), null);
  assert.equal(newestBatchForDate(null, '2026-12-12'), null);
  assert.equal(newestBatchForDate({}, '2026-12-12'), null);
});

// --- batchProgressText ---

test('batchProgressText returns Idle for null', () => {
  assert.equal(batchProgressText(null), 'Idle');
});

test('batchProgressText returns Queued when total is 0 and status queued', () => {
  assert.equal(batchProgressText({ status: 'queued', total: 0, members: [] }), 'Queued');
});

test('batchProgressText returns Running when total is 0 and status running', () => {
  assert.equal(batchProgressText({ status: 'running', total: 0, members: [] }), 'Running');
});

test('batchProgressText returns summary line when total > 0', () => {
  const batch = { status: 'running', total: 4, members: [
    { profile: 'a', session_id: '1', status: 'completed' },
    { profile: 'a', session_id: '2', status: 'failed' },
    { profile: 'a', session_id: '3', status: 'skipped_current' },
    { profile: 'a', session_id: '4', status: 'running' }
  ] };
  assert.equal(batchProgressText(batch), '3/4 finished \u2014 1 completed, 1 failed, 1 skipped');
});

// --- rollupTextOf ---

test('rollupTextOf returns decoded and sanitized overall_recap', () => {
  const detail = { exists: true, data: { overall_recap: 'Hello &amp; welcome' } };
  assert.equal(rollupTextOf(detail), 'Hello & welcome');
});

test('rollupTextOf returns empty for missing data', () => {
  assert.equal(rollupTextOf(null), '');
  assert.equal(rollupTextOf(undefined), '');
  assert.equal(rollupTextOf({}), '');
  assert.equal(rollupTextOf({ data: null }), '');
  assert.equal(rollupTextOf({ data: {} }), '');
  assert.equal(rollupTextOf({ data: { overall_recap: '' } }), '');
});

test('rollupTextOf strips control characters', () => {
  const detail = { data: { overall_recap: 'a\x00b' } };
  assert.equal(rollupTextOf(detail), 'ab');
});

// --- currentSummaryCount ---

test('currentSummaryCount counts exists && !stale sessions', () => {
  const sessions = [
    { summary_status: { exists: true, stale: false } },
    { summary_status: { exists: true, stale: true } },
    { summary_status: { exists: false, stale: false } },
    { summary_status: { exists: true, stale: false } }
  ];
  assert.equal(currentSummaryCount(sessions), 2);
});

test('currentSummaryCount returns 0 for non-array or empty', () => {
  assert.equal(currentSummaryCount(null), 0);
  assert.equal(currentSummaryCount(undefined), 0);
  assert.equal(currentSummaryCount([]), 0);
  assert.equal(currentSummaryCount('string'), 0);
});

test('currentSummaryCount tolerates missing summary_status', () => {
  const sessions = [
    { summary_status: null },
    {},
    { summary_status: { exists: true, stale: false } }
  ];
  assert.equal(currentSummaryCount(sessions), 1);
});

// --- rollupButtonLabel ---

test('rollupButtonLabel returns correct label for each state', () => {
  assert.equal(rollupButtonLabel(false, false), 'Generate daily roll-up');
  assert.equal(rollupButtonLabel(true, true), 'Regenerate stale roll-up');
  assert.equal(rollupButtonLabel(true, false), 'Force regenerate roll-up');
});

// --- rollupCoverage ---

test('rollupCoverage uses data.coverage when available', () => {
  const detail = { exists: true, data: { coverage: { included: 3, active: 5 } } };
  assert.deepEqual(rollupCoverage(detail, 2, 4), { included: 3, active: 5 });
});

test('rollupCoverage falls back to summaryCount/activeCount', () => {
  const detail = { exists: true, data: {} };
  assert.deepEqual(rollupCoverage(detail, 2, 7), { included: 2, active: 7 });
});

test('rollupCoverage falls back for null detail', () => {
  assert.deepEqual(rollupCoverage(null, 3, 5), { included: 3, active: 5 });
});

test('rollupCoverage falls back when detail does not exist', () => {
  assert.deepEqual(rollupCoverage({ exists: false, data: null }, 1, 2), { included: 1, active: 2 });
});

test('rollupCoverage coerces string numbers', () => {
  const detail = { exists: true, data: { coverage: { included: '4', active: '6' } } };
  assert.deepEqual(rollupCoverage(detail, 0, 0), { included: 4, active: 6 });
});

// --- shortDateLabel ---

test('shortDateLabel formats YYYY-MM-DD without timezone off-by-one', () => {
  assert.equal(shortDateLabel('2026-12-12'), 'Dec 12')
  assert.equal(shortDateLabel('2026-01-01'), 'Jan 1')
  assert.equal(shortDateLabel('2026-12-31'), 'Dec 31')
  assert.equal(MONTH_SHORT.length, 12)
})

test('shortDateLabel returns empty for missing and passes through odd input', () => {
  assert.equal(shortDateLabel(''), '')
  assert.equal(shortDateLabel(null), '')
  assert.equal(shortDateLabel(undefined), '')
  assert.equal(shortDateLabel('not-a-date'), 'not-a-date')
  assert.equal(shortDateLabel('2026-13-01'), '2026-13-01')
})

// --- aggregateMemberKey ---

test('aggregateMemberKey encodes profile and session_id', () => {
  assert.equal(aggregateMemberKey('default', 'abc-123'), 'default/abc-123')
  assert.equal(aggregateMemberKey('my profile', 'id/1'), 'my%20profile/id%2F1')
  assert.equal(aggregateMemberKey(null, undefined), '/')
})

// --- partitionSessions ---

test('partitionSessions places an aggregate at its earliest on-day member position', () => {
  const sessions = [
    { profile: 'p', session_id: 's1', title: 'One' },
    { profile: 'p', session_id: 's2', title: 'Two' },
    { profile: 'p', session_id: 's3', title: 'Three' },
    { profile: 'p', session_id: 's4', title: 'Four' }
  ]
  const aggregates = [{
    aggregate_id: 'a1',
    members: [
      { profile: 'p', session_id: 's3', on_selected_day: true },
      { profile: 'p', session_id: 's1', on_selected_day: true },
      { profile: 'p', session_id: 's9', on_selected_day: false }
    ]
  }]
  const { items } = partitionSessions(sessions, aggregates)
  assert.deepEqual(items.map(i => i.type), ['aggregate', 'session', 'session'])
  assert.equal(items[0].aggregate.aggregate_id, 'a1')
  assert.deepEqual(items[0].daySessions.map(s => s.session_id), ['s1', 's3'])
  assert.equal(items[1].session.session_id, 's2')
  assert.equal(items[2].session.session_id, 's4')
})

test('partitionSessions never duplicates members as top-level sessions', () => {
  const sessions = [
    { profile: 'p', session_id: 's1' },
    { profile: 'p', session_id: 's2' }
  ]
  const aggregates = [{
    aggregate_id: 'a1',
    members: [
      { profile: 'p', session_id: 's1', on_selected_day: true },
      { profile: 'p', session_id: 's2', on_selected_day: true }
    ]
  }]
  const { items } = partitionSessions(sessions, aggregates)
  assert.equal(items.length, 1)
  assert.equal(items[0].type, 'aggregate')
  assert.equal(items[0].daySessions.length, 2)
})

test('partitionSessions ignores off-day members and still renders aggregates with zero on-day sessions', () => {
  const sessions = [
    { profile: 'p', session_id: 's1' },
    { profile: 'p', session_id: 's2' }
  ]
  const aggregates = [
    { aggregate_id: 'a1', members: [{ profile: 'p', session_id: 'sX', on_selected_day: true }] },
    { aggregate_id: 'a2', members: [{ profile: 'p', session_id: 'sY', on_selected_day: false }] }
  ]
  const { items } = partitionSessions(sessions, aggregates)
  assert.deepEqual(items.map(i => (i.type === 'aggregate' ? i.aggregate.aggregate_id : i.session.session_id)),
    ['s1', 's2', 'a1', 'a2'])
  const a1 = items.find(i => i.type === 'aggregate' && i.aggregate.aggregate_id === 'a1')
  assert.deepEqual(a1.daySessions, [])
  const a2 = items.find(i => i.type === 'aggregate' && i.aggregate.aggregate_id === 'a2')
  assert.deepEqual(a2.daySessions, [])
})

test('partitionSessions tolerates invalid input', () => {
  assert.deepEqual(partitionSessions(null, null).items, [])
  assert.deepEqual(partitionSessions(undefined, undefined).items, [])
  assert.deepEqual(partitionSessions([], []).items, [])
  assert.deepEqual(partitionSessions([null], [{ aggregate_id: 'a', members: null }]).items, [
    { type: 'aggregate', aggregate: { aggregate_id: 'a', members: null }, daySessions: [] }
  ])
})

// --- normalizeSequenceTitle / suggestAggregateTitle ---

test('normalizeSequenceTitle strips conservative trailing sequence suffixes', () => {
  assert.equal(normalizeSequenceTitle('Deploy Chat Part 2'), 'Deploy Chat')
  assert.equal(normalizeSequenceTitle('Deploy Chat - 3'), 'Deploy Chat')
  assert.equal(normalizeSequenceTitle('Deploy Chat 2 of 5'), 'Deploy Chat')
  assert.equal(normalizeSequenceTitle('Deploy Chat (4)'), 'Deploy Chat')
  assert.equal(normalizeSequenceTitle('Deploy Chat'), 'Deploy Chat')
  assert.equal(normalizeSequenceTitle(''), '')
})

test('suggestAggregateTitle returns the exact shared title', () => {
  assert.equal(suggestAggregateTitle(['Deploy Chat', 'Deploy Chat', 'Deploy Chat'], '2026-12-12'), 'Deploy Chat')
})

test('suggestAggregateTitle uses the common base when only sequence suffixes differ', () => {
  assert.equal(suggestAggregateTitle(['Deploy Chat Part 1', 'Deploy Chat Part 2'], '2026-12-12'), 'Deploy Chat')
  assert.equal(suggestAggregateTitle(['Deploy Chat 1 of 3', 'Deploy Chat (2)'], '2026-12-12'), 'Deploy Chat')
})

test('suggestAggregateTitle falls back to the first non-auto title', () => {
  assert.equal(
    suggestAggregateTitle(['Session 20261212_103000_abc123', 'Deploy Chat', 'Refactor Chat'], '2026-12-12'),
    'Deploy Chat'
  )
})

test('suggestAggregateTitle falls back to the combined date label', () => {
  assert.equal(
    suggestAggregateTitle(['Session 20261212_103000_abc123', 'Session 20261213_090000_def456'], '2026-12-12'),
    'Combined session for 2026-12-12'
  )
  assert.equal(suggestAggregateTitle([], '2026-12-12'), 'Combined session for 2026-12-12')
  assert.equal(suggestAggregateTitle(null, '2026-12-12'), 'Combined session for 2026-12-12')
})

test('suggestAggregateTitle ignores blank titles', () => {
  assert.equal(suggestAggregateTitle(['  ', 'Deploy Chat', '  '], '2026-12-12'), 'Deploy Chat')
})

// --- buildAggregateRequest ---

test('buildAggregateRequest keeps session order and defaults', () => {
  const sessions = [
    { profile: 'a', session_id: '1' },
    { profile: 'b', session_id: '2' },
    { profile: 'c', session_id: '3' }
  ]
  const keys = { 'b/2': true, 'a/1': true }
  const body = buildAggregateRequest('  Deploy Chat  ', sessions, keys, true, null)
  assert.equal(body.title, 'Deploy Chat')
  assert.deepEqual(body.members, [
    { profile: 'a', session_id: '1' },
    { profile: 'b', session_id: '2' }
  ])
  assert.equal(body.include_chain, true)
  assert.equal(body.force_regenerate, false)
  assert.equal(Object.prototype.hasOwnProperty.call(body, 'aggregate_id'), false)
})

test('buildAggregateRequest targets an existing aggregate with force_regenerate', () => {
  const body = buildAggregateRequest('T', [{ profile: 'a', session_id: '1' }], { 'a/1': true }, false, 'agg-9')
  assert.equal(body.aggregate_id, 'agg-9')
  assert.equal(body.force_regenerate, true)
  assert.equal(body.include_chain, false)
})

// --- aggregateSpanText ---

test('aggregateSpanText renders a multi-day span', () => {
  const aggregate = {
    member_count: 5,
    span: { first: '2026-12-12', last: '2026-12-13' },
    active_dates: ['2026-12-12', '2026-12-13']
  }
  assert.equal(aggregateSpanText(aggregate), 'Dec 12 \u2013 Dec 13 \u00b7 5 sessions')
})

test('aggregateSpanText renders a single-day span and singular session', () => {
  const aggregate = { member_count: 1, span: { first: '2026-12-12', last: '2026-12-12' } }
  assert.equal(aggregateSpanText(aggregate), 'Dec 12 \u00b7 1 session')
})

test('aggregateSpanText falls back to active_dates and member list', () => {
  assert.equal(aggregateSpanText({ member_count: 2, active_dates: ['2026-12-14', '2026-12-12'] }), 'Dec 12 \u2013 Dec 14 \u00b7 2 sessions')
  assert.equal(aggregateSpanText({ member_count: 2, active_dates: ['2026-12-12'] }), 'Dec 12 \u00b7 2 sessions')
  assert.equal(aggregateSpanText({ members: [{}, {}, {}] }), '3 sessions')
  assert.equal(aggregateSpanText(null), '0 sessions')
})

// --- aggregateButtonLabel / aggregateStaleText / canCombine ---

test('aggregateButtonLabel returns the correct label per state', () => {
  assert.equal(aggregateButtonLabel(false, false), 'Generate Super Session summary')
  assert.equal(aggregateButtonLabel(true, true), 'Regenerate (stale)')
  assert.equal(aggregateButtonLabel(true, false), 'Regenerate')
})

test('aggregateStaleText describes each known reason plus a generic fallback', () => {
  assert.match(aggregateStaleText('member_changed'), /new activity/)
  assert.match(aggregateStaleText('member_missing'), /no longer available/)
  assert.match(aggregateStaleText('chain_changed'), /different set of sessions/)
  assert.equal(aggregateStaleText('unknown'), 'The grouped sessions changed after this summary was generated.')
  assert.equal(aggregateStaleText(null), 'The grouped sessions changed after this summary was generated.')
})

test('canCombine allows one session with the chain and requires two without', () => {
  assert.equal(canCombine(1, true), true)
  assert.equal(canCombine(0, true), false)
  assert.equal(canCombine(1, false), false)
  assert.equal(canCombine(2, false), true)
  assert.equal(canCombine('3', false), true)
  assert.equal(canCombine(undefined, true), false)
})

// --- keyPointsOf ---

test('keyPointsOf decodes entities, sanitizes and drops blanks', () => {
  const detail = { data: { key_points: ['Ship &amp; deploy', 'a\x00b', '', null] } };
  assert.deepEqual(keyPointsOf(detail), ['Ship & deploy', 'ab']);
})

test('keyPointsOf returns empty for missing data', () => {
  assert.deepEqual(keyPointsOf(null), []);
  assert.deepEqual(keyPointsOf({}), []);
  assert.deepEqual(keyPointsOf({ data: { key_points: 'nope' } }), []);
})

// --- describeAggregateError ---

test('describeAggregateError names the conflicting Super Session on 409 overlap', () => {
  const body = { error: 'aggregate_overlap', aggregate_id: 'agg-7f3', message: 'Session is already grouped' };
  const text = describeAggregateError(409, body);
  assert.match(text, /agg-7f/);
  assert.match(text, /Regenerate or ungroup/i);
})

test('describeAggregateError handles 409 overlap without an id and concurrent_request', () => {
  assert.match(describeAggregateError(409, { error: 'aggregate_overlap' }), /Another Super Session/)
  assert.match(describeAggregateError(409, { error: 'concurrent_request', message: 'ignored' }), /already running/)
})

test('describeAggregateError handles 400, 404 and 503', () => {
  assert.match(describeAggregateError(400, { error: 'invalid_request', message: 'title must be 1..120 characters' }), /title must be 1\.\.120/)
  assert.equal(describeAggregateError(400, { error: 'aggregate_summary_already_exists', message: 'x' }),
    'That Super Session already has a summary. Use Regenerate on its card instead.')
  assert.match(describeAggregateError(404, { error: 'session_not_found', message: 'Session abc not found' }), /Session abc not found/)
  assert.match(describeAggregateError(503, 'Worker capacity is full'), /capacity/)
})

test('describeAggregateError falls back for unknown or missing status', () => {
  assert.equal(describeAggregateError(0, null), 'Super Session request failed.')
  assert.equal(describeAggregateError(undefined, undefined), 'Super Session request failed.')
  assert.equal(describeAggregateError(500, ''), 'Super Session request failed.')
})

test('describeAggregateError sanitizes message text', () => {
  assert.equal(describeAggregateError(400, { message: 'bad\x00title' }), 'badtitle')
})

// --- applyVisibilityFilter ---

test('applyVisibilityFilter drops hidden ungrouped sessions but keeps grouped members', () => {
  const items = [
    { type: 'session', session: { profile: 'p', session_id: 's1' } },
    { type: 'aggregate', aggregate: { aggregate_id: 'a1' }, daySessions: [
      { profile: 'p', session_id: 's2' },
      { profile: 'p', session_id: 's3' }
    ] },
    { type: 'session', session: { profile: 'p', session_id: 's4' } }
  ]
  const visible = [
    { profile: 'p', session_id: 's1' },
    { profile: 'p', session_id: 's2' }
  ]
  const result = applyVisibilityFilter(items, visible)
  assert.deepEqual(result.map(i => i.type), ['session', 'aggregate'])
  assert.equal(result[0].session.session_id, 's1')
  assert.equal(result[1].aggregate.aggregate_id, 'a1')
  assert.deepEqual(result[1].daySessions.map(s => s.session_id), ['s2', 's3'])
})

test('applyVisibilityFilter keeps aggregate with zero on-day members and preserves order', () => {
  const items = [
    { type: 'aggregate', aggregate: { aggregate_id: 'a1' }, daySessions: [] },
    { type: 'session', session: { profile: 'p', session_id: 's1' } },
    { type: 'aggregate', aggregate: { aggregate_id: 'a2' }, daySessions: [{ profile: 'p', session_id: 's9' }] },
    { type: 'session', session: { profile: 'p', session_id: 's2' } }
  ]
  const visible = [{ profile: 'p', session_id: 's1' }, { profile: 'p', session_id: 's9' }]
  const result = applyVisibilityFilter(items, visible)
  assert.deepEqual(result.map(i => (i.type === 'aggregate' ? i.aggregate.aggregate_id : i.session.session_id)),
    ['a1', 's1', 'a2'])
})

test('applyVisibilityFilter tolerates invalid input', () => {
  assert.deepEqual(applyVisibilityFilter(null, null), [])
  assert.deepEqual(applyVisibilityFilter(undefined, undefined), [])
  assert.deepEqual(applyVisibilityFilter([null], []), [])
})

// --- countVisibilityItems ---

test('countVisibilityItems counts ungrouped visible plus on-day members and hidden remainder', () => {
  const items = [
    { type: 'session', session: { profile: 'p', session_id: 's1' } },
    { type: 'aggregate', aggregate: { aggregate_id: 'a1' }, daySessions: [
      { profile: 'p', session_id: 's2' },
      { profile: 'p', session_id: 's3' }
    ] }
  ]
  assert.deepEqual(countVisibilityItems(items, 5), { shown: 3, hidden: 2, ungrouped: 1, grouped: 2 })
})

test('countVisibilityItems never reports negative hidden counts', () => {
  const items = [
    { type: 'aggregate', aggregate: { aggregate_id: 'a1' }, daySessions: [{}, {}, {}] }
  ]
  assert.deepEqual(countVisibilityItems(items, 1), { shown: 3, hidden: 0, ungrouped: 0, grouped: 3 })
})

test('countVisibilityItems tolerates invalid input', () => {
  assert.deepEqual(countVisibilityItems(null, null), { shown: 0, hidden: 0, ungrouped: 0, grouped: 0 })
  assert.deepEqual(countVisibilityItems(undefined, undefined), { shown: 0, hidden: 0, ungrouped: 0, grouped: 0 })
})

// --- parseErrorJsonObject ---

test('parseErrorJsonObject extracts the first balanced object, ignoring prefix and trailing text', () => {
  assert.deepEqual(parseErrorJsonObject('400: {"detail":{"error":"x","message":"y"}}'), { detail: { error: 'x', message: 'y' } })
  assert.deepEqual(parseErrorJsonObject('400 {"a":1}'), { a: 1 })
  assert.deepEqual(parseErrorJsonObject('{"a":1} trailing text'), { a: 1 })
  assert.deepEqual(parseErrorJsonObject('{"a":"b}c"}'), { a: 'b}c' })
  assert.deepEqual(parseErrorJsonObject('{"a":{"b":2}}'), { a: { b: 2 } })
})

test('parseErrorJsonObject returns null for non-JSON, malformed, or non-string input', () => {
  assert.equal(parseErrorJsonObject('plain text'), null)
  assert.equal(parseErrorJsonObject('Request failed'), null)
  assert.equal(parseErrorJsonObject('{unclosed'), null)
  assert.equal(parseErrorJsonObject('{bad json}'), null)
  assert.equal(parseErrorJsonObject(null), null)
  assert.equal(parseErrorJsonObject(undefined), null)
  assert.equal(parseErrorJsonObject(123), null)
})

// --- errorStatusOf ---

test('errorStatusOf prefers numeric fields then recovers a leading 3-digit code', () => {
  assert.equal(errorStatusOf({ status: 409 }), 409)
  assert.equal(errorStatusOf({ statusCode: 404 }), 404)
  assert.equal(errorStatusOf({ response: { status: 503 } }), 503)
  assert.equal(errorStatusOf({ message: '400: {"detail":"x"}' }), 400)
  assert.equal(errorStatusOf({ message: '404 not found' }), 404)
  assert.equal(errorStatusOf({ message: 'Request failed' }), 0)
  assert.equal(errorStatusOf('500 boom'), 500)
  assert.equal(errorStatusOf(null), 0)
  assert.equal(errorStatusOf(undefined), 0)
  assert.equal(errorStatusOf({}), 0)
})

// --- errorBodyOf ---

test('errorBodyOf parses JSON embedded in err.message and unwraps detail object', () => {
  const err = { message: '400: {"detail":{"error":"aggregate_summary_already_exists","message":"Aggregate summary already exists; set force_regenerate=true"}}' }
  const body = errorBodyOf(err)
  assert.equal(typeof body, 'object')
  assert.equal(body.error, 'aggregate_summary_already_exists')
  assert.equal(body.message, 'Aggregate summary already exists; set force_regenerate=true')
})

test('errorBodyOf unwraps detail-as-string and bare JSON messages', () => {
  assert.equal(errorBodyOf({ message: '404: {"detail":"Aggregate not found"}' }), 'Aggregate not found')
  assert.deepEqual(errorBodyOf({ message: '{"error":"concurrent_request","message":"busy"}' }), { error: 'concurrent_request', message: 'busy' })
})

test('errorBodyOf prefers structured body fields over message', () => {
  assert.deepEqual(errorBodyOf({ body: { detail: { error: 'invalid_request', message: 'bad title' } }, message: '400: {}' }), { error: 'invalid_request', message: 'bad title' })
  assert.equal(errorBodyOf({ detail: 'plain detail' }), 'plain detail')
  assert.equal(errorBodyOf({ response: { data: '{"detail":"data detail"}' } }), 'data detail')
})

test('errorBodyOf falls back to plain text and tolerates garbage', () => {
  assert.equal(errorBodyOf({ message: 'Request failed' }), 'Request failed')
  assert.equal(errorBodyOf('some error string'), 'some error string')
  assert.equal(errorBodyOf({ message: '{"unclosed' }), '{"unclosed')
  assert.equal(errorBodyOf(null), '')
  assert.equal(errorBodyOf(undefined), '')
  assert.equal(errorBodyOf({}), '')
})

// --- describeAggregateError: unambiguous codes regardless of status ---

test('describeAggregateError maps error kinds regardless of HTTP status', () => {
  assert.equal(describeAggregateError(0, { error: 'aggregate_summary_already_exists', message: 'x' }),
    'That Super Session already has a summary. Use Regenerate on its card instead.')
  assert.equal(describeAggregateError(500, { error: 'aggregate_summary_already_exists' }),
    'That Super Session already has a summary. Use Regenerate on its card instead.')
  assert.equal(describeAggregateError(0, { error: 'aggregate_dissolved' }),
    'That Super Session was ungrouped and no longer exists.')
  assert.match(describeAggregateError(200, { error: 'aggregate_overlap', aggregate_id: 'agg-1' }), /agg-1/)
  assert.match(describeAggregateError(400, { error: 'concurrent_request' }), /already running/)
  assert.match(describeAggregateError(0, { error: 'session_not_found', message: 'Session abc not found' }), /Session abc not found/)
  assert.equal(describeAggregateError(0, { error: 'invalid_request', message: 'title must be 1..120 characters' }), 'title must be 1..120 characters')
})

test('describeAggregateError shows a generic HTTP line for an object body without a usable message', () => {
  assert.equal(describeAggregateError(502, { nothing: true }), 'Super Session request failed (HTTP 502).')
  assert.equal(describeAggregateError(0, {}), 'Super Session request failed (HTTP 0).')
})

// --- plugin.js lint assertions ---

test('plugin.js has no jsx 3rd-arg-as-children bug ({ key: X }, X) and no hex colour literals', () => {
  const bugPattern = /\{ key: (m|t) \}, \1\)/
  assert.ok(!bugPattern.test(src), 'no jsx(..., { key: m }, m) or { key: t }, t) missing children')
  const hexPattern = /#[0-9a-fA-F]{3,8}/
  assert.ok(!hexPattern.test(src), 'no hardcoded hex colour literals in plugin.js')
})
