# CLAUDE.md

Rules for working in this repository. Everything else is linked at the bottom: read the
linked file for the part you are about to touch, not all of them.

## What this is

**strike** publishes a map of Stripe's Dashboard-facing API (5,219 routes, captured from
logged-in sessions and the Dashboard's own JavaScript) as three deliverables on one
engine. The repo is public at `Kinark/strike`.

| Path | What |
|---|---|
| `portal/` → `public/` | The docs site: static, no server, works over `file://`. |
| `agent-suite/` | MCP server, CLI and skill (a Claude Code plugin). `agent-suite/strike/` is the engine every front end runs on. |
| `panel/` | The owner's panel: plain-language pages first, the raw account tree under the hood. A local server plus a dependency-free page. |
| `tools/` | The foundation → public build, and the scrub gate. |
| `foundation-resources/` | The private input. Gitignored. |

## Hard rules

1. **Everything committed is public.** No real account id, user id, email, name, address,
   phone or home path in any tracked file, commit message or test. Fixtures are invented:
   ids built by concatenation, `@example.com` addresses.
2. **Never commit or hand-copy `foundation-resources/`.** Deliverables are built from it by
   `tools/`, scrubbed by pattern, then gated.
3. **Run the gate before finishing any change**: `python3 -I tools/gate.py <paths…>` (exit 1
   is a leak). Before a push: `git ls-files -z | xargs -0 python3 -I tools/gate.py`. Never
   paste the gate's output on the foundation anywhere. Private terms live in
   `tools/local/private-terms.txt` (gitignored).
4. **Secrets die in `/tmp`.** Sessions live only in `/tmp/strike-<uid>/session` (0700/0600)
   and in request headers. Never print, log, return or commit a key, cookie or csrf token.
   Account data you save while studying goes under `/tmp/strike-<uid>/` and is deleted after.
5. **No route is excluded** from docs, probes or tools, and none is refused: writes,
   gateway mutations, session routes and third-party hosts are all called when asked.
6. **Shipped tools are de-personalized.** Nothing hardcodes our people, browsers or ids.
   Writes are sent when called, every value as given, with no opt-in and no confirmation,
   and retried like reads. The panel asks one question only: before sending again what it
   sent in the last ten minutes.

## Facts that must not be gotten wrong

- **Two transports.** REST wrappers (`/v1`, `/ajax`, `/appm`) are form-encoded. The gateway
  (`/graphql…?name=<Op>`) is real GraphQL. `POST /v1/files` lives on `files.stripe.com`,
  multipart.
- **Auth.** `/v1`: `Authorization: Bearer uk_live_…` + csrf. `/ajax`: cookie + csrf.
  Gateway: cookie + the literal `Authorization: STRIPE-V2-SIG` + `Session-Key`, csrf,
  `Stripe-Context` and the internal `Stripe-Version`.
- **The sandbox trap.** `Bearer` on the gateway is accepted and silently answers for the
  sandbox. Never Bearer there, and liveness-check every answer.
- **A 401 or login redirect means the session expired**: refetch from the user's browser.
- **Snapshot dates**: captures 2026-12-02/03, JS crawl 2026-12-04, published spec
  2026-11-18.endive. Every deliverable states them. A route in the map can still be
  unrouted or gated for a given account.

## How to work here

- **macOS, zsh, pnpm workspace.** Run Python as `python3 -I`. Shipped Python is stdlib-only
  and runs on 3.9. Frontends are dependency-free with no bundler.
- **Commands** (repo root): `pnpm check` (all tests, lint, typecheck), `pnpm build`
  (regenerates `public/` and `agent-suite/data`; needs the foundation), `pnpm dev`
  (portal), `pnpm dev:panel`.
- **Logic goes in the engine** (`agent-suite/strike/`); front ends stay thin.
- **A green build is where verification starts.** Drive UI changes in a real browser and
  report numbers.
- **Say what was not verified.** Every record of work ends with it.
- **Rules for each part load when you open its files**, from `.claude/rules/`:
  `panel.md`, `engine.md`, `portal.md`, `build.md`, `tests.md`.

## Keeping docs current

- A decision gets a short dated record in `docs/decisions/`, in the same change. Add a
  line to the table below.
- A rule for one part of the repo goes in its `.claude/rules/` file. This file holds only
  what applies everywhere, and links. Do not grow it.
