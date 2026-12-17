// types.d.ts — the shapes the local server answers (panel/server.py and the
// strike engine). Types only: never loaded by the browser.

export type Sev = 'critical' | 'high' | 'medium' | 'info';
export type Counts = Record<Sev, number>;
export type Args = Record<string, unknown>;

export interface Summary {
  key: string;
  status: number;
  at: number;
  ms: number;
  liveness: 'live' | 'test' | '';
  bytes: number;
  count: number | null;
  sig: { worst: Sev | null; counts: Counts };
  error: string;
  changedAt: number | null;
}

export interface Row {
  id: string;
  m: string;
  p: string;
  t: string;
  kind: string;
  prov: 'c' | 'p' | 'x' | 'n';
  op?: string;
  ar: string;
  rs: string;
  bulk: boolean;
  read?: Summary | null;
}

export interface Step { verb: string; at: string; why?: string; fill?: string }

export interface Signal {
  sev: Sev;
  rule: string;
  label: string;
  detail: string;
  path: string;
  paths?: string[];
  owners?: string[];
  codes?: string[];
  n?: number;
  fix?: { why?: string; steps?: Step[]; next?: string };
}

export interface AttentionRow extends Signal {
  key: string;
  id: string;
  args: Args;
  at: number;
  also?: [string, Args][];
}

export interface Fact { key: string; label: string; on: boolean; note: string }
export interface Money { amount: number; currency: string }

export interface Standing {
  read: Record<string, boolean>;
  at?: Record<string, number>;
  word: string;
  tone: 'ok' | 'warn' | 'bad' | 'unknown';
  name: string;
  country: string;
  currency: string;
  facts: Fact[];
  disabledReason: string;
  pastDue: number;
  dueNow: number;
  deadline: number | null;
  available: Money[];
  pending: Money[];
  banner: { title: string; description: string; type: string; action: { text: string; url: string } | null } | null;
  tasks: { id: string; due: number | null; action: { text: string; url: string } | null; template: string; style: string }[];
}

export interface ScanState {
  running: boolean;
  scope: string;
  done: number;
  total: number;
  current: string;
  errors: number;
  error: string;
  started: number;
  finished: number;
  skipped: number;
}

export interface SessionFacts {
  session: { email?: string; user_id?: string; account_id?: string; age_s?: number; browser?: string; fetched_at?: number } | string | null;
  browser: string;
  notice: string;
}

export interface State {
  accounts: { ix: number; id: string; label: string }[];
  account: number;
  writes: boolean;
  meta: { endpoints: number; snapshots: Record<string, string>; areas: number };
  session: SessionFacts;
  scan: ScanState;
  attention: Counts;
  nodes: number;
  standing: Standing;
  brief: Brief;
  changes: number;
  writesSent: number;
  seq: number;
}

export interface Leaf { title: string; id: string; args: Args; t: string; prov: string; read: Summary | null }
export interface Branch { id: string; title: string; blurb: string; leaves: Leaf[]; tasks: { title: string; id: string; kind: string }[] }
export interface AreaIndex {
  id: string; name: string; blurb: string; count: number; reads: number; bulk: number;
  writes: number; read: number; flags: number;
}
export interface Tree { essentials: Branch[]; areas: AreaIndex[] }
export interface Area { id: string; name: string; blurb: string; resources: { id: string; label: string; rows: Row[] }[] }

export interface Field {
  n: string;
  ty: string;
  top: string;
  req: boolean;
  list: boolean;
  enum?: string;
  obs?: string;
  note?: string;
  /** A plain-words label (verified mutations). */
  label?: string;
  /** Text of many lines (a GraphQL document): drawn as a text area. */
  long?: boolean;
  /** The values it accepts, when the map knows them: drawn as a choice. */
  values?: string[];
}

/** A gateway mutation whose document was checked by hand (strike/verified.py). */
export interface Verified {
  op: string;
  what: string;
  undo: string;
  undoRoute: string;
  after: string;
  reads: string[];
  verified: string;
  idsFrom: Record<string, string>;
}

export interface Request {
  method: string;
  url: string;
  headers?: Record<string, string>;
  body?: string | null;
  files?: { part: string; filename: string; type: string; size: number; sha256: string }[];
  /** gateway: the operation, where its document came from, the document and variables */
  operation?: string | null;
  documentSource?: string;
  document?: string;
  variables?: Record<string, unknown>;
}

