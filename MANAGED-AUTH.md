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
