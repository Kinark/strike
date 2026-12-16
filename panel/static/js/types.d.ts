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
  form: { pathParams: string[]; fields: Field[]; jsonBody: boolean; twin: string | null; verified?: Verified | null };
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

export interface Receipt {
  status: number;
  ok: boolean;
  ms: number;
  liveness: string;
  request: Request | null;
  body: unknown;
  isJson: boolean;
  reread: Summary | null;
  /** Why the send's fate is unknown (it answered 5xx); '' when it is known. */
  unsure?: string;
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

export interface Changes { rows: ChangeRow[]; writes: { at: number; id: string; status: number; unsure?: boolean }[] }
export interface Details { schema: { key: string; label: string; section: string }[]; values: Record<string, string>; updated: string | null }
export interface Search { q: string; total: number; rows: Row[] }
