# ClassDesk Loom

A Rust app starter for building metadata-driven business apps on Loom and PostgreSQL. Generate a working request desk with sign-in, document roles, and an approval workflow. The original conservative Frappe-style schema checker and converter remain available separately; they do not transfer application records, accounts, or role assignments.

[Project page](https://husseinahmad7.github.io/classdesk-loom/) · [Verification](VERIFIED.md) · [Release notes](CHANGELOG.md) · [ClassDesk Cot](https://husseinahmad7.github.io/classdesk-cot/)

**New here?** [Run the two-desk preview from a fresh checkout](QUICKSTART.md).

## Build a native Loom app

```sh
cargo build --locked
./target/debug/classdesk-loom-bridge app new equipment_booking ./equipment-project
```

The scaffold is a working Equipment Booking app rather than an imported
Frappe fixture. It ships a browser desk, native DocType, two role fixtures,
and a server-side draft hook. A clerk creates requests, a reviewer approves
or cancels them, and unrelated users cannot read the queue.

[See how to install, run and extend the app](APP-DEVELOPMENT.md). The
[real runtime test](scripts/e2e_app.sh) uses a disposable PostgreSQL database
and verifies that saved requests survive a server restart.

## Help Desk: ownership and schema upgrade

A second native app demonstrates requester-specific ticket queues, an agent
workflow, bilingual ticket text and an additive v1-to-v2 optional category.
The private queue is checked on the server, not hidden by the browser.

[Run the real Loom/PostgreSQL proof](HELP-DESK.md), including fresh and upgraded
v2 databases. Both examples remain loopback-only synthetic demos.

The [managed Help Desk profile](MANAGED-AUTH.md) adds opt-in administrator and synthetic user provisioning with Argon2id.
The optional [support handoff](HELP-DESK.md#draft-a-support-handoff-preview) drafts selected fields locally, with an explicit same-origin adapter contract for AI providers.
For an optional, tested local mode with signup disabled and a generated
administrator password, see [Closed local auth](LOCAL-AUTH.md). This does not
make the pinned runtime production-ready.

The [metadata-driven application starter](METADATA-APPS.md) generates a bilingual application form, role-scoped reviewer queue and native approval workflow from a versioned JSON spec.

## Integrated beta proof

From a fresh checkout, use a regular user with Rust 1.94.0, PostgreSQL
17.12, Python 3.12, and Playwright's Chromium installed from
`tests/requirements-browser.txt`. Set `PGBIN` if needed. Run:

~~~bash
CLASSDESK_VERIFY_OPERATOR_BROWSER=yes CARGO_PROFILE_DEV_DEBUG=0 \
  scripts/verify_managed_auth.sh "$(mktemp -d)/proof"
~~~

This builds the pinned Rust runtime, starts disposable PostgreSQL, and
exercises managed roles and both generated desks before and after upgrading
Help Desk without changing Equipment Booking. The same browser proof checks
that after upgrade and restart, Arabic handoffs still work without network
requests or credentials. The separately opted-in reference adapter is local,
not an external model. This branch is a beta candidate, not a production
deployment or a general metadata-to-app generator.

## Frappe-style importer quickstart

Build with Rust 1.94. These commands require neither Frappe nor PostgreSQL.

~~~bash
cargo build --locked
bridge=target/debug/classdesk-loom-bridge
"$bridge" check fixtures/registration.json
"$bridge" check fixtures/private-notes.json
# This example must be refused. Expect five diagnostics and exit 2.
status=0
"$bridge" check fixtures/refused.json || status=$?
test "$status" -eq 2 || { echo "Expected exit 2, got $status" >&2; exit 1; }

# Use a fresh directory so re-running this quickstart doesn't overwrite a file.
demo="$(mktemp -d)"
mkdir -p "$demo/apps/school/doctypes"
"$bridge" convert --accept-demo-mappings fixtures/registration.json \
  "$demo/apps/school/doctypes/registration.json"
printf 'Converted schema: %s\n' "$demo/apps/school/doctypes/registration.json"
~~~

The check report is versioned JSON on standard output. The status is
"convertible_with_demo_mappings" (exit 0) or "refused" (exit 2), and
"wrote_files" is always false. Recognized schema and policy errors are
reported together in input order. Malformed JSON, duplicate keys, invalid
types, oversized input, and unknown keys stop at the parser or input check
and produce one diagnostic. A report does not run Loom or certify parity.

Conversion uses the same rules, always requires the mapping flag, and
never overwrites existing output. The earlier
`--accept-demo-mappings INPUT OUTPUT` invocation remains available; prefer the explicit "convert" command.

## Verify with the real Rust server

The [isolated test script](scripts/e2e.sh) builds the bridge, converts both
accepted fixtures, and starts real Loom and a fresh local PostgreSQL
cluster. It tests the REST endpoints, then stops its processes and deletes
its temporary directory. It does not use an external database, even if
DATABASE_URL is set in your shell.

Prerequisites: Bash, curl, Git, Rust 1.94, Python 3, PostgreSQL 17
server/client tools, and a regular user account. Set PGBIN to the PostgreSQL
bin directory if pg_config is unavailable or points at a different version.
Run with Loom and PostgreSQL confined to loopback. The pinned Loom version
seeds a demo Administrator and enables signup. Never point this playground
at real applications or records.

From this repository's root:

~~~bash
python3 tests/test_cli.py target/debug/classdesk-loom-bridge

loom_dir="$(mktemp -d)/loom"
git clone https://github.com/shridarpatil/loom.git "$loom_dir"
git -C "$loom_dir" checkout --detach 08d59c2af7a20b5c3bd80c33650f75b92a6face3
(cd "$loom_dir" && cargo build --locked --bin loom_cli)
./scripts/e2e.sh "$loom_dir" "$loom_dir/target/debug/loom_cli"
~~~

The converter workflow on GitHub builds the Rust CLI and runs its tests.
The Loom/PostgreSQL check is a separately reproducible local test, not part
of that hosted workflow. See [VERIFIED.md](VERIFIED.md) for exercised behavior
and remaining limits.

## What the bridge preserves

| Feature | Boundary |
| --- | --- |
| Plain text fields | Data and Long Text only; bilingual labels, plain descriptions, and list visibility metadata. |
| Ordering, title, and search | Optional field order must match the field array. Title and search must reference declared fields. This does not promise identical query semantics. |
| ID generation | Explicit autoincrement only. The wire key changes from Frappe name to Loom id. It does not copy IDs or rewrite references. |
| Demo permission profiles | Full System Manager CRUD maps to Loom Administrator. An explicit read-only All rule is optional. These are demo mappings, not equivalent platform roles. Users and membership are not copied. |
| Out of scope | Required/unique/hidden/read-only fields, Select, Links, child tables, naming series, workflow/scripts, owner scope, other roles or grants, and raw Frappe exports with unrecognized metadata. |

This works on curated JSON fixtures in the ClassDesk demo namespace. Do
not remove a required rule or loosen a grant just to get a passing report.
Create a separate fictional fixture or implement and test the missing
behavior first. Known examples: on the pinned Loom build, the prior
Student Registration fixture rejects a missing required name on create,
but an administrator can clear it on edit or set an out-of-list Select
value. The bridge refuses those rules instead of mapping only their labels.

Upstream Loom is not bundled. [Loom's upstream license](https://github.com/shridarpatil/loom/blob/08d59c2af7a20b5c3bd80c33650f75b92a6face3/LICENSE)
does not describe this repository. This prototype makes no claim of
running existing Frappe apps, migrating ERPNext, or running safely in production.

References: [Frappe naming](https://docs.frappe.io/framework/user/en/basics/doctypes/naming),
[Frappe field types](https://docs.frappe.io/framework/user/en/basics/doctypes/fieldtypes),
[Loom pinned CRUD source](https://github.com/shridarpatil/loom/blob/08d59c2af7a20b5c3bd80c33650f75b92a6face3/crates/loom_core/src/doctype/crud.rs).

Compare both tools in the [ClassDesk bridge guide](BRIDGES.md).
