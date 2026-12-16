// format.js — pure text formatting. No DOM, no fetch, no storage; unit-tested
// under node --test (static/tests/format.test.js).

/** @param {number} n @param {string} word @param {string} [many] */
export function plural(n, word, many) {
  return `${n.toLocaleString('en-US')} ${n === 1 ? word : (many ?? word + 's')}`;
}

/** @param {number} n */
export function fmtBytes(n) {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(n < 10240 ? 1 : 0)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}

/** "just now", "42 s ago", "3 min ago", "2 h ago", "3 days ago", else a date.
 *  @param {number} tsSeconds @param {number} nowMs */
export function fmtAge(tsSeconds, nowMs) {
  const d = Math.max(0, Math.round(nowMs / 1000 - tsSeconds));
  if (d < 5) return 'just now';
  if (d < 60) return `${d} s ago`;
  if (d < 3600) return `${Math.floor(d / 60)} min ago`;
  if (d < 86400) return `${Math.floor(d / 3600)} h ago`;
  if (d < 86400 * 14) return plural(Math.floor(d / 86400), 'day') + ' ago';
  return isoDate(tsSeconds);
}

/** @param {number} tsSeconds */
export function isoDate(tsSeconds) {
  return new Date(tsSeconds * 1000).toISOString().slice(0, 10);
}

/** A deadline relative to now, in whole UTC days: "today", "in 3 days",
 *  "4 days ago". @param {number} tsSeconds @param {number} nowMs */
export function relDays(tsSeconds, nowMs) {
  const day = 86400;
  const a = Math.floor(tsSeconds / day);
  const b = Math.floor(nowMs / 1000 / day);
  const n = a - b;
  if (n === 0) return 'today';
  if (n === 1) return 'tomorrow';
  if (n === -1) return 'yesterday';
  return n > 0 ? `in ${plural(n, 'day')}` : `${plural(-n, 'day')} ago`;
}

/** "2026-12-11 (4 days ago)" — the form every date in the panel takes.
 *  @param {number} tsSeconds @param {number} nowMs */
export function dateWithRel(tsSeconds, nowMs) {
  return `${isoDate(tsSeconds)} (${relDays(tsSeconds, nowMs)})`;
}

/** The scanner writes dates as "2026-12-11 (UTC)"; the page knows today, so it
 *  adds how far that is: "2026-12-11 (UTC, 4 days ago)".
 *  @param {string} text @param {number} nowMs */
export function withRelDates(text, nowMs) {
  return text.replace(/\b(\d{4})-(\d{2})-(\d{2}) \(UTC\)/g, (all, y, m, d) => {
    const ts = Date.UTC(Number(y), Number(m) - 1, Number(d)) / 1000;
    return Number.isFinite(ts) ? `${y}-${m}-${d} (UTC, ${relDays(ts, nowMs)})` : all;
  });
}

const EPOCH_KEY = /(^|_)(created|updated|date|deadline|due_date|expires|expires_at|timestamp|time|at|last_login|last_used|arrival_date|available_on|current_deadline|period_start|period_end|start|end)$/;
const EPOCH_MIN = 946684800;    // 2000-01-01
const EPOCH_MAX = 4102444800;   // 2100-01-01

/** A number that is plausibly a Unix time under a time-ish key → UTC text.
 *  @param {string|number} key @param {unknown} value */
export function epochText(key, value) {
  if (typeof value !== 'number' || !Number.isFinite(value)) return '';
  if (!EPOCH_KEY.test(String(key))) return '';
  const secs = value > EPOCH_MAX * 10 ? value / 1000 : value;
  if (secs < EPOCH_MIN || secs > EPOCH_MAX) return '';
  return new Date(secs * 1000).toISOString().replace('T', ' ').replace(/:\d\d\.\d{3}Z$/, ' UTC');
}

