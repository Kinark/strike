// review.js — sending a change. The server sends every value at once, beside
// a read of the live object; the dialog then shows what changed, Stripe's
// answer and the exact request (the carbon copy).

import { h, mount, icon } from '../dom.js';
import { post, upload, ApiError } from '../api.js';
import { store, refresh } from '../store.js';
import { fmtBytes, humanize, plural, scalarText } from '../lib/format.js';
import { requestSlip } from './answer.js';
import { jsonTree } from './json.js';
import { stamp, liveStamp, button, note, copyButton } from './parts.js';
import { watchedSend } from './sending.js';
import { stoppedSays } from '../lib/plain.js';

/** @typedef {import('../types.js').Node} Node */
/** @typedef {import('../types.js').Receipt} Receipt */
/** @typedef {import('../types.js').Args} Args */

/** An empty value is "empty" before the send and "cleared" after it.
 *  @param {unknown} v @param {boolean} [after] */
function cellValue(v, after = false) {
  if (v === null || v === undefined) return h('span', { class: 'muted' }, '—');
  if (v === '') return after ? h('em', { class: 'diff__clear' }, 'cleared') : h('span', { class: 'muted' }, 'empty');
  return h('span', { class: 'mono' }, scalarText(v, 200));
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
    h('p', { class: 'muted' }, 'These are the bytes the server read and sent, once.'));
}

/** Answers the panel server gives before anything leaves: bad input, the
 *  session, an unknown route, a request it cannot build. */
const REFUSED_BEFORE_SENDING = new Set([400, 401, 404, 422]);

/** What Stripe said went wrong, in its own sentence. @param {unknown} body */
function stripeMessage(body) {
  const err = body && typeof body === 'object' ? /** @type {Record<string, unknown>} */ (body).error : null;
  const msg = err && typeof err === 'object' ? /** @type {Record<string, unknown>} */ (err).message : null;
  return typeof msg === 'string' ? msg : '';
}

/** Send a change now and show what happened. `plain` is the version the plain
 *  pages use: fields by their plain labels, the request folded under
 *  "technical", plain words throughout.
 *  @param {{node: {route: {id: string, kind: string}, form: {twin: string | null}}, args: Args,
 *    onDone: () => void, opener: HTMLElement, file?: File,
 *    attach?: {field: string, key: string},
 *    plain?: {labels: Record<string, string>}}} o */
