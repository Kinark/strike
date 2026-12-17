# The foundation (`foundation-resources/`, gitignored — read-only input)

Consolidated 2026-12-11 from the two skills' references (live copies:
`stripe-refund/.claude/skills/stripe-full-api/` and `get-stripe-session/`; if those change,
re-consolidate — never hand-edit here). Nothing is compressed; every file is greppable plain
text. **Never read any of them whole** — sizes are 29k–546k lines. Grep, or read by section.

| File | What it is | Read it with |
|---|---|---|
| `api-spec.lap` | The compiled spec: 5,219 endpoints (3,440 REST wrappers, 1,686 gateway ops) with params, body, response, example | `grep -n '^@endpoint …'`, then an awk block (recipes below) |
| `schemas.graphql` | §1 gateway (v2) schema, 1,457 root fields; §2 REST-wrapper ("manage") schema, 3,440 root fields with `@v1Dispatch(method, path)`, `@permission`, `@scopes` | grep for `^  fieldName(`, awk `input X …,/^}/` |
| `references.tsv` | Two stacked TSVs, `source` column tags each row: dispatch (3,440: field, kind, method, path, permissions) and graphql-fields (6,513: field, transport, operation, op_kind, key, method, endpoint, arguments, returns, captured) | `awk -F'\t'` with `$NF=="full-api/dispatch.tsv"` or `…graphql-fields.tsv"` |
| `stripe-openapi-specs.yaml` | Stripe's *published* OpenAPI, two copies: §1 SDK (read first: +626 webhook payloads, extra fields), §2 public (+33 deprecated aliases). API version 2026-11-18.endive | section-aware grep; this is the only file with no personal data |
| `skills.md` | Both skills' SKILL.md: §1 the full-API skill (auth, transports, type tiers, findings journal from live probes), §2 the session fetcher | read §1's Auth/Transports/Types sections in full once; grep the journal |
| `fetch_session.py`, `account-tree-builder.py` | Runnable: browser-cookie → session fetcher; the read-only OMNISCAN account snapshotter (references `/tmp/stx/fix/dash.py` and stripe-refund paths — they do not exist in this repo) | source reading only here |

Merged files carry `####… SECTION N:` banner lines; `references.tsv`'s two sections have
different column counts (6 vs 11) — always filter on the `source` column before assuming columns.

### The `.lap` grammar (lapsh v0.3)

```
@group <name>                 450 groups = path prefix, or gateway operation name
@endpoint <METHOD> <path>     gateway ops carry ?name=<OperationName>; some hosts lead @desc instead
@desc <kind> · <operation> · <auth> · <status>
    kind:  Read | Write | Delete | GraphQL query → <field> | GraphQL mutation → <field>
           | Dashboard page (HTML, not JSON) | <other-host>: third-party endpoint
    auth:  uk_+csrf (/v1) | cookie+csrf (/ajax) | V2-SIG+cookie+csrf (gateway) | cookie | no auth
    status: not captured (≈88% of the surface) | seen n/13 | route assumed
@required/@optional {name: type=observed # comment, …}    GET params or form body; `[]` = list
@returns(200) {shape}     e.g. {has_more: bool, data: [map]{id: str, …}}; `any` = unknown
@errors {code: Response}   @example_request <full JSON body — gateway: the operation text itself>
```

### Lookup recipes

```sh
F=foundation-resources
# one endpoint in full
awk '$0=="@endpoint GET /v1/charges"{p=1} p&&/^$/{exit} p' $F/api-spec.lap
# endpoints whose path matches a word
grep '^@endpoint .*capabilit' $F/api-spec.lap
# which fields/routes an operation uses; which operations use a field
awk -F'\t' '$3=="PayoutSettingsPageQuery"' $F/references.tsv
awk -F'\t' '$1=="v2SearchList"&&$2=="gateway"' $F/references.tsv
# a root field's exact signature (args, return, dispatch, permissions)
grep -n '^  v1AccountsAccountCapabilitiesCapability(' $F/schemas.graphql
# an input type in full
awk '/^input V2AccountsUpdateConfigurationParamInput /,/^}/' $F/schemas.graphql
# every REST route matching a word, with method and permissions
awk -F'\t' '$NF=="full-api/dispatch.tsv"&&$4~/capabilit/' $F/references.tsv
# a gateway operation's query text
awk '/^@endpoint POST \/graphql\?name=GetAccountListQuery$/{p=1} p&&/^@example_request/{print;exit}' $F/api-spec.lap
```
