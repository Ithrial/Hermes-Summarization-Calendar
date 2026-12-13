import { ROUTES_AREA, SIDEBAR_NAV_AREA, useQuery, useMutation, useQueryClient, EmptyState, ErrorState, Button, host } from '@hermes/plugin-sdk'
import { useState, useEffect, useRef } from 'react'
import { jsx, jsxs } from 'react/jsx-runtime'

// ==== pure-helpers:start ====
var CHICAGO_TZ = 'America/Chicago';

function getChicagoNow() {
  var formatter = new Intl.DateTimeFormat('en-US', {
    timeZone: CHICAGO_TZ,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit'
  });
  var parts = formatter.formatToParts(new Date());
  var vals = {};
  for (var i = 0; i < parts.length; i++) {
    vals[parts[i].type] = parseInt(parts[i].value, 10);
  }
  return { year: vals.year, month: vals.month - 1, day: vals.day };
}

function formatDate(year, month, day) {
  var m = String(month + 1).padStart(2, '0');
  var d = String(day).padStart(2, '0');
  return year + '-' + m + '-' + d;
}

function parseDate(str) {
  var p = str.split('-');
  return { year: parseInt(p[0], 10), month: parseInt(p[1], 10) - 1, day: parseInt(p[2], 10) };
}

function getDaysInMonth(year, month) {
  return new Date(year, month + 1, 0).getDate();
}

function getFirstDayOfWeek(year, month) {
  var dow = new Date(year, month, 1).getDay();
  return (dow + 6) % 7;
}

function buildCalendarGrid(year, month) {
  var daysInMonth = getDaysInMonth(year, month);
  var firstDow = getFirstDayOfWeek(year, month);
  var prevMonth = month === 0 ? 11 : month - 1;
  var prevYear = month === 0 ? year - 1 : year;
  var nextMonth = month === 11 ? 0 : month + 1;
  var nextYear = month === 11 ? year + 1 : year;
  var daysInPrev = getDaysInMonth(prevYear, prevMonth);

  var cells = [];
  for (var i = 0; i < firstDow; i++) {
    cells.push({ day: daysInPrev - firstDow + 1 + i, month: prevMonth, year: prevYear, current: false });
  }
  for (var d = 1; d <= daysInMonth; d++) {
    cells.push({ day: d, month: month, year: year, current: true });
  }
  var remaining = Math.ceil(cells.length / 7) * 7 - cells.length;
  for (var next = 0; next < remaining; next++) {
    cells.push({ day: 1 + next, month: nextMonth, year: nextYear, current: false });
  }
  return cells;
}

var MONTH_NAMES = [
  'January', 'February', 'March', 'April', 'May', 'June',
  'July', 'August', 'September', 'October', 'November', 'December'
];

var WEEKDAY_SHORT = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];

function monthTitle(year, month) {
  return MONTH_NAMES[month] + ' ' + year;
}

function sanitize(str) {
  if (typeof str !== 'string') return '';
  return str.replace(/[\x00-\x1f\x7f-\x9f]/g, '');
}

function truncate(str, maxLen) {
  if (!str || str.length <= maxLen) return str;
  return str.substring(0, maxLen) + '\u2026';
}

var AUTO_TITLED_SESSION_RE = /^Session \d{8}_\d{6}_[A-Za-z0-9_-]+$/;

function isAutoTitledSession(title) {
  return typeof title === 'string' && AUTO_TITLED_SESSION_RE.test(title);
}

function getVisibleSessions(sessions, showAutoTitled) {
  if (!Array.isArray(sessions)) return [];
  if (showAutoTitled !== false) return sessions.slice();
  return sessions.filter(function (session) {
    return !isAutoTitledSession(session && session.title);
  });
}

function sessionKey(session, dateStr) {
  return encodeURIComponent(String(dateStr || '')) + '/' +
    encodeURIComponent(String(session.profile || '')) + '/' +
    encodeURIComponent(String(session.session_id || ''));
}

var JOB_POLL_MAX_ATTEMPTS = 180;

function evaluatePoll(data, previousVersion, attempt, maxAttempts) {
  var job = data.job_status || null;
  if (job && job.status === 'failed') {
    return { state: 'failed', error: sanitize(job.error || 'Generation failed') };
  }
  var currentVersion = data.meta && data.meta.version_id;
  var newVersion = !previousVersion || currentVersion !== previousVersion;
  var jobComplete = !job || job.status === 'completed';
  if (data.exists && newVersion && jobComplete) {
    return { state: 'done' };
  }
  if (attempt >= maxAttempts) {
    return { state: 'timeout', error: 'Generation timed out after ' + maxAttempts + ' attempts' };
  }
  return { state: 'continue' };
}

function nextPollDelay(attempt) {
  return Math.min(2000 * Math.pow(2, attempt), 15000);
}

