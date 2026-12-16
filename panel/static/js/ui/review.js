// review.js — the carbon copy. The server re-reads the live object, keeps only
// what differs, and hands back the exact request with a one-time token bound
// to it. The owner reads the copy, confirms, and the request is sent once.
// Closing the review without sending discards the token on the server.

import { h, mount, icon } from '../dom.js';
import { post, upload, ApiError } from '../api.js';
import { store, refresh } from '../store.js';
import { fmtAge, fmtBytes, plural, scalarText, checkedLine } from '../lib/format.js';
import { routeHash, confirmWord } from '../lib/routes.js';
import { requestSlip } from './answer.js';
import { jsonTree } from './json.js';
import { stamp, liveStamp, button, note, copyButton } from './parts.js';

/** @typedef {import('../types.js').Node} Node */
/** @typedef {import('../types.js').Preview} Preview */
/** @typedef {import('../types.js').Receipt} Receipt */
/** @typedef {import('../types.js').Args} Args */

/** @param {unknown} v */
function cellValue(v) {
  if (v === null || v === undefined) return h('span', { class: 'muted' }, '—');
  if (v === '') return h('em', { class: 'diff__clear' }, 'cleared');
  return h('span', { class: 'mono' }, scalarText(v, 200));
}

/** A verified mutation's card in the review: what it does, what undoes it,
 *  and how its document was checked. @param {import('../types.js').Verified} v */
function verifiedCard(v) {
  return h('section', { class: 'review__sec review__verified' },
    h('h3', { class: 'review__h' }, stamp('Verified mutation', 'carbon', true)),
    h('p', null, v.what),
    h('p', null, 'Undone by ', h('a', { class: 'mono', href: routeHash(v.undoRoute, {}) }, v.undo),
      '. The answer is read again from ', h('a', { class: 'mono', href: routeHash(v.after, {}) }, v.after.split('name=')[1] ?? v.after), ' after the send.'),
    h('p', { class: 'muted' }, checkedLine(v.verified)));
}

/** The file an upload carries, as the server read it. @param {NonNullable<import('../types.js').Request['files']>} files */
function fileCard(files) {
  return h('section', { class: 'review__sec' }, h('h3', { class: 'review__h' }, files.length === 1 ? 'The file' : 'The files'),
    h('dl', { class: 'review__file' }, files.map((f) => [
      h('dt', null, 'Name'), h('dd', { class: 'mono' }, f.filename),
      h('dt', null, 'Type'), h('dd', { class: 'mono' }, f.type),
      h('dt', null, 'Size'), h('dd', { class: 'num' }, `${fmtBytes(f.size)} (${f.size.toLocaleString('en-US')} bytes)`),
      h('dt', null, 'SHA-256'), h('dd', { class: 'mono review__digest' }, f.sha256),
    ])),
    h('p', { class: 'muted' }, 'These are the bytes the server read. The confirm sends exactly them, once; a different file is a different request.'));
}

/** Answers the panel server gives before anything leaves: bad input, the
 *  session, read-only, unknown route, a refused or stale token. */
const REFUSED_BEFORE_SENDING = new Set([400, 401, 403, 404, 409, 422]);

