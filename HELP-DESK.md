# Help Desk on native Loom

This is a distinct native application, not an adapted Frappe import or a
relabelled Equipment Booking demo. The metadata defines a requester who can
create a ticket and an agent who can read the support queue and transition a
ticket Open → Resolved → Archived. Archive is a terminal native Cancel action,
not reopen. The v2 app adds a nullable Category field (Access, Billing, Other).
The Rhai insert hook validates the submitted text and optional category; it
sets the owner from the authenticated session.

## Reproduce the complete proof

Use Rust 1.94, Python 3, Git, Bash, curl, PostgreSQL 17 client/server tools,
and a regular account. From the ClassDesk repository root:

```bash
upstream="$(mktemp -d)/loom"
git clone https://github.com/shridarpatil/loom.git "$upstream"
git -C "$upstream" checkout --detach 08d59c2af7a20b5c3bd80c33650f75b92a6face3
git -C "$upstream" apply "$PWD/runtime-patches/disable-realtime.patch"
(cd "$upstream" && CARGO_TARGET_DIR="$upstream/target" cargo build --locked --bin loom_cli)
./scripts/e2e_helpdesk.sh "$upstream" "$upstream/target/debug/loom_cli"
```

Use a separate Cargo target directory for this patched build. Set `PGBIN` if
`pg_config --bindir` does not point to PostgreSQL 17. For a real browser check,
install Python Playwright and Chromium and set `CLASSDESK_BROWSER_TEST=yes`.
Set `CHROMIUM` if using a custom executable path. The test produces only
fictional accounts and documents in disposable loopback PostgreSQL databases.
It stops the server and cluster and removes its temporary directories.

## What authorizes the private queue?

Pin's generic list and activity API are **not** a requester view. The
requester DocType grant is create-only, so it cannot list, read, update or
transition tickets through those raw routes. The one app read method accepts
an empty request only, requires the requester role and uses the authenticated
user as a bound PostgreSQL owner filter. It returns a fixed field projection and
at most 100 records in a deterministic order. Neither the browser nor the
caller can supply an owner or filter. An agent gets the native queue instead.

The pinned runtime normally broadcasts document IDs and actions on a shared
realtime endpoint. A small opt-in runtime patch removes that endpoint for
this local help-desk profile (verified as HTTP 404); Equipment Booking and the
importer do not enable the flag. This is not an upstream security audit or a
claim that other Loom features are hardened. The seeded demo admin and open
signup are additional reasons never to expose this demo publicly.

## How the upgrade works

The proof installs v1 and creates two bilingual tickets owned by separate
requesters. An agent resolves one. It then stops Loom, stages the v2 source,
and runs Loom's native migration against the **same database**. The migration
adds a nullable column with no fabricated backfill. The old IDs, owners,
roles, states and text are checked after the restart. The PostgreSQL table OID
and old row count are checked, and the upgraded and fresh v2 column contracts
must match.

For an interactive demo, generate a project with
`target/debug/classdesk-loom-bridge app helpdesk v1 ./helpdesk-project`.
Follow the local database and loopback commands in
[APP-DEVELOPMENT.md](APP-DEVELOPMENT.md), substituting app name
`classdesk_helpdesk` and the patched Loom executable. The
`demo-accounts.py` helper provisions two requesters and an agent with
temporary synthetic passwords. Do not use real credentials or ticket text.

To exercise the source upgrade yourself, stop the local app, run
`python3 scripts/upgrade-helpdesk.py target/debug/classdesk-loom-bridge ./helpdesk-project`,
then run the same local launcher with `migrate` instead of `install`, and start
Loom again with `serve`. The source helper checks an unchanged generated v1
tree before replacing files and never connects to PostgreSQL. It is not a
general upgrade tool for customized apps. Start fresh v2 by using `app helpdesk v2`
with a different project and an empty database.

The runtime change in `runtime-patches/` applies to upstream Loom and is
provided for use with its [upstream license and source](https://github.com/shridarpatil/loom/blob/08d59c2af7a20b5c3bd80c33650f75b92a6face3/LICENSE).
This repository does not bundle a Loom binary.

## Draft a support handoff (preview)

In **New ticket → Draft a support handoff**, choose the fields to include. Subject
is selected by default; details are not. **Draft locally** formats those fields
in your browser without an API key or a network request. Choose English or Arabic
for local headings; neither option translates or rewrites the selected text. You can edit or copy
the draft. It does not open a ticket, send a message, or change records. The
draft clears after changes to the ticket inputs, successful submission, or
sign-out. It is not stored separately. Details are capped at 2,000 UTF-16 units
for either mode. A cutoff never splits a surrogate pair from a valid input,
but it does not promise to preserve a multi-code-point emoji or combining marks.
The full ticket form retains its own limit.

### Optional AI provider contract

The stock desk does not configure or use any external AI. An operator can add a
trusted, authenticated server-side adapter and then set
`"handoffProvider": "same-origin-v1"` in the generated Help Desk
`desk/config.json` before staging frontend assets. Do not expose keys in this
public file. When enabled, users still have to explicitly press **Send selected
fields to AI** each time. **Draft locally** remains available. The integration
point is fixed; untrusted URLs in configuration are not accepted. The adapter
receives the selected ticket fields, not edits made in the draft. Provider
failure leaves an existing draft copyable. A successful response stays in a
separate preview until the user applies it or discards it.

- Route: `POST /api/classdesk/handoff/v1` on the same origin. Authenticate the
  Loom session and enforce the Help Desk requester role on the server. Reject
  cross-origin browser requests and require JSON; apply request-size limits,
  rate limits, output/time limits, and a disclosure consistent with the chosen
  provider’s retention. The browser only hides controls; it cannot grant access.
- Body: `{"version":1,"fields":{"subject":"…","details":"…"}}`. Only explicitly
  selected, nonempty fields are included. Accept only the two listed keys,
  with maxima of 140 and 2,000 UTF-16 units; reject empty or malformed requests.
  The local language choice does not modify the provider payload.
  Do not enrich the payload with other tickets, account metadata, or stored
  records. Keep credentials server-side. Treat ticket text as data, and give
  the provider no tools, fetch access, or action capability in this workflow.
- Respond with `200 application/json` and
  `{"version":1,"draft":"…" }` (nonblank, up to 4,000 UTF-16 code units),
  `Cache-Control: no-store`, and no credentials. Keep text out of routine logs.
  The UI rejects redirects, bounds response bytes to 32 KiB, times out after
  12 seconds, and renders text only. It never submits or applies the draft.
### Managed loopback reference adapter

The `reference-handoff.patch` adds a deterministic local provider to the
pinned Loom runtime. It does not call an AI model or send data elsewhere.
The route and the browser switch are off by default. The managed proof
builds the runtime, verifies the default-off route, then enables it in the
disposable loopback desk with `CLASSDESK_HANDOFF_REFERENCE=1` and sets
`handoffProvider` to `same-origin-v1` in that fixture’s `desk/config.json`.

The reference route uses the existing managed session, requires the Help
Desk requester role and exact loopback origin, and caps inputs and
requests. The rate budget is in memory for this single local process. It
is an example provider integration, not a hosted or production service.
Nothing is written to a ticket or saved by the provider. No external
model or credentials are bundled. See `scripts/verify_managed_auth.sh` for
the reproducible proof.