export interface Entry {
  key: string;
  id: string;
  args: Args;
  status: number;
  ms: number;
  liveness: 'live' | 'test' | '';
  at: number;
  isJson: boolean;
  body: unknown;
  bytes: number;
  hash: string;
  signals: Signal[];
  error: string;
  request: Request | null;
  items: { id: string; label: string }[];
  seq: number;
  changedAt: number | null;
  reads: number;
}

export interface RouteRec extends Row {
  stripeKind: string;
  capture: string;
  auth: string;
  perms: string[];
  field: string;
  dashop: string;
  host: string;
  areaName: string;
  resLabel: string;
  returns: { status: string; shape: string }[];
  errors: unknown[];
  example: string | null;
}

export interface Node {
  route: RouteRec;
  /** `needsDocument`: a gateway address with no captured document; it sends the one typed in. */
  form: { pathParams: string[]; fields: Field[]; jsonBody: boolean; twin: string | null; verified?: Verified | null; needsDocument?: boolean };
  entry: Entry | null;
  variants: (Summary & { args: Args })[];
  related: { same: Row[]; items: Row[]; under: Row[]; above: Row[] };
  suggest: Record<string, { id: string; label: string }[]>;
  vault: Record<string, { key: string; value: string }>;
  prefill: Record<string, unknown>;
  twin: (Summary & { id: string; args: Args }) | null;
}

export interface Change { field: string; before: unknown; after: unknown; known: boolean }

export interface Preview {
  id: string;
  kind: string;
  writesEnabled: boolean;
  token: string | null;
  sendable: boolean;
  why: string;
  changes: Change[];
  unchanged: string[];
  twin: { id: string; status: number; at: number } | null;
  request: Request | null;
  target: Args;
  verified?: Verified;
}

/** The same request, sent a moment ago: what became of it, in the engine's words. */
export interface Repeat {
  state: 'sent' | 'unknown' | 'sending';
  ago: number;
  what: 'message' | 'file' | 'change';
  says: string;
}

/** A send in flight, as GET /api/sending reports it. */
export interface Sending {
  done: boolean;
  attempt?: number;
  of?: number;
  why?: string;
  stage?: number;
  left?: boolean;
  seconds?: number;
}

export interface Receipt {
  repeat?: Repeat;
  status: number;
  ok: boolean;
  ms: number;
  liveness: string;
  request: Request | null;
  body: unknown;
  isJson: boolean;
  reread: Summary | null;
  /** False when the request could not be built and nothing was sent. */
  sent?: boolean;
  /** A document sent for a requirement: which of its two requests this answers. */
  step?: 'upload' | 'attach';
  /** The id Stripe gave the uploaded file. */
  file?: string;
  why?: string;
  changes?: Change[];
  unchanged?: string[];
}

export interface Requirement {
  key: string;
  future: boolean;
  urgency: 'past_due' | 'currently_due' | 'eventually_due' | 'pending_verification';
  sources: { kind: 'account' | 'capability' | 'person'; id: string; status?: string }[];
  errors: { code?: string; reason?: string; requirement?: string }[];
  deadline: number | null;
  target: {
    route: string | null; args: Args; field: string | null; what: string;
    intervention?: boolean; ask?: string; known?: unknown; fromDetails?: unknown;
  };
}

export interface Requirements {
  rows: Requirement[];
  headlines: { kind: 'disabled' | 'deadline'; source: { kind: 'account' | 'capability' | 'person'; id: string; status?: string }; future: boolean; value: string | number }[];
  counts: Record<string, number>;
  read: Record<string, boolean>;
}

export interface Attention { rows: AttentionRow[]; counts: Counts; nodes: number; folded: number }

export interface ChangeRow {
  key: string; id: string; args: Args; at: number; prevAt: number;
  statusBefore: number; statusAfter: number;
  rows: { path: string; before: unknown; after: unknown; kind: 'changed' | 'added' | 'removed' }[];
}

export interface Changes { rows: ChangeRow[]; writes: { at: number; id: string; status: number }[] }
export interface Details { schema: { key: string; label: string; section: string }[]; values: Record<string, string>; updated: string | null }
export interface Search { q: string; total: number; rows: Row[] }

// -- the plain pages: what the engine's situation() answers ------------------

/** What the index shows beside each plain page. */
export interface Brief {
  tone: Tone; name: string; word: string; steps: number;
  fix: number; check: number; cases: number; unasked: number; outside: boolean;
}

export type Tone = 'ok' | 'warn' | 'bad' | 'quiet' | 'unknown';

export interface Finding {
  id: string; stamp: string; tone: Tone; title: string; what: string;
  evidence: string[]; do: string[]; to: string; toText: string;
}