var HTML_ENTITY_RE = /&(?:amp|lt|gt|quot|apos|#x([0-9a-fA-F]+)|#(\d+));/g;

function decodeHtmlEntities(str) {
  if (typeof str !== 'string') return '';
  return str.replace(HTML_ENTITY_RE, function (match, hex, dec) {
    if (hex !== undefined) {
      var cp = parseInt(hex, 16);
      if (cp >= 0 && cp <= 0x10FFFF && !(cp >= 0xD800 && cp <= 0xDFFF)) {
        return String.fromCodePoint(cp);
      }
      return match;
    }
    if (dec !== undefined) {
      var dp = parseInt(dec, 10);
      if (dp >= 0 && dp <= 0x10FFFF && !(dp >= 0xD800 && dp <= 0xDFFF)) {
        return String.fromCodePoint(dp);
      }
      return match;
    }
    if (match === '&amp;') return '&';
    if (match === '&lt;') return '<';
    if (match === '&gt;') return '>';
    if (match === '&quot;') return '"';
    if (match === '&apos;') return '\'';
    return match;
  });
}

function summaryTextOf(detail) {
  var raw = (detail && detail.data && detail.data.summary) || '';
  return sanitize(decodeHtmlEntities(raw));
}

function describeVersions(versions, currentVersionId) {
  if (!Array.isArray(versions)) return [];
  var seen = {};
  var valid = [];
  for (var i = 0; i < versions.length; i++) {
    var v = versions[i];
    if (!v || typeof v.version_id !== 'string') continue;
    if (seen[v.version_id]) continue;
    seen[v.version_id] = true;
    valid.push(v);
  }
  var n = valid.length;
  var result = [];
  for (var j = 0; j < n; j++) {
    result.push({
      versionId: valid[j].version_id,
      generatedAt: typeof valid[j].generated_at === 'string' ? valid[j].generated_at : '',
      isCurrent: valid[j].version_id === currentVersionId,
      ordinal: n - j
    });
  }
  return result;
}

function shouldShowVersions(versions) {
  return describeVersions(versions, null).length >= 2;
}

function batchSelectionKey(dateStr, session) {
  return encodeURIComponent(String(dateStr || '')) + '/' +
    encodeURIComponent(String(session.profile || '')) + '/' +
    encodeURIComponent(String(session.session_id || ''));
}

function buildBatchRequest(dateStr, sessions, selectedKeys, regenerateCurrent) {
  var resultSessions = [];
  for (var i = 0; i < sessions.length; i++) {
    var s = sessions[i];
    var key = batchSelectionKey(dateStr, s);
    if (selectedKeys.hasOwnProperty(key)) {
      resultSessions.push({ profile: s.profile, session_id: s.session_id });
    }
  }
  return { sessions: resultSessions, regenerate_current: !!regenerateCurrent };
}

function summarizeBatchProgress(batch) {
  var total = 0, finished = 0, completed = 0, failed = 0, skipped = 0, active = 0;
  if (!batch || !Array.isArray(batch.members)) {
    return { total: 0, finished: 0, completed: 0, failed: 0, skipped: 0, active: 0 };
  }
  for (var i = 0; i < batch.members.length; i++) {
    var m = batch.members[i];
    if (!m || !m.session_id || !m.profile) continue;
    total++;
    var status = (m.status || '').toLowerCase();
    if (status === 'completed' || status === 'partial' || status === 'failed') {
      finished++;
      if (status === 'completed') completed++;
      else if (status === 'failed') failed++;
      else if (status === 'partial') completed++;
    } else if (status === 'skipped_current' || status === 'skipped_running') {
      finished++;
      skipped++;
    } else {
      active++;
    }
  }
  return { total: total, finished: finished, completed: completed, failed: failed, skipped: skipped, active: active };
}

function batchMemberStatusMap(dateStr, batch) {
  var map = {};
  if (!batch || !Array.isArray(batch.members)) return map;
  for (var i = 0; i < batch.members.length; i++) {
    var m = batch.members[i];
    if (!m || !m.session_id || !m.profile) continue;
    map[batchSelectionKey(dateStr, m)] = m.status || 'unknown';
  }
  return map;
}

function isBatchLocked(batchStatus) {
  if (!batchStatus || !batchStatus.status) return false;
  var status = String(batchStatus.status).toLowerCase();
  return status === 'queued' || status === 'running';
}

function newestBatchForDate(response, dateStr) {
  if (!response || !Array.isArray(response.batches)) return null;
  for (var i = 0; i < response.batches.length; i++) {
    var b = response.batches[i];
    if (!b || !b.date) continue;
    var batchDate = String(b.date).split('T')[0];
    if (batchDate === dateStr) return b;
  }
  return null;
}

function batchProgressText(batchStatus) {
  if (!batchStatus) return 'Idle';
  var p = summarizeBatchProgress(batchStatus);
  var totalP = Number(batchStatus.total || p.total || 0);
  if (totalP > 0) {
    return p.finished + '/' + totalP + ' finished \u2014 ' + p.completed + ' completed, ' + p.failed + ' failed, ' + p.skipped + ' skipped';
  }
  var status = String(batchStatus.status || '').toLowerCase();
  if (status === 'queued') return 'Queued';
  if (status === 'running') return 'Running';
  return 'Idle';
}

function rollupTextOf(detail) {
  var raw = (detail && detail.data && detail.data.overall_recap) || '';
  return sanitize(decodeHtmlEntities(raw));
}

function currentSummaryCount(sessions) {
  if (!Array.isArray(sessions)) return 0;
  var count = 0;
  for (var i = 0; i < sessions.length; i++) {
    var s = sessions[i];
    var status = s && s.summary_status;
    if (status && status.exists && !status.stale) count++;
  }
  return count;
}

function rollupButtonLabel(exists, stale) {
  if (!exists) return 'Generate daily roll-up';
  if (stale) return 'Regenerate stale roll-up';
  return 'Force regenerate roll-up';
}

function rollupCoverage(detail, summaryCount, activeCount) {
  var data = detail && detail.exists && detail.data ? detail.data : {};
  var coverage = data.coverage || {};
  return {
    included: Number(coverage.included != null ? coverage.included : (summaryCount || 0)),
    active: Number(coverage.active != null ? coverage.active : (activeCount || 0))
  };
}

var MONTH_SHORT = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

function aggregateMemberKey(profile, sessionId) {
  return encodeURIComponent(String(profile || '')) + '/' + encodeURIComponent(String(sessionId || ''));
}

function shortDateLabel(dateStr) {
  if (typeof dateStr !== 'string' || !dateStr) return '';
  var p = dateStr.split('-');
  if (p.length !== 3) return sanitize(dateStr);
  var m = parseInt(p[1], 10);
  var d = parseInt(p[2], 10);
  if (!isFinite(m) || !isFinite(d) || m < 1 || m > 12 || d < 1 || d > 31) return sanitize(dateStr);
  return MONTH_SHORT[m - 1] + ' ' + d;
}

function partitionSessions(sessions, aggregates) {
  var list = Array.isArray(sessions) ? sessions : [];
  var aggs = Array.isArray(aggregates) ? aggregates : [];
  var memberOwner = {};

  for (var a = 0; a < aggs.length; a++) {
    var members = (aggs[a] && Array.isArray(aggs[a].members)) ? aggs[a].members : [];
    for (var m = 0; m < members.length; m++) {
      var mem = members[m];
      if (!mem || !mem.on_selected_day) continue;
      var key = aggregateMemberKey(mem.profile, mem.session_id);
      if (!memberOwner.hasOwnProperty(key)) memberOwner[key] = a;
    }
  }

  var items = [];
  var aggregateItems = {};

  for (var i = 0; i < list.length; i++) {
    var s = list[i];
    if (!s) continue;
    var sKey = aggregateMemberKey(s.profile, s.session_id);
    if (memberOwner.hasOwnProperty(sKey)) {
      var idx = memberOwner[sKey];
      if (!aggregateItems.hasOwnProperty(idx)) {
        var item = { type: 'aggregate', aggregate: aggs[idx], daySessions: [] };
        aggregateItems[idx] = item;
        items.push(item);
      }
      aggregateItems[idx].daySessions.push(s);
    } else {
      items.push({ type: 'session', session: s });
    }
  }

  for (var j = 0; j < aggs.length; j++) {
    if (!aggregateItems.hasOwnProperty(j)) {
      items.push({ type: 'aggregate', aggregate: aggs[j], daySessions: [] });
    }
  }

  return { items: items };
}

function applyVisibilityFilter(items, visibleSessions) {
  var list = Array.isArray(items) ? items : [];
  var visible = Array.isArray(visibleSessions) ? visibleSessions : [];
  var visibleKeys = {};
  for (var i = 0; i < visible.length; i++) {
    var s = visible[i];
    if (!s) continue;
    visibleKeys[aggregateMemberKey(s.profile, s.session_id)] = true;
  }
  var result = [];
  for (var j = 0; j < list.length; j++) {
    var item = list[j];
    if (!item) continue;
    if (item.type === 'aggregate') {
      result.push(item);
      continue;
    }
    var key = item.session ? aggregateMemberKey(item.session.profile, item.session.session_id) : '';
    if (visibleKeys.hasOwnProperty(key)) result.push(item);
  }
  return result;
}

function countVisibilityItems(items, totalSessions) {
  var list = Array.isArray(items) ? items : [];
  var ungrouped = 0;
  var grouped = 0;
  for (var i = 0; i < list.length; i++) {
    var item = list[i];
    if (!item) continue;
    if (item.type === 'aggregate') {
      grouped += Array.isArray(item.daySessions) ? item.daySessions.length : 0;
    } else {
      ungrouped++;
    }
  }
  var shown = ungrouped + grouped;
  var total = Number(totalSessions) || 0;
  var hidden = total - shown;
  if (hidden < 0) hidden = 0;
  return { shown: shown, hidden: hidden, ungrouped: ungrouped, grouped: grouped };
}

var SEQUENCE_SUFFIX_PATTERNS = [
  /\s+part\s+\d+$/i,
  /\s+-\s*\d+$/,
  /\s+\d+\s+of\s+\d+$/i,
  /\s*\(\d+\)$/
];

function normalizeSequenceTitle(title) {
  var base = typeof title === 'string' ? title.trim() : '';
  var changed = true;
  while (changed) {
    changed = false;
    for (var i = 0; i < SEQUENCE_SUFFIX_PATTERNS.length; i++) {
      var next = base.replace(SEQUENCE_SUFFIX_PATTERNS[i], '').trim();
      if (next !== base) {
        base = next;
        changed = true;
      }
    }
  }
  return base;
}

function suggestAggregateTitle(titles, dateStr) {
  var list = Array.isArray(titles) ? titles : [];
  var cleaned = [];
  for (var i = 0; i < list.length; i++) {
    var t = typeof list[i] === 'string' ? list[i].trim() : '';
    if (t) cleaned.push(t);
  }

  if (cleaned.length > 0) {
    var shared = cleaned[0];
    var allSame = true;
    for (var j = 1; j < cleaned.length; j++) {
      if (cleaned[j] !== shared) { allSame = false; break; }
    }
    if (allSame) return shared;

    var base = normalizeSequenceTitle(cleaned[0]);
    var sameBase = base !== '';
    for (var k = 0; k < cleaned.length; k++) {
      if (normalizeSequenceTitle(cleaned[k]) !== base) { sameBase = false; break; }
    }
    if (sameBase) return base;

    for (var n = 0; n < cleaned.length; n++) {
      if (!isAutoTitledSession(cleaned[n])) return cleaned[n];
    }
  }

  return 'Combined session for ' + sanitize(String(dateStr || ''));
}

function buildAggregateRequest(title, sessions, selectedKeys, includeChain, aggregateId) {
  var list = Array.isArray(sessions) ? sessions : [];
  var members = [];
  for (var i = 0; i < list.length; i++) {
    var s = list[i];
    if (!s) continue;
    var key = aggregateMemberKey(s.profile, s.session_id);
    if (selectedKeys && selectedKeys.hasOwnProperty(key)) {
      members.push({ profile: s.profile, session_id: s.session_id });
    }
  }
  var body = {
    title: String(title || '').trim(),
    members: members,
    include_chain: !!includeChain,
    force_regenerate: !!aggregateId
  };
  if (aggregateId) body.aggregate_id = String(aggregateId);
  return body;
}

function aggregateSpanText(aggregate) {
  var a = aggregate || {};
  var dates = [];
  if (Array.isArray(a.active_dates)) {
    for (var i = 0; i < a.active_dates.length; i++) {
      if (typeof a.active_dates[i] === 'string' && a.active_dates[i]) dates.push(a.active_dates[i]);
    }
    dates.sort();
  }
  var span = a.span || {};
  var first = (typeof span.first === 'string' && span.first) ? span.first : (dates[0] || '');
  var last = (typeof span.last === 'string' && span.last) ? span.last : (dates[dates.length - 1] || '');

  var count = Number(a.member_count);
  if (!isFinite(count) || count < 0) count = Array.isArray(a.members) ? a.members.length : 0;
  var countText = count + (count === 1 ? ' session' : ' sessions');

  var firstLabel = shortDateLabel(first);
  var lastLabel = shortDateLabel(last);
  if (firstLabel && lastLabel && firstLabel !== lastLabel) {
    return firstLabel + ' \u2013 ' + lastLabel + ' \u00b7 ' + countText;
  }
  if (firstLabel) return firstLabel + ' \u00b7 ' + countText;
  return countText;
}

function aggregateButtonLabel(exists, stale) {
  if (!exists) return 'Generate Super Session summary';
  if (stale) return 'Regenerate (stale)';
  return 'Regenerate';
}

function aggregateStaleText(reason) {
  var r = typeof reason === 'string' ? reason : '';
  if (r === 'member_changed') return 'A grouped session has new activity since this summary was generated.';
  if (r === 'member_missing') return 'One of the grouped sessions is no longer available.';
  if (r === 'chain_changed') return 'The session chain now covers a different set of sessions.';
  return 'The grouped sessions changed after this summary was generated.';
}

function canCombine(selectedCount, includeChain) {
  var n = Number(selectedCount) || 0;
  return includeChain ? n >= 1 : n >= 2;
}

function keyPointsOf(detail) {
  var points = (detail && detail.data && Array.isArray(detail.data.key_points)) ? detail.data.key_points : [];
  var result = [];
  for (var i = 0; i < points.length; i++) {
    var raw = (points[i] == null) ? '' : String(points[i]);
    var text = sanitize(decodeHtmlEntities(raw));
    if (text) result.push(text);
  }
  return result;
}

function describeAggregateError(status, body) {
  var code = Number(status) || 0;
  var message = '';
  var errorKind = '';
  var otherId = '';
  var bodyIsObject = !!(body && typeof body === 'object');

  if (bodyIsObject) {
    if (typeof body.message === 'string') message = sanitize(body.message);
    if (typeof body.error === 'string') errorKind = body.error;
    if (typeof body.aggregate_id === 'string') otherId = sanitize(body.aggregate_id);
  } else if (typeof body === 'string') {
    message = sanitize(body);
  }

  if (errorKind === 'aggregate_overlap') {
    return otherId
      ? 'Another Super Session (id ' + otherId + ') already includes one of these sessions. Regenerate or ungroup that Super Session first.'
      : 'Another Super Session already includes one of these sessions. Regenerate or ungroup it first.';
  }
  if (errorKind === 'concurrent_request') {
    return 'A Super Session job is already running for this group, or the server is busy. Try again in a moment.';
  }
  if (errorKind === 'aggregate_summary_already_exists') {
    return 'That Super Session already has a summary. Use Regenerate on its card instead.';
  }
  if (errorKind === 'aggregate_dissolved') {
    return 'That Super Session was ungrouped and no longer exists.';
  }
  if (errorKind === 'session_not_found') {
    return message || 'That Super Session or one of its sessions was not found. It may have been removed.';
  }
  if (errorKind === 'invalid_request') {
    return message || 'Super Session request rejected: check the title and the selected sessions.';
  }

  if (code === 409) {
    return message || 'This Super Session request conflicts with another request. Try again.';
  }
  if (code === 400) {
    return message || 'Super Session request rejected: check the title and the selected sessions.';
  }
  if (code === 404) {
    return message || 'That Super Session or one of its sessions was not found. It may have been removed.';
  }
  if (code === 503) {
    return 'The summary service is at capacity. Try again in a few minutes.';
  }
  if (bodyIsObject) {
    return 'Super Session request failed (HTTP ' + code + ').';
  }
  return message || 'Super Session request failed.';
}

function parseErrorJsonObject(str) {
  if (typeof str !== 'string') return null;
  var idx = str.indexOf('{');
  if (idx === -1) return null;
  var depth = 0;
  var inStr = false;
  var esc = false;
  var end = -1;
  for (var i = idx; i < str.length; i++) {
    var ch = str.charAt(i);
    if (esc) { esc = false; continue; }
    if (ch === '\\') { if (inStr) esc = true; continue; }
    if (ch === '"') { inStr = !inStr; continue; }
    if (inStr) continue;
    if (ch === '{') depth++;
    else if (ch === '}') {
      depth--;
      if (depth === 0) { end = i; break; }
    }
  }
  if (end === -1) return null;
  try {
    var parsed = JSON.parse(str.slice(idx, end + 1));
    return (parsed && typeof parsed === 'object') ? parsed : null;
  } catch (e) {
    return null;
  }
}

function errorStatusOf(err) {
  if (!err) return 0;
  if (err.status != null) return Number(err.status) || 0;
  if (err.response && err.response.status != null) return Number(err.response.status) || 0;
  if (err.statusCode != null) return Number(err.statusCode) || 0;
  var msg = (typeof err.message === 'string') ? err.message : String(err);
  var m = /^\s*(\d{3})\b/.exec(msg);
  if (m) return Number(m[1]) || 0;
  return 0;
}

function errorBodyOf(err) {
  if (!err) return '';
  var candidates = [err.body, err.data, err.response && err.response.data, err.detail, err.message];
  for (var i = 0; i < candidates.length; i++) {
    var c = candidates[i];
    if (c && typeof c === 'object') {
      if (c.detail !== undefined && c.detail !== null) return c.detail;
      return c;
    }
    if (typeof c === 'string' && c) {
      var parsed = parseErrorJsonObject(c);
      if (parsed) {
        if (parsed.detail !== undefined && parsed.detail !== null) return parsed.detail;
        return parsed;
      }
      return c;
    }
  }
  if (typeof err === 'string') return err;
  if (typeof err.message === 'string' && err.message) return err.message;
  return '';
}
// ==== pure-helpers:end ====

var DOT_STYLE = { display: 'inline-block', width: '8px', height: '8px', borderRadius: '50%' };
var GRID_STYLE = { display: 'grid', gridTemplateColumns: 'repeat(7, minmax(0, 1fr))', gap: '4px' };
var BADGE_BASE = { display: 'inline-block', padding: '2px 6px', borderRadius: '4px', fontSize: '11px', fontWeight: 500, lineHeight: '1.4' };
var CARD_STYLE = { padding: '10px 12px', borderRadius: '6px', border: '1px solid var(--ui-stroke-secondary)', background: 'var(--ui-bg-card)', marginBottom: '8px' };

function ActivityDots({ sessionCount, hasRecap, recapStale }) {
  var dots = [];
  if (sessionCount > 0) {
    dots.push(jsx('span', { key: 'sess-dot', style: Object.assign({}, DOT_STYLE, { background: 'var(--ui-blue)' }), title: sessionCount + ' sessions' }));
  }
  if (hasRecap) {
    var recapColor = recapStale ? 'var(--ui-status-warning)' : 'var(--ui-success)';
    dots.push(jsx('span', { key: 'recap-dot', style: Object.assign({}, DOT_STYLE, { background: recapColor }), title: recapStale ? 'Stale recap' : 'Has recap' }));
  }
  if (dots.length === 0) return null;

  var countText = [];
  if (sessionCount > 0) countText.push(sessionCount + 's');

  return jsxs('div', { className: 'flex items-center gap-1', children: [
    dots,
    jsx('span', { className: 'text-xs text-muted-foreground', children: countText.join(' ') })
  ] });
}

function DayCell({ cell, dayData, isToday, isSelected, onClick }) {
  var dateStr = formatDate(cell.year, cell.month, cell.day);
  var isActive = cell.current && dayData;
  var sessionCount = isActive ? (dayData.session_count || 0) : 0;
  var hasRecap = isActive ? !!dayData.has_recap : false;
  var recapStale = isActive ? !!dayData.recap_stale : false;

  var borderStyle;
  if (isSelected) {
    borderStyle = '1px solid var(--ui-text-secondary)';
  } else if (isToday) {
    borderStyle = '1px solid var(--ui-accent)';
  } else {
    borderStyle = '1px solid transparent';
  }

  var background;
  if (isSelected && isToday) {
    background = 'var(--ui-bg-tertiary)';
  } else if (isSelected) {
    background = 'var(--ui-row-active-background)';
  } else if (isActive) {
    background = 'var(--ui-bg-secondary)';
  } else {
    background = 'transparent';
  }

  var opacity;
  if (!cell.current) {
    opacity = 0.4;
  } else if (!isActive) {
    opacity = 0.5;
  } else {
    opacity = 1;
  }

  var clickable = isActive;

  var style = {
    display: 'flex',
    flexDirection: 'column',
    alignItems: 'center',
    justifyContent: 'center',
    gap: '4px',
    minHeight: '4rem',
    padding: '8px',
    borderRadius: '6px',
    border: borderStyle,
    background: background,
    cursor: clickable ? 'pointer' : 'default',
    opacity: opacity,
    pointerEvents: clickable ? 'auto' : 'none',
    userSelect: 'none'
  };

  return jsx('div', {
    style: style,
    tabIndex: clickable ? 0 : -1,
    role: 'button',
    'aria-label': clickable
      ? MONTH_NAMES[cell.month] + ' ' + cell.day + ', ' + cell.year + ': ' + sessionCount + ' sessions'
      : MONTH_NAMES[cell.month] + ' ' + cell.day,
    'aria-pressed': isSelected || null,
    onClick: clickable ? function (e) { e.stopPropagation(); onClick(dateStr); } : undefined,
    onKeyDown: clickable ? function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); e.stopPropagation(); onClick(dateStr); } } : undefined,
    children: jsxs('div', { className: 'flex flex-col items-center', children: [
      jsx('span', { className: 'text-sm font-medium' + (!cell.current ? ' text-muted-foreground' : ''), children: cell.day }),
      clickable && ActivityDots({ sessionCount: sessionCount, hasRecap: hasRecap, recapStale: recapStale })
    ] })
  });
}