export function sendChange(o) {
  const { node, args } = o;
  const route = node.route;
  const plain = o.plain ?? null;
  /** @param {string} field */
  const fieldName = (field) => (plain ? plain.labels[field] ?? humanize(field) : field);
  const isUpload = route.kind === 'upload';
  // a requirement's document: the file is uploaded, then its id written where it was asked
  const attach = o.file ? o.attach : undefined;
  const ctl = new AbortController();
  let sent = false;

  const body = h('div', { class: 'review__body' });
  const titleId = 'review-title';
  const dialog = h('dialog', { class: 'review', 'aria-labelledby': titleId },
    h('header', { class: 'review__head' },
      h('div', null,
        h('p', { class: 'kicker' }, plain ? 'What happened' : isUpload ? 'Upload' : route.kind === 'delete' ? 'Delete' : 'Write'),
        h('h2', { class: 'review__title', id: titleId }, isUpload ? 'Uploading…' : 'Sending…')),
      h('button', { type: 'button', class: 'btn btn--quiet btn--icon', 'aria-label': 'Close', onclick: () => dialog.close() }, icon('close'))),
    body);
  document.body.append(dialog);
  /** @param {string} t */
  const retitle = (t) => {
    const title = dialog.querySelector(`#${titleId}`);
    if (title) title.textContent = t;
  };
  const closeBtn = (/** @type {string} */ label) => h('div', { class: 'review__foot' }, h('div', { class: 'review__btns' },
    button({ variant: 'primary', label, onclick: () => dialog.close() })));
  dialog.addEventListener('close', () => {
    ctl.abort();
    dialog.remove();
    if (sent) o.onDone();
    else if (o.opener.isConnected) o.opener.focus();
  });
  // how the send is going, and the question when it repeats one just made
  const wait = h('p', { class: 'waiting__says', role: 'status', tabindex: '-1' });
  mount(body, h('div', { class: 'waiting' }, h('span', { class: 'waiting__rule' }), wait));
  dialog.showModal();

  const file = o.file;
  watchedSend({
    host: wait, what: file ? 'file' : 'change',
    busy: attach ? 'Sending the file to Stripe, then attaching it…' : file ? 'Sending the file to Stripe…' : 'Sending it to Stripe…',
    onAsk: (r) => retitle(r.state === 'sending' ? 'Already on its way' : r.state === 'unknown' ? 'It may have arrived' : 'You just sent this'),
    run: ({ op, again, signal }) => {
      retitle(isUpload ? 'Uploading…' : 'Sending…');
      ctl.signal.addEventListener('abort', () => post('cancel', { op }).catch(() => {}), { once: true });
      return /** @type {Promise<Receipt>} */ (file
        ? upload(file, { a: store.account, id: route.id, part: 'file', args, op, again: again ? 1 : undefined, ...(attach ?? {}) }, signal, attach ? 'attach' : 'upload')
        : post('write', { a: store.account, id: route.id, args, op, again }, signal));
    },
  }).then(
    (out) => {
      if (ctl.signal.aborted) return;
      if ('kept' in out) { dialog.close(); return; }
      if ('stopped' in out) {
        sent = out.stopped.left;
        mount(body,
          h('div', { class: 'receipt' }, stamp('Stopped', out.stopped.left ? 'bad' : 'quiet', true),
            h('p', { class: 'receipt__lede' }, stoppedSays(out.stopped.left))),
          closeBtn('Close'));
        retitle('Stopped');
        /** @type {HTMLElement | null} */ (body.querySelector('.review__btns button'))?.focus();
        return;
      }
      const w = out.receipt;
      sent = w.sent !== false;
      receipt(w);
      if (sent) void refresh();
    },
    (e) => {
      if (ctl.signal.aborted) return;
      const err = e instanceof ApiError ? e : null;
      const msg = e instanceof Error ? e.message : String(e);
      const refused = !!err && REFUSED_BEFORE_SENDING.has(err.status);
      sent = !refused;
      mount(body,
        h('div', { class: 'receipt' }, stamp(refused ? 'Not sent' : 'Failed', 'bad', true),
          // no answer is not a refusal, and a plain page shows no route
          h('p', { class: 'receipt__lede' }, plain && err?.status === 502
            ? 'Stripe did not answer, so it may or may not have gone through. Sending the same thing again will ask first.' : msg)),
        closeBtn('Close'));
      retitle(refused ? 'Not sent' : 'Failed');
    });

  /** @param {Receipt} r */
  function receipt(r) {
    const changes = r.changes ?? [];
    const unchangedList = r.unchanged ?? [];
    if (r.sent === false) {
      mount(body, note('quiet', r.why || 'The request could not be put together: nothing was sent.'),
        closeBtn('Close'));
      retitle('Nothing to send');
      return;
    }
    const tone = r.ok ? 'ok' : 'bad';
    // the file of a refused attach is with Stripe all the same: only its upload refused means no file
    const landed = attach && r.step === 'attach';
    const word = r.ok ? (attach ? 'Attached' : isUpload ? 'Uploaded' : 'Sent') : 'Refused';
    const said = stripeMessage(r.body) ? ' Stripe says: “' + stripeMessage(r.body) + '”' : '';
    const b = /** @type {Record<string, unknown> | null} */ (r.body && typeof r.body === 'object' ? r.body : null);
    const fileId = plain ? '' : landed && r.file ? r.file
      : r.ok && typeof b?.id === 'string' && b.id.startsWith('file_') ? b.id : '';
    const compared = changes.some((c) => c.known);
    const diff = changes.length ? h('table', { class: 'diff' },
      h('caption', { class: 'sr' }, 'What was sent'),
      h('thead', null, h('tr', null, h('th', { scope: 'col' }, plain ? 'What' : 'Field'),
        compared ? h('th', { scope: 'col' }, plain ? 'Before' : 'Was') : null,
        h('th', { scope: 'col' }, 'Sent'))),
      h('tbody', null, changes.map((c) => h('tr', null,
        h('th', { scope: 'row', class: plain ? 'diff__plain' : 'mono' }, fieldName(c.field)),
        compared ? h('td', null, c.known ? cellValue(c.before) : h('span', { class: 'muted' }, 'not known')) : null,
        h('td', { class: 'diff__after' }, cellValue(c.after, true))))))
      : null;
    // a plain page shows no id: the attached file's row would be nothing else
    const shown = attach && plain ? null : diff;
    const files = r.request?.files ?? [];
    mount(body,
      h('div', { class: 'receipt' },
        stamp(word, tone, true),
        fileId ? h('div', { class: 'receipt__id' },
          h('p', { class: 'receipt__k' }, 'The file’s id'),
          h('p', { class: 'receipt__v' }, h('code', null, fileId), copyButton(() => fileId, 'Copy the file id')),
          h('p', { class: 'muted' }, 'Every route that wants a document takes this id: paste it into the field that asked for the file.')) : null,
        h('p', { class: 'receipt__lede' }, attach ? (r.ok ? 'Stripe has the file, and it is attached to what asked for it.'
          : landed ? `Stripe has the file, but refused to attach it.${said}` : `Stripe refused the file, and nothing changed.${said}`)
          : plain ? (r.ok ? 'Stripe accepted the change.' : `Stripe refused it, and nothing changed.${said}`)
            : r.ok ? `Stripe answered ${r.status} in ${r.ms} ms.` : `Stripe answered ${r.status}: nothing changed.`,
        r.ok && !plain ? [' ', liveStamp(r.liveness)] : null),
        r.reread ? h('p', { class: 'muted' }, plain ? 'Your account was read again, so every page here shows the new values.' : `The live values were read again (${r.reread.status}).`) : null),
      files.length ? fileCard(files) : null,
      shown ? h('section', { class: 'review__sec' }, h('h3', { class: 'review__h' }, plain ? 'What was sent' : 'Sent'), shown) : null,
      unchangedList.length ? h('details', { class: 'review__same' },
        h('summary', null, `${plural(unchangedList.length, plain ? 'thing' : 'field')} already held ${unchangedList.length === 1 ? 'its value' : 'their values'}`),
        h('p', { class: plain ? 'review__same-list' : 'mono review__same-list' }, unchangedList.map(fieldName).join(', '))) : null,
      h('details', { class: 'review__same review__tech' }, h('summary', null, plain ? 'Stripe’s full answer and the request (technical)' : 'The answer and the request as sent'),
        plain ? h('p', { class: 'review__route' }, h('code', null, route.id)) : null,
        r.isJson ? jsonTree(r.body, { reveal: store.reveal }).el : h('pre', { class: 'slip__raw' }, scalarText(r.body, 4000)),
        requestSlip(r.request)),
      closeBtn('Done'));
    retitle(r.ok ? word : 'Refused by Stripe');
    /** @type {HTMLElement | null} */ (body.querySelector('.review__btns button'))?.focus();
  }
}
