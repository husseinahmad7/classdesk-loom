# Build and run a ClassDesk Loom app

ClassDesk extends Loom's app development flow with a runnable starter, not a
new web server or ORM. The starter owns metadata, a Rhai validation hook, its
browser desk, and a repeatable install/test lifecycle. Pinned upstream Loom is
the Rust application runtime and PostgreSQL stores the documents and accounts.

## One command to exercise the sample

Requirements: Rust 1.94, Git, Bash, curl, Python 3, PostgreSQL 17 server/client
tools and a regular user account. Use a local checkout and executable built
from this pin:

```bash
work="$(mktemp -d)"
git clone https://github.com/shridarpatil/loom.git "$work/loom"
git -C "$work/loom" checkout --detach 08d59c2af7a20b5c3bd80c33650f75b92a6face3
(cd "$work/loom" && cargo build --locked --bin loom_cli)
./scripts/e2e_app.sh "$work/loom" "$work/loom/target/debug/loom_cli"
```

The test uses fresh SCRAM credentials, a new local PostgreSQL cluster and
fictional users/documents. It stops the processes and removes the cluster.
Set `PGBIN` if `pg_config --bindir` does not identify PostgreSQL 17. An optional
browser flow uses Playwright and Chromium: install them first and set
`CLASSDESK_BROWSER_TEST=yes` for the same command. Set `CHROMIUM` only if using
a browser executable outside Playwright's usual location.

## Develop interactively

1. Generate an app with `cargo build --locked` and
   `target/debug/classdesk-loom-bridge app new equipment_booking ./equipment-project`.
   The target directory must not exist. Try a different name such as
   `study_room` to generate a separate app with its own namespaced roles.
2. Set up a **disposable** local PostgreSQL cluster and create an empty
   `classdesk_demo` database. Set `DATABASE_URL` in the shell with a
   loopback `postgresql://USER:PASSWORD@127.0.0.1:PORT/classdesk_demo` URI.
   Keep passwords out of tracked files. Set `CLASSDESK_LOCAL_DEMO=yes`.
3. From this repo, run:
   ```bash
   ./scripts/app-runtime.sh install ./equipment-project equipment_booking "$work/loom" "$work/loom/target/debug/loom_cli"
   ./scripts/app-runtime.sh serve ./equipment-project equipment_booking "$work/loom" "$work/loom/target/debug/loom_cli"
   ```
   This wrapper uses the native `loom_cli install-app` and `serve`
   commands. The first command loads the role fixtures; the second serves
   the desk on loopback (port 8000, or set `CLASSDESK_PORT`).
4. In another shell, run
   `python3 scripts/demo-accounts.py http://127.0.0.1:8000`. This uses
   the local demo Administrator to create two fictional accounts with
   random passwords. A fresh pinned Loom install seeds `Administrator`
   with the demo password `admin`. Open <http://127.0.0.1:8000/>, sign in
   as the clerk to create a draft, then sign out and sign in as the reviewer
   to approve and cancel it.

## Extend the app

| Generated location | What to edit |
| --- | --- |
| `apps/APP/loom_app.toml` | App name, title and module registered at install |
| `apps/APP/doctypes/APP_request.json` | Document fields, role permissions, native Submit/Cancel transitions |
| `apps/APP/doctypes/APP_request.rhai` | Reject blank drafts and initialize state and owner server-side |
| `apps/APP/fixtures/role.json` | Namespaced role definitions, no user accounts or secrets |
| `apps/APP/desk/` | Frontend using same-origin Loom auth and REST; adjust the form when fields change |

Clerks share the queue; there is no per-owner isolation. Neither application
role can use general edit or delete endpoints. The reviewer uses explicit
Submit and Cancel transitions, not arbitrary state writes. When changing
metadata, use a new disposable database and rerun your authorization and
workflow tests. Upgrade migrations for customized apps, multi-tenancy, and
production hosting are not covered. This version's pinned runtime has open
signup and a default demo admin; never expose it publicly or use real records.
The Frappe-style converter remains a different, fail-closed schema-only tool.

### Serve two generated desks on one local origin

After preparing the two generated apps in one disposable project and installing
their existing fixtures, the same patched loopback runtime can serve both desks:

```bash
./scripts/app-runtime.sh serve-desks "$site" classdesk_helpdesk "$loom_checkout" "$loom_cli" equipment_booking
```

Open the root to choose a desk, or go to
`/desks/classdesk_helpdesk/index.html` and
`/desks/equipment_booking/index.html` directly. Only the four generated public
frontend files from each desk are staged. The API, session, and permissions
remain on the same origin. A frontend link does not grant record access. This
requires desks generated with relative asset paths; regenerate an older demo
into a new directory instead of overwriting customized assets.

The combined browser harness is opt-in:

```bash
CLASSDESK_TEST_OPERATOR_ROLES=yes CLASSDESK_TEST_COMBINED_DESKS=yes \
  CLASSDESK_TEST_COMBINED_BROWSER=yes \
  ./scripts/e2e_two_apps.sh "$loom_checkout" "$loom_cli"
```

This version provisions the two Booking accounts through the managed CLI and
uses no test fixture bypass for those accounts. The default script still runs
the older fixture case as a regression. Both are local demonstrations, not
production setup. See [app role policy](MANAGED-AUTH.md#optional-operator-policy-for-app-scoped-roles).
