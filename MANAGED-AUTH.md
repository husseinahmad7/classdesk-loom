# Managed local Help Desk accounts

This opt-in Linux profile is only for synthetic accounts on disposable,
loopback PostgreSQL. It does not convert existing databases or enable a
public deployment. The regular demo and its legacy closed profile remain
separate.

## Build and verify

Use the documented pinned Loom checkout and apply patches in this order:

1. `runtime-patches/disable-realtime.patch`
2. `runtime-patches/closed-local-auth.patch`
3. `runtime-patches/managed-local-auth.patch`

Use a separate Cargo target for the patched executable and build with
`cargo build --locked --bin loom_cli`. Then run
`./scripts/e2e_managed_auth.sh "$upstream" "$upstream/target/debug/loom_cli"`.
It uses real Loom HTTP endpoints and a disposable PostgreSQL 17 cluster.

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
and deletes its sessions in one transaction. It does not support role changes,
self-service signup or password rotation.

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