/** @param {{node: Node, args: Args, onDone: () => void, opener: HTMLElement, file?: File}} o */
export function openReview(o) {
  const { node, args } = o;
  const route = node.route;
  const isDelete = route.kind === 'delete';
  const isUpload = route.kind === 'upload';
  const ctl = new AbortController();
  /** @type {string | null} */
  let token = null;
  let sent = false;
  /** Where to look when a send's fate is unknown: the object it edits, the
   *  file list, or the verified mutation's own list.
   *  @type {string | null} */
  let checkAt = node.form.twin ?? (isUpload ? 'GET /v1/files' : null);

  const body = h('div', { class: 'review__body' });
  const titleId = 'review-title';
  const dialog = h('dialog', { class: 'review', 'aria-labelledby': titleId },
    h('header', { class: 'review__head' },
      h('div', null,
        h('p', { class: 'kicker' }, isDelete ? 'Delete · review' : isUpload ? 'Upload · review' : 'Write · review'),
        h('h2', { class: 'review__title', id: titleId }, 'Review the request')),
      h('button', { type: 'button', class: 'btn btn--quiet btn--icon', 'aria-label': 'Close the review', onclick: () => dialog.close() }, icon('close'))),
    body);
  document.body.append(dialog);
  /** After the send the dialog holds a receipt, not a review. @param {string} t */
  const retitle = (t) => {
    const title = dialog.querySelector(`#${titleId}`);
    const kicker = dialog.querySelector('.review__head .kicker');
    if (title) title.textContent = t;
    if (kicker) kicker.textContent = isDelete ? 'Delete · receipt' : isUpload ? 'Upload · receipt' : 'Write · receipt';
  };
  dialog.addEventListener('close', () => {
    ctl.abort();
    if (token && !sent) post('discard', { a: store.account, token }).catch(() => { /* expires anyway */ });
    dialog.remove();
    if (sent) o.onDone();
    else if (o.opener.isConnected) o.opener.focus();
  });
  mount(body, h('p', { class: 'waiting', role: 'status' }, h('span', { class: 'waiting__rule' }),
    o.file ? 'Handing the file to the server and building the request…' : 'Re-reading the live values and building the request…'));
  dialog.showModal();

  const asked = o.file
    ? upload(o.file, { a: store.account, id: route.id, part: 'file', args }, ctl.signal)
    : post('preview', { a: store.account, id: route.id, args }, ctl.signal);
  asked.then(
    (p) => show(/** @type {Preview} */ (p)),
    (e) => {
      if (ctl.signal.aborted) return;
      mount(body, note('bad', `The request could not be built: ${e instanceof Error ? e.message : String(e)}`),
        h('div', { class: 'review__foot' }, button({ variant: 'quiet', label: 'Close', onclick: () => dialog.close() })));
    });

  /** @param {Preview} p */
  function show(p) {
    token = p.token;
    if (p.verified) checkAt = p.verified.reads[0] ?? checkAt;
    const now = Date.now();
    // nothing to compare with (an upload creates; a mutation's variables are
    // not fields of anything read): two columns, not a column of "not known"
    const compared = p.changes.some((c) => c.known);
    const diff = p.changes.length ? h('table', { class: 'diff' },
      h('caption', { class: 'sr' }, compared ? 'What the request changes' : 'What the request sends'),
      h('thead', null, h('tr', null, h('th', { scope: 'col' }, 'Field'),
        compared ? h('th', { scope: 'col' }, 'Live now') : null,
        h('th', { scope: 'col' }, compared ? 'Will become' : 'Sent as'))),
      h('tbody', null, p.changes.map((c) => h('tr', null,
        h('th', { scope: 'row', class: 'mono' }, c.field),
        compared ? h('td', null, c.known ? cellValue(c.before) : h('span', { class: 'muted' }, 'not known')) : null,
        h('td', { class: 'diff__after' }, cellValue(c.after))))))
      : null;

    const twin = p.twin
      ? h('p', { class: 'review__twin' }, 'Compared with ', h('a', { class: 'mono', href: routeHash(p.twin.id, {}) }, p.twin.id),
        `, read ${fmtAge(p.twin.at, now)} (${p.twin.status}).`)
      : null;

    const unchanged = p.unchanged.length ? h('details', { class: 'review__same' },
      h('summary', null, `${plural(p.unchanged.length, 'field')} already hold these values and are left out`),
      h('p', { class: 'mono review__same-list' }, p.unchanged.join(', '))) : null;

    const sendable = p.sendable && p.writesEnabled && !!p.token;
    const why = !p.writesEnabled
      ? note('carbon', stamp('Read-only', 'carbon'), ' The panel was started without --allow-writes, so nothing can be sent. This copy shows exactly what would be.')
      : !p.sendable ? note('warn', stamp('Not sendable', 'warn'), ' ', p.why || 'This request cannot be sent from the panel.')
        : null;

    /** @type {HTMLElement | null} */
    let confirmBox = null;
    const sendBtn = button({ variant: isDelete ? 'danger' : 'primary', label: isDelete ? 'Delete it, once' : isUpload ? 'Upload it, once' : 'Send it, once', disabled: true });
    // a delete, and a verified mutation, want the id of what they act on typed
    const verifiedWord = p.verified ? String(Object.values(p.target ?? {}).find((v) => typeof v === 'string' && v) ?? '') : '';
    if (sendable) {
      if (isDelete || verifiedWord) {
        const word = verifiedWord || confirmWord(route.id, p.target);
        const input = h('input', { class: 'input input--mono', id: 'confirm-word', autocomplete: 'off', spellcheck: 'false' });
        input.addEventListener('input', () => { sendBtn.disabled = input.value.trim() !== word; });
        confirmBox = h('div', { class: 'review__confirm' },
          h('label', { for: 'confirm-word', class: 'field__label' }, 'Type ', h('code', null, word), isDelete ? ' to delete it' : ' to send this mutation for it'),
          input);
      } else {
        const box = h('input', { type: 'checkbox', id: 'confirm-check' });
        box.addEventListener('change', () => { sendBtn.disabled = !box.checked; });
        confirmBox = h('div', { class: 'review__confirm review__confirm--check' }, box,
          h('label', { for: 'confirm-check' }, isUpload
            ? 'I have read this copy and want this file sent to Stripe once.'
            : 'I have read this copy and want this request sent to Stripe once.'));
      }
      sendBtn.addEventListener('click', () => send(p));
    }

    const files = p.request?.files ?? [];
    mount(body,
      h('p', { class: 'review__route' }, h('code', null, route.id)),
      why,
      p.verified ? verifiedCard(p.verified) : null,
      files.length ? fileCard(files) : null,
      p.changes.length ? h('section', { class: 'review__sec' }, h('h3', { class: 'review__h' }, files.length ? 'With it' : compared ? 'What changes' : 'What it sends'), twin, diff)
        : files.length ? null
          : h('section', { class: 'review__sec' }, note('quiet', p.twin
            ? 'Nothing differs from the live values: there is nothing to send.'
            : 'The request carries no fields.'), twin),
      unchanged,
      h('section', { class: 'review__sec' }, requestSlip(p.request, { carbon: true, title: 'Carbon copy — the exact request' })),
      h('div', { class: 'review__foot' }, confirmBox,
        h('div', { class: 'review__btns' },
          button({ variant: 'quiet', label: sendable ? 'Cancel' : 'Close', onclick: () => dialog.close() }),
          sendable ? sendBtn : null)));
    /** @type {HTMLElement | null} */ (dialog.querySelector('#confirm-check, #confirm-word') ?? dialog.querySelector('.review__btns button'))?.focus();
  }

  /** @param {Preview} p */
  async function send(p) {
    if (!p.token) return;
    sent = true;
    mount(body, h('p', { class: 'waiting', role: 'status' }, h('span', { class: 'waiting__rule' }), 'Sending, once…'));
    try {
      const r = /** @type {Receipt} */ (await post('confirm', { a: store.account, token: p.token }));
      receipt(r);
      void refresh();
    } catch (e) {
      const err = e instanceof ApiError ? e : null;
      const msg = e instanceof Error ? e.message : String(e);
      const twinId = checkAt;
      // "Not sent" only when the server says it refused before sending; a
      // dropped connection or a server error after the confirm may have sent it
      const refused = !!err && !err.unsure && REFUSED_BEFORE_SENDING.has(err.status);
      mount(body,
        !refused
          ? h('div', { class: 'receipt' }, stamp('Unsure', 'warn', true),
            h('p', { class: 'receipt__lede' }, err?.unsure
              ? 'It was sent once and not resent. It may have landed.'
              : 'The panel server did not answer clearly after the confirm, so it may have been sent. It was not resent.'),
            h('p', null, msg),
            twinId ? h('p', null, 'Read ', h('a', { class: 'mono', href: routeHash(twinId, {}) }, twinId), ' to see whether it did.') : null)
          : h('div', { class: 'receipt' }, stamp('Not sent', 'bad', true), h('p', { class: 'receipt__lede' }, msg)),
        h('div', { class: 'review__foot' }, h('div', { class: 'review__btns' }, button({ variant: 'quiet', label: 'Close', onclick: () => dialog.close() }))));
      retitle(refused ? 'Not sent' : 'Sent once, outcome unknown');
      if (refused) sent = false;
    }
  }

  /** @param {Receipt} r */
  function receipt(r) {
    const tone = r.unsure ? 'warn' : r.ok ? 'ok' : 'bad';
    const word = r.unsure ? 'Unsure' : r.ok ? (isUpload ? 'Uploaded' : 'Sent') : 'Refused';
    const b = /** @type {Record<string, unknown> | null} */ (r.body && typeof r.body === 'object' ? r.body : null);
    const fileId = r.ok && typeof b?.id === 'string' && b.id.startsWith('file_') ? b.id : '';
    mount(body,
      h('div', { class: 'receipt' },
        stamp(word, tone, true),
        fileId ? h('div', { class: 'receipt__id' },
          h('p', { class: 'receipt__k' }, 'The file’s id'),
          h('p', { class: 'receipt__v' }, h('code', null, fileId), copyButton(() => fileId, 'Copy the file id')),
          h('p', { class: 'muted' }, 'Every route that wants a document takes this id: paste it into the field that asked for the file.')) : null,
        h('p', { class: 'receipt__lede' }, r.unsure
          ? `Stripe answered ${r.status}. It was sent once and not resent, so it may have landed.`
          : r.ok ? `Stripe answered ${r.status} in ${r.ms} ms.` : `Stripe answered ${r.status}: nothing changed.`,
        r.ok ? [' ', liveStamp(r.liveness)] : null),
        r.unsure ? h('p', null, r.unsure) : null,
        r.unsure && checkAt
          ? h('p', null, 'Read ', h('a', { class: 'mono', href: routeHash(checkAt, {}) }, checkAt), ' to see whether it did.')
          : null,
        r.reread ? h('p', { class: 'muted' }, `The live values were read again (${r.reread.status}).`) : null,
        r.isJson ? jsonTree(r.body, { reveal: store.reveal }).el : h('pre', { class: 'slip__raw' }, scalarText(r.body, 4000)),
        h('details', { class: 'review__same' }, h('summary', null, 'The request as sent'), requestSlip(r.request))),
      h('div', { class: 'review__foot' }, h('div', { class: 'review__btns' },
        button({ variant: 'primary', label: r.ok && !isUpload && r.reread ? 'Continue from the new live values' : 'Done', onclick: () => dialog.close() }))));
    retitle(r.ok ? (isUpload ? 'Uploaded once' : 'Sent once') : r.unsure ? 'Sent once, outcome unknown' : 'Refused by Stripe');
    /** @type {HTMLElement | null} */ (body.querySelector('.review__btns button'))?.focus();
  }
}