const SECRET_KEY = /^(secret|client_secret|secret_key|api_key|private_key|password|signing_secret|ephemeral_key_secret)$/;
const SECRET_VALUE = /^(sk|rk|whsec|ek|uk)_(live|test)_[A-Za-z0-9]{8,}|_secret_[A-Za-z0-9]{8,}/;

/** One policy for every view: a value is masked when its key names a secret
 *  or its shape is one. Masking is a shoulder-surfing guard: one click shows
 *  it, nothing is withheld. @param {string|number} key @param {unknown} value */
export function isSecret(key, value) {
  if (typeof value !== 'string' || value.length < 8) return false;
  return SECRET_KEY.test(String(key).replace(/^.*[.[\]]/, '')) || SECRET_VALUE.test(value);
}

/** The masked form: the prefix and the last four, the way Stripe redacts.
 *  @param {string} value */
export function maskSecret(value) {
  const m = /^([a-z]+_(?:live|test)_|[a-z]+_)/.exec(value);
  const head = m ? m[1] : '';
  return `${head}••••${value.slice(-4)}`;
}

/** @param {string|number} key */
export function humanize(key) {
  const s = String(key).replace(/[_[\]]+/g, ' ').replace(/\s+/g, ' ').trim()
    .replace(/\b[a-z]+\b/g, (w) => WORD_FORM[w] ?? w);
  return s ? s[0].toUpperCase() + s.slice(1) : '';
}

/** How a verified mutation was checked, as one sentence: the record starts
 *  with its date ("2026-12-15: document written from …").
 *  @param {string} verified */
export function checkedLine(verified) {
  const m = /^(\d{4}-\d{2}-\d{2}):\s*(.*)$/s.exec(verified.trim());
  if (!m) return `Its document was checked by hand, so it can be sent. ${verified}`;
  const rest = m[2] ? m[2][0].toUpperCase() + m[2].slice(1) : '';
  return `Its document was checked by hand on ${m[1]}, so it can be sent. ${rest}`.trim();
}

/** Words that keep their own spelling when a wire name is read aloud. */
const WORD_FORM = /** @type {Record<string, string>} */ ({
  api: 'API', apk: 'APK', pci: 'PCI', url: 'URL', urls: 'URLs', id: 'ID', ids: 'IDs', ip: 'IP',
  sso: 'SSO', saml: 'SAML', oauth: 'OAuth', wifi: 'Wi-Fi', dba: 'DBA', mcc: 'MCC', ssn: 'SSN',
  vat: 'VAT', iban: 'IBAN', bic: 'BIC', pdf: 'PDF', csv: 'CSV', ach: 'ACH', sepa: 'SEPA',
});

/** Minor units → money text, with the currency's own exponent.
 *  @param {number} amount @param {string} currency */
export function money(amount, currency) {
  const cur = String(currency || '').toUpperCase();
  let digits;
  try {
    digits = new Intl.NumberFormat('en-US', { style: 'currency', currency: cur })
      .resolvedOptions().maximumFractionDigits ?? 2;
  } catch {
    return `${amount.toLocaleString('en-US')} ${cur}`;
  }
  const value = amount / 10 ** digits;
  return new Intl.NumberFormat('en-US', {
    style: 'currency', currency: cur, currencyDisplay: 'narrowSymbol',
  }).format(value) + (cur === 'USD' ? '' : ` ${cur}`);
}

/** Short text for any scalar, cut to `max` with an ellipsis.
 *  @param {unknown} v @param {number} [max] */
export function scalarText(v, max = 160) {
  let s;
  if (v === null) s = 'null';
  else if (v === undefined) s = '—';
  else if (typeof v === 'string') s = v;
  else if (typeof v === 'object') s = JSON.stringify(v);
  else s = String(v);
  return s.length > max ? s.slice(0, max - 1) + '…' : s;
}

/** @param {string} s */
export function sentence(s) {
  const t = String(s).trim();
  if (!t) return '';
  return /[.!?…]$/.test(t) ? t : t + '.';
}