- Each deliverable's README describes how it works today. Update it, and the root
  `README.md`, when a change alters what they state (counts, pages, verbs, safety rules).
- Open work lives in [docs/next-tasks.md](docs/next-tasks.md).

## Where things are written down

| Read this | For |
|---|---|
| [README.md](README.md) | The public front door: what strike is, quick start, numbers. |
| [portal/README.md](portal/README.md), [agent-suite/README.md](agent-suite/README.md), [panel/README.md](panel/README.md) | How each deliverable works today. |
| [.interface-design/system.md](.interface-design/system.md) | The panel's design system: tokens, type, components. |
| [docs/background.md](docs/background.md) | The long form of the rules above: the mission, the scrub rules in full, type tiers, each deliverable's brief, numbers of record. |
| [docs/foundation.md](docs/foundation.md) | The private input: its files, the `.lap` grammar, lookup recipes. |
| [docs/next-tasks.md](docs/next-tasks.md) | Open work, ordered, with what is decided and what is not. |
| [docs/decisions/agent-suite.md](docs/decisions/agent-suite.md) | The suite: catalog, search and ranking, sessions, transport, the five verbs, safety gates, uploads, links. |
| [docs/decisions/one-engine.md](docs/decisions/one-engine.md) | Why one engine, its config and write path, paging, fan-out, batches. Step 4 (the service) is open. |
| [docs/decisions/fix-instructions.md](docs/decisions/fix-instructions.md) | Advice on findings, `prepare`, errors that say what to do. |
| [docs/decisions/agents-chair-audit.md](docs/decisions/agents-chair-audit.md) | Route spellings, answers as rows, redaction, liveness, handles. |
| [docs/decisions/new-users.md](docs/decisions/new-users.md), [which-browser.md](docs/decisions/which-browser.md) | First login, the login wall, learned identity, which browsers are read and how. |
| [docs/decisions/portal.md](docs/decisions/portal.md) | The portal's build, layout, product areas, the probe census and the mutation incident. |
| [docs/decisions/panel-2026-12-17-repeats-ask-first.md](docs/decisions/panel-2026-12-17-repeats-ask-first.md) | The panel asks before sending the same thing twice, says how a slow send is going and lets the owner stop it. |
| [docs/decisions/panel-2026-12-17-answered-in-the-page.md](docs/decisions/panel-2026-12-17-answered-in-the-page.md) | Replies to a case, documents and unmapped fields sent from the plain pages; gateway addresses without a document; the other Dashboard paths. |
| [docs/decisions/panel-2026-12-17-one-screen.md](docs/decisions/panel-2026-12-17-one-screen.md) | The plain pages on one screen, in a newcomer's order: steps as tiles, a page per case read as a chat under one tile that says what to do and the record's facts, a fact said once. |
| [docs/decisions/panel-2026-12-16-plain.md](docs/decisions/panel-2026-12-16-plain.md) | The panel today: plain pages, support-case reading, the check-up, complaint routes. |
| [docs/decisions/panel-2026-12-16-uploads-mutations.md](docs/decisions/panel-2026-12-16-uploads-mutations.md) | Verified mutations, uploads, the full read and the scanner fixes it forced. |
| [docs/decisions/panel-2026-12-15-account-file.md](docs/decisions/panel-2026-12-15-account-file.md), [panel-2026-12-12-tree.md](docs/decisions/panel-2026-12-12-tree.md) | The panel's earlier rewrites: the account file, the tree, the write path. |
| [docs/decisions/audit-2026-12-15.md](docs/decisions/audit-2026-12-15.md) | The audit: private data found in output, schema roots, portal and engine fixes. |
| [docs/decisions/fresh-history.md](docs/decisions/fresh-history.md), [readme-and-license.md](docs/decisions/readme-and-license.md) | The restarted git history, `.gitignore`, the gate's speed; the README and MIT license. |
| [docs/decisions/brand-2026-12-17.md](docs/decisions/brand-2026-12-17.md) | The logo, the colours both sites take from it, the icons cut from it, and the README rewritten around a quick start. |
| [docs/decisions/writes-without-gates-2026-12-17.md](docs/decisions/writes-without-gates-2026-12-17.md) | No write opt-in, no confirm, no interlock, no defusing, no resend guard; session and third-party routes callable. |