function formatLongDate(dateStr) {
  var d = new Date(dateStr + 'T12:00:00');
  return d.toLocaleDateString('en-US', { weekday: 'long', year: 'numeric', month: 'long', day: 'numeric' });
}

function formatVersionTime(generatedAt) {
  if (!generatedAt) return '';
  var d = new Date(generatedAt);
  if (isNaN(d.getTime())) return generatedAt;
  return d.toLocaleString('en-US', { timeZone: CHICAGO_TZ, year: 'numeric', month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });
}

function SessionCard({ session, onOpen, ctx, date, selected, selectionDisabled, batchMemberStatus, onToggleSelect, batchLocked }) {
  var title = sanitize(session.title || 'Untitled session');
  var profile = sanitize(session.profile || '-');
  var source = sanitize(session.source || '-');
  var model = session.model ? sanitize(session.model) : '';
  var msgs = session.message_count != null ? session.message_count + ' messages' : '';
  var tools = session.tool_call_count != null ? session.tool_call_count + ' tool calls' : '';

  var timeRange = '';
  if (session.first_active_utc && session.last_active_utc) {
    var firstTime = new Date(session.first_active_utc).toLocaleTimeString('en-US', { hour: '2-digit', minute: '2-digit', timeZone: CHICAGO_TZ });
    var lastTime = new Date(session.last_active_utc).toLocaleTimeString('en-US', { hour: '2-digit', minute: '2-digit', timeZone: CHICAGO_TZ });
    timeRange = firstTime + ' - ' + lastTime;
  }

  var metaParts = [];
  if (timeRange) metaParts.push(timeRange);
  if (msgs) metaParts.push(msgs);
  if (tools) metaParts.push(tools);
  if (model) metaParts.push('Model: ' + model);

  var status = session.summary_status || {};
  var exists = !!status.exists;
  var stale = !!status.stale;
  var jobRunning = !!(status.job_status && status.job_status.status === 'running');

  var memberStatusText = '';
  if (batchMemberStatus) {
    var ms = String(batchMemberStatus).toLowerCase();
    if (ms === 'queued') memberStatusText = 'Queued';
    else if (ms === 'running') memberStatusText = 'Running';
    else if (ms === 'completed') memberStatusText = 'Completed';
    else if (ms === 'partial') memberStatusText = 'Completed (partial)';
    else if (ms === 'failed') memberStatusText = 'Failed';
    else if (ms === 'skipped_current') memberStatusText = 'Skipped';
    else if (ms === 'skipped_running') memberStatusText = 'Skipped';
    else memberStatusText = sanitize(batchMemberStatus || 'Unknown');
  }

  var queryKey = ['summarization-calendar', 'session-summary', date, session.profile, session.session_id];
  var summaryPath = '/session-summary?date=' + encodeURIComponent(date) +
    '&profile=' + encodeURIComponent(session.profile) +
    '&session_id=' + encodeURIComponent(session.session_id);

  var shouldFetch = exists || jobRunning;

  var _pollState = useState({ active: false, attempt: 0, previousVersion: null });
  var polling = _pollState[0];
  var setPolling = _pollState[1];

  var _postError = useState('');
  var postError = _postError[0];
  var setPostError = _postError[1];

  var _jobError = useState('');
  var jobError = _jobError[0];
  var setJobError = _jobError[1];

  var _showHistory = useState(false);
  var showHistory = _showHistory[0];
  var setShowHistory = _showHistory[1];

  var _restoreError = useState('');
  var restoreError = _restoreError[0];
  var setRestoreError = _restoreError[1];

  var queryClient = useQueryClient();
  var timerRef = useRef(null);

  var { data: detail, refetch } = useQuery({
    queryKey: queryKey,
    queryFn: function () { return ctx.rest(summaryPath); },
    enabled: shouldFetch,
    refetchInterval: false
  });

  var resolvedExists = detail ? !!detail.exists : exists;
  var resolvedStale = detail ? !!detail.stale : stale;
  var summaryText = detail ? summaryTextOf(detail) : '';
  var versions = detail && Array.isArray(detail.versions) ? detail.versions : [];
  var currentVersionId = detail && detail.meta && detail.meta.version_id ? detail.meta.version_id : '';
  var versionList = describeVersions(versions, currentVersionId);

  useEffect(function () {
    if (detail && detail.job_status && detail.job_status.status === 'running' && !polling.active) {
      var prev = detail.meta && detail.meta.version_id ? detail.meta.version_id : null;
      setPolling({ active: true, attempt: 0, previousVersion: prev });
    }
  }, [detail]);

  useEffect(function () {
    if (!polling.active) return;
    var result = evaluatePoll(detail || {}, polling.previousVersion, polling.attempt, JOB_POLL_MAX_ATTEMPTS);
    if (result.state === 'done') {
      setPolling({ active: false, attempt: 0, previousVersion: null });
      setJobError('');
      queryClient.invalidateQueries({ queryKey: queryKey });
      queryClient.invalidateQueries({ queryKey: ['summarization-calendar', 'month'] });
      queryClient.invalidateQueries({ queryKey: ['summarization-calendar', 'day', date] });
    } else if (result.state === 'failed') {
      setPolling({ active: false, attempt: 0, previousVersion: null });
      setJobError(result.error);
    } else if (result.state === 'timeout') {
      setPolling({ active: false, attempt: 0, previousVersion: null });
      setJobError(result.error);
    } else {
      var delay = nextPollDelay(polling.attempt + 1);
      timerRef.current = setTimeout(function () {
        setPolling(function (p) { return Object.assign({}, p, { attempt: p.attempt + 1 }); });
        refetch();
      }, delay);
    }
    return function () {
      if (timerRef.current) { clearTimeout(timerRef.current); timerRef.current = null; }
    };
  }, [polling, detail]);

  var generateMutation = useMutation({
    mutationFn: function (force) {
      return ctx.rest(summaryPath, { method: 'POST', body: { force_regenerate: force } });
    },
    onSuccess: function () {
      setPostError('');
      setJobError('');
      var prev = detail && detail.meta && detail.meta.version_id ? detail.meta.version_id : null;
      setPolling({ active: true, attempt: 0, previousVersion: prev });
      refetch();
    },
    onError: function (err) {
      setPostError('Failed to start session summary: ' + sanitize(String(err.message || err)));
    }
  });

  var rollbackPath = '/session-summary/rollback?date=' + encodeURIComponent(date) +
    '&profile=' + encodeURIComponent(session.profile) +
    '&session_id=' + encodeURIComponent(session.session_id);

  var restoreMutation = useMutation({
    mutationFn: function (versionId) {
      return ctx.rest(rollbackPath + '&version=' + encodeURIComponent(versionId), { method: 'POST', body: {} });
    },
    onSuccess: function () {
      setRestoreError('');
      queryClient.invalidateQueries({ queryKey: queryKey });
      queryClient.invalidateQueries({ queryKey: ['summarization-calendar', 'month'] });
      queryClient.invalidateQueries({ queryKey: ['summarization-calendar', 'day', date] });
    },
    onError: function (err) {
      setRestoreError('Session restore failed: ' + sanitize(String(err.message || err)));
    }
  });

  var busy = polling.active || generateMutation.isPending || restoreMutation.isPending || !!batchLocked;

  function handleGenerate() {
    generateMutation.mutate(resolvedExists);
  }

  function handleRestore(versionId) {
    setRestoreError('');
    restoreMutation.mutate(versionId);
  }

  var label = 'Select ' + title + ' for batch summary';
  var statusLabel = memberStatusText ? ' ' + memberStatusText : '';

  return jsxs('div', { style: CARD_STYLE, children: [
    jsxs('div', { className: 'flex items-center gap-2', style: { marginBottom: '6px' }, children: [
      jsx('input', {
        type: 'checkbox',
        checked: !!selected,
        disabled: !!selectionDisabled,
        onChange: function () { if (typeof onToggleSelect === 'function') onToggleSelect(session); },
        'aria-label': label + statusLabel
      }, 'select-checkbox'),
      jsx('button', {
        type: 'button',
        onClick: function () { onOpen(session); },
        style: { background: 'none', border: 'none', padding: 0, cursor: 'pointer', color: 'var(--ui-blue)', fontSize: '14px', fontWeight: 600, textAlign: 'left' },
        children: title
      }, 'open-title'),
      memberStatusText && jsx('span', { role: 'status', style: { fontSize: '11px', color: 'var(--ui-text-tertiary)' }, children: '(' + memberStatusText + ')' }, 'member-status')
    ] }, 'card-header'),
    jsxs('div', { className: 'flex items-center gap-1', style: { marginBottom: '4px', flexWrap: 'wrap' }, children: [
      jsx('span', { style: Object.assign({}, BADGE_BASE, { background: 'var(--ui-bg-tertiary)', color: 'var(--ui-text-secondary)' }), children: profile }, 'profile-badge'),
      jsx('span', { style: Object.assign({}, BADGE_BASE, { background: 'var(--ui-bg-quaternary)', color: 'var(--ui-text-tertiary)' }), children: source }, 'source-badge'),
      resolvedExists && jsx('span', { style: Object.assign({}, BADGE_BASE, { background: resolvedStale ? 'var(--ui-status-warning)' : 'var(--ui-success)', color: 'var(--ui-text-primary)' }), children: resolvedStale ? 'Stale' : 'Summarized' }, 'summary-badge')
    ] }, 'card-badges'),
    metaParts.length > 0 && jsx('div', { style: { display: 'flex', gap: '12px', flexWrap: 'wrap', fontSize: '12px', color: 'var(--ui-text-muted)' }, children:
      metaParts.map(function (m) { return jsx('span', { children: m }, m); })
    }, 'card-meta'),
    resolvedStale && jsx('div', { style: { fontSize: '12px', color: 'var(--ui-status-warning)', marginTop: '4px' }, children: 'Stale: source activity changed after this summary was generated.' }, 'card-stale'),
    summaryText && jsx('div', { style: { marginTop: '8px', padding: '8px 10px', borderRadius: '4px', background: 'var(--ui-bg-secondary)', fontSize: '13px', lineHeight: '1.6', color: 'var(--ui-text-primary)', whiteSpace: 'pre-wrap' }, children: summaryText }, 'card-summary'),
    shouldShowVersions(versions) && jsx('div', { style: { marginTop: '8px' }, children:
      jsxs('div', { style: { display: 'flex', flexDirection: 'column', gap: '6px' }, children: [
        jsx('button', {
          type: 'button',
          onClick: function () { setShowHistory(!showHistory); },
          style: { background: 'none', border: 'none', padding: 0, cursor: 'pointer', color: 'var(--ui-blue)', fontSize: '12px', fontWeight: 500, textAlign: 'left' },
          children: 'History (' + versionList.length + ')'
        }, 'history-toggle'),
        showHistory && jsx('div', { style: { display: 'flex', flexDirection: 'column', gap: '4px', paddingLeft: '8px' }, children:
          versionList.map(function (v) {
            return jsxs('div', { style: { display: 'flex', alignItems: 'center', gap: '8px', fontSize: '12px', color: 'var(--ui-text-secondary)' }, children: [
              jsx('span', { children: 'v' + v.ordinal + ' \u00b7 ' + formatVersionTime(v.generatedAt) }, 'version-label'),
              v.isCurrent && jsx('span', { style: Object.assign({}, BADGE_BASE, { background: 'var(--ui-bg-tertiary)', color: 'var(--ui-text-secondary)', fontSize: '10px' }), children: 'Current' }, 'version-current'),
              !v.isCurrent && jsx('button', {
                type: 'button',
                onClick: function () { handleRestore(v.versionId); },
                disabled: busy,
                style: { background: 'none', border: '1px solid var(--ui-stroke-secondary)', borderRadius: '4px', padding: '2px 6px', cursor: busy ? 'default' : 'pointer', color: 'var(--ui-blue)', fontSize: '11px' },
                children: restoreMutation.isPending && restoreMutation.variables === v.versionId ? 'Restoring\u2026' : 'Restore'
              }, 'version-restore')
            ] }, v.versionId);
          })
        }, 'history-list')
      ] })
    }, 'card-history'),
    postError && jsx('div', { style: { marginTop: '6px', fontSize: '12px', color: 'var(--ui-red)' }, children: postError }, 'card-post-error'),
    jobError && jsx('div', { style: { marginTop: '6px', fontSize: '12px', color: 'var(--ui-red)' }, children: jobError }, 'card-job-error'),
    restoreError && jsx('div', { style: { marginTop: '6px', fontSize: '12px', color: 'var(--ui-red)' }, children: restoreError }, 'card-restore-error'),
    jsx('div', { style: { marginTop: '8px' }, children:
      jsx(Button, {
        onClick: handleGenerate,
        disabled: busy,
        children: busy ? 'Generating\u2026' : (resolvedExists ? 'Regenerate' : 'Generate summary')
      })
    }, 'card-actions')
  ] });
}

