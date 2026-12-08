# Managed local Help Desk accounts

This opt-in Linux profile is only for synthetic accounts on disposable,
loopback PostgreSQL. It does not convert existing databases or enable a
public deployment. The regular demo and its legacy closed profile remain
separate.

## Build and verify

Run as a regular Linux user, not root. Use Rust 1.94.0 and PostgreSQL
**17.12**, plus Git, Bash, curl and Python 3. This command creates a private
temporary parent and a fresh checkout/target:

```bash
work="$(mktemp -d)"
scripts/verify_managed_auth.sh "$work/loom-proof"
```

If PostgreSQL is installed outside the normal path, set `PGBIN` to the
absolute 17.12 bin directory. To build the same pinned PostgreSQL source
used in CI, install Bison, Flex, make, GCC and pkg-config, then run:

```bash
scripts/build_proof_postgres.sh "$work/postgres"
export PGBIN="$work/postgres/install/bin"
scripts/verify_managed_auth.sh "$work/loom-source-proof"
```

The wrapper checks out exact Loom commit
`08d59c2af7a20b5c3bd80c33650f75b92a6face3`, checks and applies
`disable-realtime`, `closed-local-auth` and `managed-local-auth` in order, and
builds with the lockfile in a separate absolute target. It uses Cargo's
reported newly compiled executable for the tests and verifies its SHA-256
before and after. The tests run the actual Loom HTTP API and a non-root
local PostgreSQL cluster with synthetic accounts. No external database,
personal credential, repository secret or production service is used.

For manually prepared upstream source, both steps must use the same
absolute, fresh Cargo target, even if `CARGO_TARGET_DIR` is already set:

```bash
export RUSTUP_TOOLCHAIN=1.94.0
loom_build="$(mktemp -d)"
(cd "$upstream" && cargo +1.94.0 build --locked --bin loom_cli --target-dir "$loom_build")
./scripts/e2e_managed_auth.sh "$upstream" "$loom_build/debug/loom_cli"
```

The dedicated managed-auth workflow runs the source-pinned PostgreSQL build
and the same wrapper. It is separate from the fast converter-only workflow.

## What is managed

Set `CLASSDESK_LOCAL_AUTH=managed`, `CLASSDESK_LOCAL_DEMO=yes`, a disposable
loopback `DATABASE_URL`, and a private `CLASSDESK_ADMIN_VERIFIER_FILE`.
The Help Desk launcher requires the managed patch and a private verifier.
The native `loom_cli local-account verifier FILE` command reads an administrator
password on stdin and creates the verifier file, refusing to overwrite it.
Use a private password-manager entry or an interactive hidden prompt; never
place the plaintext in a command line, environment variable or log.

After normal Help Desk install, `loom_cli local-account add ADDRESS requester`
(or `agent`) provisions one synthetic lowercase `@example.test` account
from a password on stdin. It checks the installed role fixture, rejects a
duplicate without changing privileges, and writes a single canonical User
DocType row. `loom_cli local-account disable ADDRESS` disables that identity
and deletes its sessions in one transaction.

Use `loom_cli local-account rotate-password ADDRESS` to replace an enabled
synthetic requester or agent's password. Supply a different password through
stdin, just as for account creation. The command updates the verifier and
revokes that user's existing sessions in one transaction. It does not change
roles, enable a disabled account, or rotate the bootstrap administrator.
Managed sign-in rechecks the verified credential under the same database
row lock before issuing a session, so a password that changed during a sign-in
attempt cannot create a later session. The proof checks rotation while the
loopback app is running and rechecks old/new credentials after restart.
There is still no self-service signup or recovery.

Managed account and administrator verifiers use Argon2id with 19 MiB, two
iterations, parallelism one and independent 128-bit salts. Argon2id PHCs fit
the existing 140-character User column and 256-character legacy column.
Closed-mode integration retains only the matched administrator in the
legacy table because native bootstrap still uses that mirror; managed login
and sessions never fall back to it or accept the SHA-256 verifier. Startup
checks both forms of admin and canonical account shape. Authenticated
requests do not use the legacy role, enabled or session-cache fallback, and
API-key auth and generic User resource reads/writes are not used in this
profile.

