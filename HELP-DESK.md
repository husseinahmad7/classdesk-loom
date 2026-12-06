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