function SuperSessionCard({ ctx, aggregate, date, daySessions, onOpen, batchLocked }) {
  var aggregateId = String((aggregate && aggregate.aggregate_id) || '');
  var rawTitle = (aggregate && aggregate.title) || 'Super Session';
  var title = sanitize(String(rawTitle));
  var listStatus = (aggregate && aggregate.status) || {};
  var listMeta = (aggregate && aggregate.meta) || null;
  var listJob = (aggregate && aggregate.job_status) || null;
  var members = (aggregate && Array.isArray(aggregate.members)) ? aggregate.members : [];
  var dayMembers = Array.isArray(daySessions) ? daySessions : [];

  var queryKey = ['summarization-calendar', 'aggregate-summary', aggregateId];
  var detailPath = '/aggregate-summary?aggregate_id=' + encodeURIComponent(aggregateId);

  var _expanded = useState(false);
  var expanded = _expanded[0];
  var setExpanded = _expanded[1];

  var _pollState = useState({ active: false, attempt: 0, previousVersion: null });
  var polling = _pollState[0];
  var setPolling = _pollState[1];

  var _postError = useState('');
  var postError = _postError[0];
  var setPostError = _postError[1];

  var _jobError = useState('');
  var jobError = _jobError[0];
  var setJobError = _jobError[1];

  var _restoreError = useState('');
  var restoreError = _restoreError[0];
  var setRestoreError = _restoreError[1];

  var _ungroupError = useState('');
  var ungroupError = _ungroupError[0];
  var setUngroupError = _ungroupError[1];

  var _showHistory = useState(false);
  var showHistory = _showHistory[0];
  var setShowHistory = _showHistory[1];

  var _confirmUngroup = useState(false);
  var confirmUngroup = _confirmUngroup[0];
  var setConfirmUngroup = _confirmUngroup[1];

  var queryClient = useQueryClient();
  var timerRef = useRef(null);
  var confirmTimerRef = useRef(null);
  var dateRef = useRef(date);
  dateRef.current = date;

  var listExists = !!listStatus.exists;
  var listRunning = !!(listJob && (listJob.status === 'running' || listJob.status === 'queued'));

  var { data: detail, refetch } = useQuery({
    queryKey: queryKey,
    queryFn: function () { return ctx.rest(detailPath); },
    enabled: !!aggregateId && (listExists || listRunning || showHistory),
    refetchInterval: false
  });

  var resolvedExists = detail ? !!detail.exists : listExists;
  var resolvedStale = detail ? !!detail.stale : !!listStatus.stale;
  var staleReason = (detail && detail.stale_reason) || listStatus.stale_reason || '';
  var jobStatus = (detail && detail.job_status) || listJob;
  var jobRunning = !!(jobStatus && (jobStatus.status === 'running' || jobStatus.status === 'queued'));
  var storedMeta = (detail && detail.meta) || listMeta;
  var storedIncludeChain = (storedMeta && storedMeta.include_chain != null) ? !!storedMeta.include_chain : true;
  var summaryText = summaryTextOf(detail || aggregate);
  var keyPoints = keyPointsOf(detail || aggregate);
  var versions = (detail && Array.isArray(detail.versions)) ? detail.versions : [];
  var currentVersionId = (detail && detail.meta && detail.meta.version_id) ? detail.meta.version_id : '';
  var versionList = describeVersions(versions, currentVersionId);

  var resolvedJobError = '';
  if (jobStatus && jobStatus.status === 'failed') {
    resolvedJobError = 'Super Session generation failed: ' + sanitize(jobStatus.error || 'Generation failed');
  }

  useEffect(function () {
    if (detail && detail.job_status &&
        (detail.job_status.status === 'running' || detail.job_status.status === 'queued') &&
        !polling.active) {
      var prev = detail.meta && detail.meta.version_id ? detail.meta.version_id : null;
      setPolling({ active: true, attempt: 0, previousVersion: prev });
    }
  }, [detail]);

  useEffect(function () {
    if (!polling.active) return;
    var capturedDate = dateRef.current;
    var result = evaluatePoll(detail || {}, polling.previousVersion, polling.attempt, JOB_POLL_MAX_ATTEMPTS);
    if (result.state === 'done') {
      setPolling({ active: false, attempt: 0, previousVersion: null });
      setJobError('');
      queryClient.invalidateQueries({ queryKey: queryKey });
      queryClient.invalidateQueries({ queryKey: ['summarization-calendar', 'aggregates'] });
      queryClient.invalidateQueries({ queryKey: ['summarization-calendar', 'day', capturedDate] });
      queryClient.invalidateQueries({ queryKey: ['summarization-calendar', 'month'] });
    } else if (result.state === 'failed') {
      setPolling({ active: false, attempt: 0, previousVersion: null });
      setJobError('Super Session generation failed: ' + result.error);
    } else if (result.state === 'timeout') {
      setPolling({ active: false, attempt: 0, previousVersion: null });
      setJobError('Super Session generation failed: ' + result.error);
    } else {
      var delay = nextPollDelay(polling.attempt + 1);
      timerRef.current = setTimeout(function () {
        if (dateRef.current !== capturedDate) return;
        setPolling(function (p) { return Object.assign({}, p, { attempt: p.attempt + 1 }); });
        refetch();
      }, delay);
    }
    return function () {
      if (timerRef.current) { clearTimeout(timerRef.current); timerRef.current = null; }
    };
  }, [polling, detail]);

  useEffect(function () {
    return function () {
      if (confirmTimerRef.current) { clearTimeout(confirmTimerRef.current); confirmTimerRef.current = null; }
    };
  }, []);

  var memberPayload = members.map(function (m) {
    return { profile: (m && m.profile) || '', session_id: (m && m.session_id) || '' };
  });
  var memberKeys = {};
  for (var mi = 0; mi < memberPayload.length; mi++) {
    memberKeys[aggregateMemberKey(memberPayload[mi].profile, memberPayload[mi].session_id)] = true;
  }

  var generateMutation = useMutation({
    mutationFn: function () {
      var body = buildAggregateRequest(sanitize(rawTitle), memberPayload, memberKeys, storedIncludeChain, aggregateId);
      return ctx.rest('/aggregate-summary', { method: 'POST', body: body });
    },
    onSuccess: function () {
      setPostError('');
      setJobError('');
      var prev = (detail && detail.meta && detail.meta.version_id) ? detail.meta.version_id
        : ((listMeta && listMeta.version_id) ? listMeta.version_id : null);
      setPolling({ active: true, attempt: 0, previousVersion: prev });
      refetch();
    },
    onError: function (err) {
      setPostError(describeAggregateError(errorStatusOf(err), errorBodyOf(err)));
    }
  });

  var rollbackPath = '/aggregate-summary/rollback?aggregate_id=' + encodeURIComponent(aggregateId);

  var restoreMutation = useMutation({
    mutationFn: function (versionId) {
      return ctx.rest(rollbackPath + '&version=' + encodeURIComponent(versionId), { method: 'POST', body: {} });
    },
    onSuccess: function () {
      setRestoreError('');
      queryClient.invalidateQueries({ queryKey: queryKey });
      queryClient.invalidateQueries({ queryKey: ['summarization-calendar', 'aggregates'] });
      queryClient.invalidateQueries({ queryKey: ['summarization-calendar', 'day', dateRef.current] });
      queryClient.invalidateQueries({ queryKey: ['summarization-calendar', 'month'] });
    },
    onError: function (err) {
      setRestoreError('Super Session restore failed: ' + describeAggregateError(errorStatusOf(err), errorBodyOf(err)));
    }
  });

  var ungroupMutation = useMutation({
    mutationFn: function () {
      return ctx.rest('/aggregate-summary/ungroup?aggregate_id=' + encodeURIComponent(aggregateId), { method: 'POST', body: {} });
    },
    onSuccess: function () {
      setUngroupError('');
      setConfirmUngroup(false);
      if (confirmTimerRef.current) { clearTimeout(confirmTimerRef.current); confirmTimerRef.current = null; }
      queryClient.invalidateQueries({ queryKey: ['summarization-calendar', 'aggregates'] });
      queryClient.invalidateQueries({ queryKey: ['summarization-calendar', 'day', dateRef.current] });
      queryClient.invalidateQueries({ queryKey: ['summarization-calendar', 'month'] });
    },
    onError: function (err) {
      setUngroupError('Ungroup failed: ' + describeAggregateError(errorStatusOf(err), errorBodyOf(err)));
    }
  });

  var busy = polling.active || generateMutation.isPending || restoreMutation.isPending ||
    ungroupMutation.isPending || jobRunning || !!batchLocked;

  function handleUngroupClick() {
    if (confirmUngroup) {
      setConfirmUngroup(false);
      if (confirmTimerRef.current) { clearTimeout(confirmTimerRef.current); confirmTimerRef.current = null; }
      setUngroupError('');
      ungroupMutation.mutate();
    } else {
      setConfirmUngroup(true);
      if (confirmTimerRef.current) clearTimeout(confirmTimerRef.current);
      confirmTimerRef.current = setTimeout(function () {
        confirmTimerRef.current = null;
        setConfirmUngroup(false);
      }, 5000);
    }
  }

  var offDayMembers = [];
  for (var oi = 0; oi < members.length; oi++) {
    var om = members[oi];
    if (!om || om.on_selected_day) continue;
    offDayMembers.push(om);
  }

  var span = (aggregate && aggregate.span) || {};
  var activeDates = (aggregate && Array.isArray(aggregate.active_dates)) ? aggregate.active_dates : [];
  var spansOtherDays = !!(
    (span.first && span.last && span.first !== span.last) ||
    (activeDates.length > 1)
  );

  var dayCount = dayMembers.length;

  return jsxs('div', { style: CARD_STYLE, children: [
    jsx('h4', { style: { fontSize: '14px', fontWeight: 600, margin: '0 0 6px 0' }, children: title }, 'agg-title'),
    jsxs('div', { className: 'flex items-center gap-1', style: { marginBottom: '4px', flexWrap: 'wrap' }, children: [
      jsx('span', { style: Object.assign({}, BADGE_BASE, { background: 'var(--ui-bg-tertiary)', color: 'var(--ui-text-primary)' }), children: 'Super Session' }, 'agg-badge'),
      jsx('span', { style: { fontSize: '12px', color: 'var(--ui-text-secondary)' }, children: aggregateSpanText(aggregate) }, 'agg-span'),
      resolvedStale && jsx('span', {
        style: Object.assign({}, BADGE_BASE, { background: 'var(--ui-status-warning)', color: 'var(--ui-text-primary)' }),
        title: aggregateStaleText(staleReason),
        children: 'Stale'
      }, 'agg-stale-badge'),
      jobRunning && jsx('span', { role: 'status', style: Object.assign({}, BADGE_BASE, { background: 'var(--ui-bg-secondary)', color: 'var(--ui-text-secondary)' }), children: 'Generating\u2026' }, 'agg-running-badge')
    ] }, 'agg-header'),
    resolvedStale && jsx('div', { style: { fontSize: '12px', color: 'var(--ui-status-warning)', marginTop: '2px' }, children: aggregateStaleText(staleReason) }, 'agg-stale-text'),
    summaryText && jsx('div', { style: { marginTop: '8px', padding: '8px 10px', borderRadius: '4px', background: 'var(--ui-bg-secondary)', fontSize: '13px', lineHeight: '1.6', color: 'var(--ui-text-primary)', whiteSpace: 'pre-wrap', maxHeight: '240px', overflowY: 'auto' }, children: summaryText }, 'agg-summary'),
    keyPoints.length > 0 && jsx('ul', { style: { margin: '8px 0 0 0', paddingLeft: '18px', fontSize: '12px', lineHeight: '1.6', color: 'var(--ui-text-secondary)' }, children:
      keyPoints.map(function (p, pi) { return jsx('li', { children: p }, 'kp-' + pi); })
    }, 'agg-key-points'),
    jsx('div', { style: { marginTop: '8px' }, children:
      jsx(Button, {
        onClick: function () { setExpanded(function (e) { return !e; }); },
        'aria-expanded': !!expanded,
        children: expanded ? 'Hide' : 'Show ' + dayCount + (dayCount === 1 ? ' session' : ' sessions')
      })
    }, 'agg-toggle'),
    expanded && jsxs('div', { style: { marginTop: '8px' }, children: [
      dayMembers.map(function (s) {
        return jsx(SessionCard, {
          session: s,
          onOpen: onOpen,
          ctx: ctx,
          date: date,
          selected: false,
          selectionDisabled: true,
          batchMemberStatus: '',
          onToggleSelect: undefined,
          batchLocked: batchLocked
        }, sessionKey(s, date));
      }),
      offDayMembers.length > 0 && jsx('div', { style: { display: 'flex', flexDirection: 'column', gap: '4px', fontSize: '12px', color: 'var(--ui-text-secondary)' }, children:
        offDayMembers.map(function (m, mIdx) {
          var mTitle = sanitize(String((m && m.title) || 'Untitled session'));
          var mDate = shortDateLabel((m && (m.first_active_date || (m.active_dates && m.active_dates[0]))) || '');
          return jsxs('div', { style: { display: 'flex', alignItems: 'center', gap: '4px' }, children: [
            mDate && jsx('span', { children: mDate + ' \u00b7 ' }, 'off-day-date'),
            jsx('button', {
              type: 'button',
              onClick: function () { if (typeof onOpen === 'function') onOpen(m); },
              style: { background: 'none', border: 'none', padding: 0, cursor: 'pointer', color: 'var(--ui-blue)', fontSize: '12px', textAlign: 'left' },
              children: mTitle
            }, 'off-day-title')
          ] }, aggregateMemberKey(m && m.profile, m && m.session_id) || ('off-' + mIdx));
        })
      }, 'agg-off-day-members')
    ] }, 'agg-members'),
    expanded && spansOtherDays && jsx('div', { style: { fontSize: '12px', color: 'var(--ui-text-muted)', marginTop: '6px' }, children: 'This summary covers the whole conversation and also appears on those days.' }, 'agg-other-days-note'),
    shouldShowVersions(versions) && jsx('div', { style: { marginTop: '8px' }, children:
      jsxs('div', { style: { display: 'flex', flexDirection: 'column', gap: '6px' }, children: [
        jsx('button', {
          type: 'button',
          onClick: function () { setShowHistory(!showHistory); },
          style: { background: 'none', border: 'none', padding: 0, cursor: 'pointer', color: 'var(--ui-blue)', fontSize: '12px', fontWeight: 500, textAlign: 'left' },
          children: 'History (' + versionList.length + ')'
        }, 'agg-history-toggle'),
        showHistory && jsx('div', { style: { display: 'flex', flexDirection: 'column', gap: '4px', paddingLeft: '8px' }, children:
          versionList.map(function (v) {
            return jsxs('div', { style: { display: 'flex', alignItems: 'center', gap: '8px', fontSize: '12px', color: 'var(--ui-text-secondary)' }, children: [
              jsx('span', { children: 'v' + v.ordinal + ' \u00b7 ' + formatVersionTime(v.generatedAt) }, 'agg-version-label'),
              v.isCurrent && jsx('span', { style: Object.assign({}, BADGE_BASE, { background: 'var(--ui-bg-tertiary)', color: 'var(--ui-text-secondary)', fontSize: '10px' }), children: 'Current' }, 'agg-version-current'),
              !v.isCurrent && jsx('button', {
                type: 'button',
                onClick: function () { setRestoreError(''); restoreMutation.mutate(v.versionId); },
                disabled: busy,
                style: { background: 'none', border: '1px solid var(--ui-stroke-secondary)', borderRadius: '4px', padding: '2px 6px', cursor: busy ? 'default' : 'pointer', color: 'var(--ui-blue)', fontSize: '11px' },
                children: restoreMutation.isPending && restoreMutation.variables === v.versionId ? 'Restoring\u2026' : 'Restore'
              }, 'agg-version-restore')
            ] }, v.versionId);
          })
        }, 'agg-history-list')
      ] })
    }, 'agg-history'),
    postError && jsx('div', { style: { marginTop: '6px', fontSize: '12px', color: 'var(--ui-red)' }, children: postError }, 'agg-post-error'),
    (jobError || resolvedJobError) && jsx('div', { style: { marginTop: '6px', fontSize: '12px', color: 'var(--ui-red)' }, children: jobError || resolvedJobError }, 'agg-job-error'),
    restoreError && jsx('div', { style: { marginTop: '6px', fontSize: '12px', color: 'var(--ui-red)' }, children: restoreError }, 'agg-restore-error'),
    ungroupError && jsx('div', { style: { marginTop: '6px', fontSize: '12px', color: 'var(--ui-red)' }, children: ungroupError }, 'agg-ungroup-error'),
    jsxs('div', { style: { marginTop: '8px', display: 'flex', gap: '8px', flexWrap: 'wrap' }, children: [
      jsx(Button, {
        onClick: function () { generateMutation.mutate(); },
        disabled: busy,
        'aria-label': aggregateButtonLabel(resolvedExists, resolvedStale) + ' for ' + title,
        children: aggregateButtonLabel(resolvedExists, resolvedStale)
      }, 'agg-generate'),
      jsx(Button, {
        onClick: handleUngroupClick,
        disabled: busy,
        children: confirmUngroup ? 'Confirm ungroup' : 'Ungroup'
      }, 'agg-ungroup')
    ] }, 'agg-actions')
  ] });
}