The app rejects unsupported/mismatched live state at boot rather than changing
an existing installation. Database write access is necessarily trusted.
Other upstream surfaces (e.g. plugin/script execution, default middleware,
account recovery, rate limits, TLS outside loopback and a wider authorization
audit) are not a production contract. No real users, hosted systems, rollout,
or pre-existing account conversion are part of this proof.

## Two-app native upgrade proof

This disposable test uses the same PostgreSQL installation for Help Desk v1 and
Equipment Booking. It upgrades only Help Desk source to v2 and runs the normal
site-wide Loom migration, not an app-scoped database command. Before any new
v2 writes it compares the sibling's exact source (including version), table
identity, columns, indexes, constraints, full records and role state. Both
apps' new HTTP writes must then survive another restart. The HTTP checks use
separate managed requester, agent, clerk and reviewer credentials and verify
cross-workflow denials. Only one browser desk is mounted (Help Desk); the
Equipment Booking workflow is exercised through native HTTP resources.

The existing managed launcher rejects booking roles by default, and the
normal provisioning command still only issues Help Desk roles. The test
uses a narrowly scoped extension in `runtime-patches/managed-local-auth.patch`.
Its extra role mapping is intentionally test-only: an explicit
`CLASSDESK_MANAGED_BOOKING_FIXTURE=yes` and the disposable loopback database
`classdesk_demo_fresh` with the `classdesk_demo` DB user allows just two exact synthetic identity/role pairs
installed by the proof. Only the test seeds these roles in PostgreSQL before
login. The server must reject them without opt-in and reject a different database and a swapped role
even with opt-in. It does not expose a production account provisioner or
change auth defaults. Public signup and default admin password remain closed.

`scripts/verify_managed_auth.sh /absolute/path/to/new-work-dir` runs the
existing managed credential regression and the native two-app proof on the
same fresh patched binary. If a freshly compiled pinned binary already
contains the fixture patch, run the focused proof directly:

```bash
PGBIN=/absolute/path/to/postgresql-17.12/bin \
  scripts/e2e_two_apps.sh /absolute/path/to/patched-loom /absolute/path/to/loom_cli
```

### Optional operator policy for app-scoped roles

For a fresh disposable loopback installation, an operator can allow specific
roles from trusted installed apps. Install the apps and their fixtures first
using the patched runtime, then stop the demo server. Create a private
(0600) JSON file outside the app's public desk. Its owner must be the same as
the administrator verifier's owner:

```json
{
  "version": 1,
  "grants": [
    {"app": "equipment_booking", "module": "Equipment Booking", "role": "Equipment Booking Clerk"},
    {"app": "equipment_booking", "module": "Equipment Booking", "role": "Equipment Booking Reviewer"}
  ]
}
```

Set `CLASSDESK_MANAGED_ROLE_POLICY_FILE` to that file's absolute path. Keep
the fixture flag unset. The same managed account command can then read a
password from standard input without echoing it or putting it in the command:

```bash
read -r -s password
printf '%s' "$password" | "$loom_cli" local-account add-app \
  clerk@example.test equipment_booking "Equipment Booking Clerk"
unset password
```

Keep the policy configured when serving or managing these accounts. The
runtime refuses missing, unsafe, ambiguous, or non-installed grants; the
offline command refuses a role not approved for that app, system roles, and
duplicate identities. Existing Help Desk roles still work with the old
`local-account add` path. Revocation or password rotation uses the same
managed account commands. Do not edit the policy or install app changes while
the server is active; use the supported account disable operation when an
identity must immediately lose access.

Apps in this one installation are **trusted code** and share a server origin;
the allowlist is not a tenant boundary or a sandbox for third-party apps.
This profile still requires synthetic local accounts and a loopback demo DB;
do not use it to create customer accounts or promise production auth support.