export interface CaseFacts {
  read: boolean; total: number; open: number; related: number; since: number;
  holds: number; replies: number; closedOnYou: number; unasked: number;
  unanswered: number; longestWait: number; loop: boolean; escalated: number;
  escalatedDays: number; hands: number; keep: string;
}

export interface Facts {
  now: number; account: string; name: string; country: string; state: string;
  chargesOn: boolean; payoutsOff: boolean; restricted: boolean; word: string;
  disabledReason: string; available: Money[]; pending: Money[]; held: Money[];
  blockedSince: number; drySince: number; blockedDays: number; lastPayout: number;
  deadline: number; supportOnly: boolean; asksOpen: number; checked: boolean;
  toFix: number; toCheck: number; askedBefore: number; cases: CaseFacts;
}

export interface Ask {
  key: string; label: string; who: string;
  urgency: 'past_due' | 'currently_due' | 'eventually_due' | 'pending_verification';
  urgencyWords: string; future: boolean; deadline: number;
  how: 'form' | 'upload' | 'support';
  refused: string; route: string; args: Args; field: string | null; ask: string;
  /** The upload purpose of a document ask; false `mapped`: the route map lacks the field. */
  purpose: string; mapped: boolean;
  dash: string; dashUrl: string;
}

export interface LedgerEvent {
  at: number; who: 'you' | 'stripe';
  kind: 'message' | 'hold' | 'ask' | 'answer' | 'closed' | 'reopened';
  escalation: boolean; via: string; name: string; text: string;
  /** Sent from this panel and not in Stripe's copy of the case yet. */
  pending: boolean;
}

export interface Case {
  id: string; subject: string; topic: string; channel: string; by: string; read: boolean;
  status: string; open: boolean; says: string; created: number; updated: number;
  end: number; days: number; you: number; stripe: number; holds: number; asks: number;
  answers: number; escalations: number; escalatedAt: number; closedOnYou: number;
  hands: string[]; lastFrom: '' | 'you' | 'stripe'; lastAt: number; lastAnswerAt: number;
  unanswered: number; waitingSince: number; waitingDays: number; pendingAsk: boolean;
  flags: string[]; ledger: LedgerEvent[];
}

export interface Cases {
  read: boolean; missing: number; cases: Case[];
  overall: {
    total: number; open: number; related: number; since: number; holds: number;
    replies: number; yourMessages: number; closedOnYou: number; unasked: string[];
    unanswered: number; longestWait: number; escalated: string[]; escalatedDays: number;
    hands: number; loop: boolean; keep: string; topics: [string, number][];
  };
}

export interface CheckValue { where: string; value: string; source: string; path: string }
export interface CheckField { n: string; label: string; value: string; known: boolean }
export interface CheckEdit { route: string; args: Args; fields: CheckField[] }
export interface CheckItem {
  id: string; group: string; state: 'fix' | 'check' | 'ok'; title: string; why: string;
  values: CheckValue[]; edits: CheckEdit[]; dash: string; dashUrl: string; same: boolean;
  /** The document that settles it: where its file id is written, and the requirement it answers. */
  doc: { route: string; args: Args; field: string; key: string } | null;
}
export interface Checkup {
  read: Record<string, boolean>; items: CheckItem[]; counts: Record<'fix' | 'check' | 'ok', number>;
}

export interface Door {
  name: string; kind: string; who: string; first: string;
  how: { text: string; url: string }[]; then: string; cost: string; source: string;
  clock?: { ack: string; final: string; longest: string };
}
export interface Doors {
  country: string; known: boolean; checked: string; entity: string; note: string; bodies: Door[];
}

export interface StripeTask {
  id: string; title: string; says: string; due: number; since: number; button: string;
  status: string; wants: number; supportOnly: boolean; eta: number;
  blocks: { what: string; status: string; says: string }[];
}

export interface Situation {
  read: Record<string, boolean>;
  facts: Facts;
  headline: { tone: Tone; title: string; sub: string };
  findings: Finding[];
  tasks: StripeTask[];
  asks: Ask[];
  /** What to do, in order; a `meanwhile` step runs alongside and is not numbered. */
  plan: { id: string; title: string; caption: string; body: string;
    to: string; at: string; toText: string; done: boolean; meanwhile: boolean }[];
  drafts: { keep: string };
  cases: Cases;
  checkup: Checkup;
  doors: Doors;
  letter: string;
  record: string;
  at: Record<string, number>;
  writes: boolean;
}