function RollupSection({ ctx, date, sessions, batchLocked }) {
  var queryKey = ['summarization-calendar', 'rollup', date];
  var rollupPath = '/rollup?date=' + encodeURIComponent(date);

  var { data: detail, refetch } = useQuery({
    queryKey: queryKey,
    queryFn: function () { return ctx.rest(rollupPath); },
    refetchInterval: false
  });

  var _pollState = useState({ active: false, attempt: 0, previousVersion: null });
  var polling = _pollState[0];
  var setPolling = _pollState[1];

  var _postError = useState('');
  var postError = _postError[0];
  var setPostError = _postError[1];

  var _jobError = useState('');
  var jobError = _jobError[0];
  var setJobError = _jobError[1];

  var _restoreError = useState('');
  var restoreError = _restoreError[0];
  var setRestoreError = _restoreError[1];

  var _showHistory = useState(false);
  var showHistory = _showHistory[0];
  var setShowHistory = _showHistory[1];

  var queryClient = useQueryClient();
  var timerRef = useRef(null);
  var dateRef = useRef(date);
  dateRef.current = date;

  var exists = !!(detail && detail.exists);
  var stale = !!(detail && detail.stale);
  var summaryCount = currentSummaryCount(sessions);
  var activeCount = Array.isArray(sessions) ? sessions.length : 0;
  var coverage = rollupCoverage(detail, summaryCount, activeCount);
  var rollupText = detail ? rollupTextOf(detail) : '';
  var versions = detail && Array.isArray(detail.versions) ? detail.versions : [];
  var currentVersionId = detail && detail.meta && detail.meta.version_id ? detail.meta.version_id : '';
  var versionList = describeVersions(versions, currentVersionId);

  var metaInfo = [];
  if (detail && detail.meta && detail.meta.generated_at) {
    metaInfo.push('Generated: ' + formatVersionTime(detail.meta.generated_at));
  }
  if (detail && detail.meta && detail.meta.model) {
    metaInfo.push(sanitize(detail.meta.model));
  }

  var resolvedJobError = '';
  if (detail && detail.job_status && detail.job_status.status === 'failed') {
    resolvedJobError = sanitize(detail.job_status.error || 'Roll-up generation failed');
  }

  useEffect(function () {
    if (detail && detail.job_status && detail.job_status.status === 'running' && !polling.active) {
      var prev = detail.meta && detail.meta.version_id ? detail.meta.version_id : null;
      setPolling({ active: true, attempt: 0, previousVersion: prev });
    }
  }, [detail]);

  useEffect(function () {
    if (!polling.active) return;
    var capturedDate = dateRef.current;
    var result = evaluatePoll(detail || {}, polling.previousVersion, polling.attempt, JOB_POLL_MAX_ATTEMPTS);
    if (result.state === 'done') {
      setPolling({ active: false, attempt: 0, previousVersion: null });
      setJobError('');
      queryClient.invalidateQueries({ queryKey: queryKey });
      queryClient.invalidateQueries({ queryKey: ['summarization-calendar', 'month'] });
      queryClient.invalidateQueries({ queryKey: ['summarization-calendar', 'day', capturedDate] });
    } else if (result.state === 'failed') {
      setPolling({ active: false, attempt: 0, previousVersion: null });
      setJobError('Daily roll-up failed: ' + result.error);
    } else if (result.state === 'timeout') {
      setPolling({ active: false, attempt: 0, previousVersion: null });
      setJobError('Daily roll-up failed: ' + result.error);
    } else {
      var delay = nextPollDelay(polling.attempt + 1);
      timerRef.current = setTimeout(function () {
        if (dateRef.current !== capturedDate) return;
        setPolling(function (p) { return Object.assign({}, p, { attempt: p.attempt + 1 }); });
        refetch();
      }, delay);
    }
    return function () {
      if (timerRef.current) { clearTimeout(timerRef.current); timerRef.current = null; }
    };
  }, [polling, detail]);

  var generateMutation = useMutation({
    mutationFn: function (force) {
      return ctx.rest(rollupPath, { method: 'POST', body: { force_regenerate: force } });
    },
    onSuccess: function () {
      setPostError('');
      setJobError('');
      var prev = detail && detail.meta && detail.meta.version_id ? detail.meta.version_id : null;
      setPolling({ active: true, attempt: 0, previousVersion: prev });
      refetch();
    },
    onError: function (err) {
      setPostError('Failed to start daily roll-up: ' + sanitize(String(err.message || err)));
    }
  });

  var rollbackPath = '/rollup/rollback?date=' + encodeURIComponent(date);

  var restoreMutation = useMutation({
    mutationFn: function (versionId) {
      return ctx.rest(rollbackPath + '&version=' + encodeURIComponent(versionId), { method: 'POST', body: {} });
    },
    onSuccess: function () {
      setRestoreError('');
      queryClient.invalidateQueries({ queryKey: queryKey });
      queryClient.invalidateQueries({ queryKey: ['summarization-calendar', 'month'] });
      queryClient.invalidateQueries({ queryKey: ['summarization-calendar', 'day', date] });
    },
    onError: function (err) {
      setRestoreError('Roll-up restore failed: ' + sanitize(String(err.message || err)));
    }
  });

  var busy = polling.active || generateMutation.isPending || restoreMutation.isPending || !!batchLocked;
  var disabled = busy || summaryCount < 1;
  var buttonLabel = busy ? 'Generating roll-up\u2026' : rollupButtonLabel(exists, stale);

  function handleGenerate() {
    generateMutation.mutate(exists);
  }

  function handleRestore(versionId) {
    setRestoreError('');
    restoreMutation.mutate(versionId);
  }

  return jsxs('div', { style: { marginBottom: '16px', paddingBottom: '16px', borderBottom: '1px solid var(--ui-stroke-secondary)' }, children: [
    jsxs('div', { className: 'flex items-center gap-2', style: { marginBottom: '8px' }, children: [
      jsx('h3', { style: { fontSize: '16px', fontWeight: 600, margin: 0 }, children: 'Daily Roll-up' }, 'rollup-title'),
      jsx(Button, {
        onClick: handleGenerate,
        disabled: disabled,
        'aria-label': rollupButtonLabel(exists, stale) + ' for ' + date,
        children: buttonLabel
      }, 'rollup-generate')
    ] }, 'rollup-header'),
    jsx('div', { style: { fontSize: '13px', color: 'var(--ui-text-secondary)', marginBottom: '8px' }, children: 'Roll-up covers ' + coverage.included + ' of ' + coverage.active + ' sessions.' }, 'rollup-coverage'),
    summaryCount < 1 && jsx('div', { style: { fontSize: '13px', color: 'var(--ui-text-muted)', marginBottom: '8px' }, children: 'Generate at least one current session summary before creating a daily roll-up.' }, 'rollup-hint'),
    metaInfo.length > 0 && jsx('div', { style: { display: 'flex', gap: '12px', flexWrap: 'wrap', fontSize: '12px', color: 'var(--ui-text-muted)', marginBottom: '4px' }, children:
      metaInfo.map(function (item) { return jsx('span', { children: item }, item); })
    }, 'rollup-meta'),
    stale && jsx('div', { style: { fontSize: '12px', color: 'var(--ui-status-warning)', marginBottom: '4px' }, children: 'Stale: the active session set or one of its saved summaries changed after this roll-up.' }, 'rollup-stale'),
    rollupText && jsx('div', { style: { marginTop: '8px', padding: '8px 10px', borderRadius: '4px', background: 'var(--ui-bg-secondary)', fontSize: '13px', lineHeight: '1.6', color: 'var(--ui-text-primary)', whiteSpace: 'pre-wrap', maxHeight: '240px', overflowY: 'auto' }, children: rollupText }, 'rollup-text'),
    shouldShowVersions(versions) && jsx('div', { style: { marginTop: '8px' }, children:
      jsxs('div', { style: { display: 'flex', flexDirection: 'column', gap: '6px' }, children: [
        jsx('button', {
          type: 'button',
          onClick: function () { setShowHistory(!showHistory); },
          style: { background: 'none', border: 'none', padding: 0, cursor: 'pointer', color: 'var(--ui-blue)', fontSize: '12px', fontWeight: 500, textAlign: 'left' },
          children: 'History (' + versionList.length + ')'
        }, 'rollup-history-toggle'),
        showHistory && jsx('div', { style: { display: 'flex', flexDirection: 'column', gap: '4px', paddingLeft: '8px' }, children:
          versionList.map(function (v) {
            return jsxs('div', { style: { display: 'flex', alignItems: 'center', gap: '8px', fontSize: '12px', color: 'var(--ui-text-secondary)' }, children: [
              jsx('span', { children: 'v' + v.ordinal + ' \u00b7 ' + formatVersionTime(v.generatedAt) }, 'rollup-version-label'),
              v.isCurrent && jsx('span', { style: Object.assign({}, BADGE_BASE, { background: 'var(--ui-bg-tertiary)', color: 'var(--ui-text-secondary)', fontSize: '10px' }), children: 'Current' }, 'rollup-version-current'),
              !v.isCurrent && jsx('button', {
                type: 'button',
                onClick: function () { handleRestore(v.versionId); },
                disabled: busy,
                style: { background: 'none', border: '1px solid var(--ui-stroke-secondary)', borderRadius: '4px', padding: '2px 6px', cursor: busy ? 'default' : 'pointer', color: 'var(--ui-blue)', fontSize: '11px' },
                children: restoreMutation.isPending && restoreMutation.variables === v.versionId ? 'Restoring\u2026' : 'Restore'
              }, 'rollup-version-restore')
            ] }, v.versionId);
          })
        }, 'rollup-history-list')
      ] })
    }, 'rollup-history'),
    postError && jsx('div', { style: { marginTop: '6px', fontSize: '12px', color: 'var(--ui-red)' }, children: postError }, 'rollup-post-error'),
    (jobError || resolvedJobError) && jsx('div', { style: { marginTop: '6px', fontSize: '12px', color: 'var(--ui-red)' }, children: jobError || resolvedJobError }, 'rollup-job-error'),
    restoreError && jsx('div', { style: { marginTop: '6px', fontSize: '12px', color: 'var(--ui-red)' }, children: restoreError }, 'rollup-restore-error')
  ] });
}

function DayDetailPanel({ ctx, selectedDate }) {
  var { data: dayData, isLoading, error, refetch } = useQuery({
    queryKey: ['summarization-calendar', 'day', selectedDate],
    queryFn: function () {
      return ctx.rest('/day?date=' + encodeURIComponent(selectedDate));
    },
    enabled: !!selectedDate
  });

  var storedAutoTitled = ctx.storage.get('showAutoTitled', true);
  var _state = useState(storedAutoTitled !== false);
  var showAutoTitled = _state[0];
  var setShowAutoTitled = _state[1];

  var _selectedKeys = useState({});
  var selectedKeys = _selectedKeys[0];
  var setSelectedKeys = _selectedKeys[1];

  var _regenCurrent = useState(false);
  var regenerateCurrent = _regenCurrent[0];
  var setRegenerateCurrent = _regenCurrent[1];

  var _batchStatus = useState(null);
  var batchStatus = _batchStatus[0];
  var setBatchStatus = _batchStatus[1];

  var _batchError = useState('');
  var batchError = _batchError[0];
  var setBatchError = _batchError[1];

  var _batchPoll = useState({ active: false, attempt: 0, batchId: '' });
  var batchPoll = _batchPoll[0];
  var setBatchPoll = _batchPoll[1];

  var _includeChain = useState(true);
  var includeChain = _includeChain[0];
  var setIncludeChain = _includeChain[1];

  var _aggFormOpen = useState(false);
  var aggregateFormOpen = _aggFormOpen[0];
  var setAggregateFormOpen = _aggFormOpen[1];

  var _aggTitle = useState('');
  var aggregateTitle = _aggTitle[0];
  var setAggregateTitle = _aggTitle[1];

  var _aggStatus = useState('');
  var aggregateStatus = _aggStatus[0];
  var setAggregateStatus = _aggStatus[1];

  var _aggError = useState('');
  var aggregateError = _aggError[0];
  var setAggregateError = _aggError[1];

  var _aggSubmitting = useState(false);
  var aggregateSubmitting = _aggSubmitting[0];
  var setAggregateSubmitting = _aggSubmitting[1];

  var batchTimerRef = useRef(null);
  var dateRef = useRef(selectedDate);
  dateRef.current = selectedDate;
  var aggregateFormRef = useRef(null);
  var queryClient = useQueryClient();

  var { data: aggregatesData } = useQuery({
    queryKey: ['summarization-calendar', 'aggregates', selectedDate],
    queryFn: function () {
      return ctx.rest('/aggregate-summaries?date=' + encodeURIComponent(selectedDate));
    },
    enabled: !!selectedDate,
    refetchInterval: false
  });

  useEffect(function () {
    setSelectedKeys({});
    setBatchStatus(null);
    setBatchError('');
    setBatchPoll({ active: false, attempt: 0, batchId: '' });
    setAggregateFormOpen(false);
    setAggregateTitle('');
    setAggregateStatus('');
    setAggregateError('');
    setAggregateSubmitting(false);
  }, [selectedDate]);

  useEffect(function () {
    if (!aggregateFormOpen) return;
    var el = aggregateFormRef.current;
    if (el && typeof el.scrollIntoView === 'function') {
      el.scrollIntoView({ block: 'nearest' });
    }
  }, [aggregateFormOpen]);

  useEffect(function () {
    if (!selectedDate) return;
    var path = '/session-summary/batches?date=' + encodeURIComponent(selectedDate) + '&limit=1';
    var cancelled = false;
    ctx.rest(path).then(function (response) {
      if (cancelled) return;
      var batch = newestBatchForDate(response, selectedDate);
      if (!batch) return;
      setBatchStatus(batch);
      if (isBatchLocked(batch) && batch.batch_id) {
        setBatchPoll({ active: true, attempt: 0, batchId: batch.batch_id });
      }
    }).catch(function () {});
    return function () { cancelled = true; };
  }, [selectedDate]);

  useEffect(function () {
    if (!batchPoll.active || !batchPoll.batchId || !selectedDate) return;
    var path = '/session-summary/batch?date=' + encodeURIComponent(selectedDate) + '&batch_id=' + encodeURIComponent(batchPoll.batchId);
    var cancelled = false;
    ctx.rest(path).then(function (batch) {
      if (cancelled || !batch) return;
      setBatchStatus(batch);
      setBatchError('');
      var st = String(batch.status || '').toLowerCase();
      if (st === 'completed' || st === 'partial' || st === 'failed') {
        setBatchPoll({ active: false, attempt: 0, batchId: '' });
        queryClient.invalidateQueries({ queryKey: ['summarization-calendar', 'day', selectedDate] });
        queryClient.invalidateQueries({ queryKey: ['summarization-calendar', 'month'] });
        queryClient.invalidateQueries({ queryKey: ['summarization-calendar', 'session-summary', selectedDate] });
        queryClient.invalidateQueries({ queryKey: ['summarization-calendar', 'rollup', selectedDate] });
      } else if (batchPoll.attempt >= JOB_POLL_MAX_ATTEMPTS) {
        setBatchPoll({ active: false, attempt: 0, batchId: '' });
        setBatchError('Batch polling timed out after ' + JOB_POLL_MAX_ATTEMPTS + ' attempts');
      } else {
        var delay = nextPollDelay(batchPoll.attempt + 1);
        batchTimerRef.current = setTimeout(function () {
          setBatchPoll(function (p) { return Object.assign({}, p, { attempt: p.attempt + 1 }); });
        }, delay);
      }
    }).catch(function (err) {
      if (cancelled) return;
      if (batchPoll.attempt >= JOB_POLL_MAX_ATTEMPTS) {
        setBatchPoll({ active: false, attempt: 0, batchId: '' });
        setBatchError('Batch polling failed: ' + sanitize(String(err.message || err)));
      } else {
        var delay = nextPollDelay(batchPoll.attempt + 1);
        batchTimerRef.current = setTimeout(function () {
          setBatchPoll(function (p) { return Object.assign({}, p, { attempt: p.attempt + 1 }); });
        }, delay);
      }
    });
    return function () {
      cancelled = true;
      if (batchTimerRef.current) { clearTimeout(batchTimerRef.current); batchTimerRef.current = null; }
    };
  }, [batchPoll, selectedDate]);

  var batchLocked = isBatchLocked(batchStatus);
  var memberStatuses = batchStatus ? batchMemberStatusMap(selectedDate, batchStatus) : {};

  function handleToggleAutoTitled(e) {
    var val = !!e.target.checked;
    setShowAutoTitled(val);
    ctx.storage.set('showAutoTitled', val);
  }

  function handleOpenSession(session) {
    host.openSession(session.session_id, { profile: session.profile });
  }

  function handleToggleSelect(session) {
    var key = batchSelectionKey(selectedDate, session);
    setSelectedKeys(function (prev) {
      var next = Object.assign({}, prev);
      if (next.hasOwnProperty(key)) delete next[key];
      else next[key] = true;
      return next;
    });
  }

  function handleSelectAll(sessions) {
    var next = {};
    for (var i = 0; i < sessions.length; i++) {
      next[batchSelectionKey(selectedDate, sessions[i])] = true;
    }
    setSelectedKeys(next);
  }

  function handleClearSelection() {
    setSelectedKeys({});
  }

  function handleSubmitBatch(sessions) {
    if (batchLocked) return;
    var payload = buildBatchRequest(selectedDate, sessions, selectedKeys, regenerateCurrent);
    var queuedMembers = payload.sessions.map(function (s) {
      return { profile: s.profile, session_id: s.session_id, status: 'queued' };
    });
    setBatchStatus({ status: 'queued', date: selectedDate, total: queuedMembers.length, members: queuedMembers });
    setBatchError('');
    var path = '/session-summary/batch?date=' + encodeURIComponent(selectedDate);
    var submittedDate = selectedDate;
    ctx.rest(path, { method: 'POST', body: payload }).then(function (batch) {
      if (dateRef.current !== submittedDate) return;
      if (!batch || !batch.batch_id || !batch.status) {
        throw new Error('Batch submission returned an invalid response');
      }
      setBatchStatus(batch);
      setBatchError('');
      if (isBatchLocked(batch)) {
        setBatchPoll({ active: true, attempt: 0, batchId: batch.batch_id });
      } else {
        queryClient.invalidateQueries({ queryKey: ['summarization-calendar', 'day', selectedDate] });
        queryClient.invalidateQueries({ queryKey: ['summarization-calendar', 'month'] });
        queryClient.invalidateQueries({ queryKey: ['summarization-calendar', 'session-summary', selectedDate] });
        queryClient.invalidateQueries({ queryKey: ['summarization-calendar', 'rollup', selectedDate] });
      }
    }).catch(function (err) {
      if (dateRef.current !== submittedDate) return;
      setBatchStatus(null);
      setBatchError('Batch submission failed: ' + sanitize(String(err.message || err)));
    });
  }

  function handleOpenAggregateForm(sessions) {
    try {
      console.info('[summarization-calendar] combine clicked', selectedCount);
      setAggregateStatus('Ready to combine ' + selectedCount + ' sessions. Edit the title below, then press Create and summarize.');
      var titles = [];
      for (var i = 0; i < sessions.length; i++) {
        if (selectedKeys.hasOwnProperty(batchSelectionKey(selectedDate, sessions[i]))) {
          titles.push(sessions[i].title);
        }
      }
      setAggregateTitle(suggestAggregateTitle(titles, selectedDate));
      setAggregateError('');
      setAggregateFormOpen(true);
    } catch (err) {
      setAggregateError('Combine failed: ' + sanitize(String(err && err.message || err)));
      setAggregateSubmitting(false);
    }
  }

  function handleCreateAggregate(sessions) {
    try {
      console.info('[summarization-calendar] create clicked');
      if (batchLocked || aggregateSubmitting) return;
      var keys = {};
      for (var i = 0; i < sessions.length; i++) {
        if (selectedKeys.hasOwnProperty(batchSelectionKey(selectedDate, sessions[i]))) {
          keys[aggregateMemberKey(sessions[i].profile, sessions[i].session_id)] = true;
        }
      }
      var payload = buildAggregateRequest(aggregateTitle, sessions, keys, includeChain, null);
      var submittedDate = selectedDate;
      setAggregateSubmitting(true);
      setAggregateError('');
      ctx.rest('/aggregate-summary', { method: 'POST', body: payload }).then(function (response) {
        if (dateRef.current !== submittedDate) return;
        setAggregateSubmitting(false);
        setAggregateFormOpen(false);
        setSelectedKeys({});
        var id = (response && response.aggregate_id) ? sanitize(String(response.aggregate_id)) : '';
        setAggregateStatus(id
          ? 'Super Session queued (' + id + '). Generating\u2026'
          : 'Super Session queued. Generating\u2026');
        queryClient.invalidateQueries({ queryKey: ['summarization-calendar', 'aggregates'] });
        queryClient.invalidateQueries({ queryKey: ['summarization-calendar', 'day', submittedDate] });
        queryClient.invalidateQueries({ queryKey: ['summarization-calendar', 'month'] });
      }).catch(function (err) {
        if (dateRef.current !== submittedDate) return;
        setAggregateSubmitting(false);
        setAggregateStatus('');
        setAggregateError(describeAggregateError(errorStatusOf(err), errorBodyOf(err)));
      });
    } catch (err) {
      setAggregateError('Combine failed: ' + sanitize(String(err && err.message || err)));
      setAggregateSubmitting(false);
    }
  }

  if (!selectedDate) return null;

  if (isLoading) {
    return jsx('div', { style: { padding: '16px' }, children: jsx(EmptyState, { title: 'Loading day\u2026' }) });
  }

  if (error) {
    return jsx('div', { style: { padding: '16px' }, children: jsx(ErrorState, {
      title: 'Failed to load day',
      description: error.message ?? String(error),
      children: jsx(Button, { onClick: function () { refetch(); }, children: 'Retry' })
    }) });
  }

  if (!dayData) {
    return jsx('div', { style: { padding: '16px' }, children: jsx(EmptyState, { title: 'No data available for this day.' }) });
  }

  var sessions = Array.isArray(dayData.sessions) ? dayData.sessions : [];
  var visibleSessions = getVisibleSessions(sessions, showAutoTitled);
  var selectedCount = 0;
  for (var si = 0; si < visibleSessions.length; si++) {
    if (selectedKeys.hasOwnProperty(batchSelectionKey(selectedDate, visibleSessions[si]))) selectedCount++;
  }

  var aggregates = (aggregatesData && Array.isArray(aggregatesData.aggregates)) ? aggregatesData.aggregates : [];
  var partition = partitionSessions(sessions, aggregates);
  var items = applyVisibilityFilter(partition.items, visibleSessions);
  var listCounts = countVisibilityItems(items, sessions.length);

  return jsxs('div', { style: { display: 'flex', flexDirection: 'column', gap: '12px', padding: '0 4px' }, children: [
    jsxs('div', { children: [
      jsx('h2', { style: { fontSize: '18px', fontWeight: 600, margin: '0 0 4px 0' }, children: formatLongDate(sanitize(dayData.date || selectedDate)) }, 'day-title'),
      jsx('p', { className: 'text-sm text-muted-foreground', style: { margin: 0 }, children: sessions.length + ' sessions' }, 'day-count')
    ] }, 'day-heading'),

    jsx(RollupSection, { ctx: ctx, date: selectedDate, sessions: sessions, batchLocked: batchLocked }, 'rollup-' + selectedDate),

    jsxs('div', { className: 'flex items-center gap-2', style: { fontSize: '13px' }, children: [
      jsxs('label', { className: 'flex items-center gap-1', style: { cursor: 'pointer' }, children: [
        jsx('input', { type: 'checkbox', checked: showAutoTitled, onChange: handleToggleAutoTitled, 'aria-label': 'Show agent-generated sessions' }, 'auto-titled-input'),
        'Show agent-generated sessions'
      ] }, 'auto-titled-label'),
      jsx('span', { role: 'status', className: 'text-xs text-muted-foreground', children: listCounts.shown + ' shown \u00b7 ' + listCounts.hidden + ' auto-titled hidden' }, 'shown-count')
    ] }, 'day-visibility'),

    visibleSessions.length > 0 && jsxs('div', { style: { display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '8px', fontSize: '13px' }, children: [
      jsx('span', { role: 'status', children: selectedCount + ' selected' }, 'selected-count'),
      jsx(Button, { onClick: function () { handleSelectAll(visibleSessions); }, disabled: batchLocked, children: 'Select all' }, 'select-all'),
      jsx(Button, { onClick: handleClearSelection, disabled: batchLocked, children: 'Clear selection' }, 'clear-selection'),
      jsxs('label', { className: 'flex items-center gap-1', style: { cursor: 'pointer', fontSize: '13px' }, children: [
        jsx('input', { type: 'checkbox', checked: regenerateCurrent, onChange: function (e) { setRegenerateCurrent(!!e.target.checked); }, disabled: batchLocked }, 'regenerate-current-input'),
        'Regenerate already current'
      ] }, 'regenerate-current-label'),
      jsx(Button, { onClick: function () { handleSubmitBatch(visibleSessions); }, disabled: selectedCount === 0 || batchLocked, children: 'Summarize selected (' + selectedCount + ')' }, 'summarize-selected'),
      jsxs('label', { className: 'flex items-center gap-1', style: { cursor: 'pointer', fontSize: '13px' }, children: [
        jsx('input', { type: 'checkbox', checked: includeChain, onChange: function (e) { setIncludeChain(!!e.target.checked); }, disabled: batchLocked, 'aria-label': 'Include whole chain (earlier and later days)' }, 'include-chain-input'),
        'Include whole chain (earlier and later days)'
      ] }, 'include-chain-label'),
      jsx(Button, {
        onClick: function () { handleOpenAggregateForm(visibleSessions); },
        disabled: !canCombine(selectedCount, includeChain) || batchLocked || aggregateSubmitting,
        children: 'Combine into one session (' + selectedCount + ')'
      }, 'combine-into-one'),
      jsx('span', { role: 'status', style: { fontSize: '12px', color: 'var(--ui-text-secondary)' }, children: batchProgressText(batchStatus) }, 'batch-progress'),
      batchError && jsx('span', { role: 'alert', style: { fontSize: '12px', color: 'var(--ui-red)' }, children: batchError }, 'batch-error')
    ] }, 'day-batch-toolbar'),

    (aggregateFormOpen || aggregateStatus || aggregateError) && jsxs('div', {
      ref: aggregateFormRef,
      style: { display: 'flex', flexDirection: 'column', gap: '8px', padding: '10px', borderRadius: '6px', border: '1px solid var(--ui-stroke-secondary)', fontSize: '13px' },
      children: [
        aggregateFormOpen && jsxs('div', {
          style: { display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '8px' },
          children: [
            jsx('input', {
              type: 'text',
              value: aggregateTitle,
              onChange: function (e) { setAggregateTitle(e.target.value); },
              maxLength: 120,
              'aria-label': 'Super Session title',
              style: { flex: '1 1 220px', padding: '6px 8px', borderRadius: '4px', border: '1px solid var(--ui-stroke-secondary)', background: 'var(--ui-bg-secondary)', color: 'var(--ui-text-primary)', fontSize: '13px' }
            }, 'aggregate-title-input'),
            includeChain && jsx('div', { style: { flex: '1 1 100%', fontSize: '12px', color: 'var(--ui-text-secondary)' }, children:
              'This summarizes the whole conversation, including days other than ' + sanitize(selectedDate) + '.'
            }, 'aggregate-chain-hint'),
            jsx(Button, {
              onClick: function () { handleCreateAggregate(visibleSessions); },
              disabled: !canCombine(selectedCount, includeChain) || batchLocked || aggregateSubmitting || !String(aggregateTitle).trim(),
              children: 'Create and summarize'
            }, 'aggregate-create'),
            jsx(Button, {
              onClick: function () { setAggregateFormOpen(false); setAggregateError(''); },
              disabled: aggregateSubmitting,
              children: 'Cancel'
            }, 'aggregate-cancel')
          ]
        }, 'aggregate-form'),
        aggregateStatus && !aggregateError && jsx('div', { role: 'status', style: { fontSize: '12px', color: 'var(--ui-text-secondary)' }, children: aggregateStatus }, 'aggregate-status'),
        aggregateError && jsx('div', { role: 'alert', style: { fontSize: '12px', color: 'var(--ui-red)' }, children: aggregateError }, 'aggregate-error')
      ]
    }, 'aggregate-form-container'),

    items.length > 0 && jsxs('div', { children: [
      jsx('h3', { style: { fontSize: '14px', fontWeight: 600, margin: '0 0 8px 0' }, children: listCounts.shown + (listCounts.shown === 1 ? ' Session' : ' Sessions') }, 'session-list-heading'),
      items.map(function (item, idx) {
        if (item.type === 'aggregate') {
          var aggId = (item.aggregate && item.aggregate.aggregate_id) ? String(item.aggregate.aggregate_id) : ('idx-' + idx);
          return jsx(SuperSessionCard, {
            ctx: ctx,
            aggregate: item.aggregate,
            date: dayData.date || selectedDate,
            daySessions: item.daySessions,
            onOpen: handleOpenSession,
            batchLocked: batchLocked
          }, 'aggregate-' + (dayData.date || selectedDate) + '-' + aggId);
        }
        var s = item.session;
        var sKey = batchSelectionKey(selectedDate, s);
        return jsx(SessionCard, {
          session: s,
          onOpen: handleOpenSession,
          ctx: ctx,
          date: dayData.date || selectedDate,
          selected: selectedKeys.hasOwnProperty(sKey),
          selectionDisabled: batchLocked,
          batchMemberStatus: memberStatuses[sKey] || '',
          onToggleSelect: handleToggleSelect,
          batchLocked: batchLocked
        }, sessionKey(s, dayData.date || selectedDate));
      })
    ] }, 'day-session-list'),

    items.length === 0 && aggregates.length === 0 && jsx(EmptyState, {
      title: sessions.length > 0 ? 'All sessions for this day are hidden by the visibility filter.' : 'No sessions recorded for this day.'
    }, 'day-empty-state')
  ] });
}

function CalendarPage({ ctx }) {
  var chicagoNow = getChicagoNow();
  var todayStr = formatDate(chicagoNow.year, chicagoNow.month, chicagoNow.day);

  var _state = useState({ viewYear: chicagoNow.year, viewMonth: chicagoNow.month, selectedDate: todayStr });
  var state = _state[0];
  var setState = _state[1];

  var { data, isLoading, error, refetch } = useQuery({
    queryKey: ['summarization-calendar', 'month', state.viewYear, state.viewMonth],
    queryFn: function () {
      return ctx.rest('/month?year=' + state.viewYear + '&month=' + (state.viewMonth + 1));
    }
  });

  var monthDayMap = {};
  if (data && Array.isArray(data.days)) {
    for (var i = 0; i < data.days.length; i++) {
      monthDayMap[data.days[i].date] = data.days[i];
    }
  }

  function navigatePrev() {
    setState(function (s) {
      var newMonth = s.viewMonth - 1;
      var newYear = s.viewYear;
      if (newMonth < 0) { newMonth = 11; newYear--; }
      return { viewYear: newYear, viewMonth: newMonth, selectedDate: null };
    });
  }

  function navigateNext() {
    setState(function (s) {
      var newMonth = s.viewMonth + 1;
      var newYear = s.viewYear;
      if (newMonth > 11) { newMonth = 0; newYear++; }
      return { viewYear: newYear, viewMonth: newMonth, selectedDate: null };
    });
  }

  function navigateToday() {
    setState({ viewYear: chicagoNow.year, viewMonth: chicagoNow.month, selectedDate: todayStr });
  }

  function handleDayClick(dateStr) {
    setState(function (s) { return { viewYear: s.viewYear, viewMonth: s.viewMonth, selectedDate: dateStr }; });
  }

  if (isLoading) {
    return jsx(EmptyState, { title: 'Loading calendar\u2026' })
  }

  if (error) {
    return jsx(ErrorState, {
      title: 'Failed to load month',
      description: error.message ?? String(error),
      children: jsx(Button, { onClick: function () { refetch(); }, children: 'Retry' })
    })
  }

  var cells = buildCalendarGrid(state.viewYear, state.viewMonth);

  return jsxs('div', { style: { display: 'flex', flexDirection: 'column', gap: '16px', height: '100%', minHeight: 0, padding: '24px', boxSizing: 'border-box' }, children: [
    jsxs('div', { className: 'flex items-center gap-2', children: [
      jsx(Button, { onClick: navigatePrev, 'aria-label': 'Previous month', children: 'Prev' }),
      jsx('span', { className: 'text-lg font-medium text-center', style: { minWidth: '10rem' }, children: monthTitle(state.viewYear, state.viewMonth) }),
      jsx(Button, { onClick: navigateNext, 'aria-label': 'Next month', children: 'Next' }),
      jsx(Button, { onClick: navigateToday, 'aria-label': 'Go to current month', children: 'Today' })
    ] }),

    jsx('div', { style: GRID_STYLE, role: 'grid', 'aria-label': 'Calendar for ' + monthTitle(state.viewYear, state.viewMonth), children:
      WEEKDAY_SHORT.map(function (d) {
        return jsx('div', { key: d, className: 'text-center text-xs font-medium text-muted-foreground', style: { padding: '4px 0' }, children: d }, d);
      })
    }),

    jsx('div', { style: GRID_STYLE, children:
      cells.map(function (cell, idx) {
        var dateStr = formatDate(cell.year, cell.month, cell.day);
        var dayData = cell.current && monthDayMap ? monthDayMap[dateStr] : null;
        var isToday = dateStr === todayStr;
        var isSelected = dateStr === state.selectedDate;
        return jsx(DayCell, {
          cell: cell,
          dayData: dayData,
          isToday: isToday,
          isSelected: isSelected,
          onClick: handleDayClick
        }, dateStr + '-' + idx);
      })
    }),

    jsx('div', { className: 'flex items-center text-xs text-muted-foreground', style: { gap: '16px' }, children: [
      jsxs('span', { className: 'flex items-center gap-1', children: [
        jsx('span', { style: Object.assign({}, DOT_STYLE, { background: 'var(--ui-blue)' }) }),
        'sessions'
      ] }),
      jsxs('span', { className: 'flex items-center gap-1', children: [
        jsx('span', { style: Object.assign({}, DOT_STYLE, { background: 'var(--ui-success)' }) }),
        'recap (fresh)'
      ] }),
      jsxs('span', { className: 'flex items-center gap-1', children: [
        jsx('span', { style: Object.assign({}, DOT_STYLE, { background: 'var(--ui-status-warning)' }) }),
        'recap (stale)'
      ] })
    ] }),

    state.selectedDate
      ? jsx('div', { style: { flex: 1, minHeight: 0, overflow: 'auto' }, children: jsx(DayDetailPanel, { ctx: ctx, selectedDate: state.selectedDate }) })
      : null
  ] });
}

export default {
  id: 'summarization-calendar',
  name: 'Calendar',
  defaultEnabled: false,
  register(ctx) {
    ctx.registerMany([
      {
        id: 'page',
        area: ROUTES_AREA,
        data: { path: '/calendar' },
        render: () => jsx(CalendarPage, { ctx })
      },
      {
        id: 'nav',
        area: SIDEBAR_NAV_AREA,
        data: { path: '/calendar', label: 'Calendar', codicon: 'calendar' }
      }
    ])
  }
}
