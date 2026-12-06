# Opt-in closed auth for disposable loopback Loom

This Linux launcher changes **only the opted-in local mode**. Ordinary demos still use the
upstream default (open signup and a demo Administrator). Never expose either
profile publicly.

## Why the pin needs a patch

At pinned Loom `08d59c2af7a20b5c3bd80c33650f75b92a6face3`, signup is
registered unconditionally. The upstream `new-site --admin-password` option
writes the password to site config, but does not provision the database.
Migration seeds the default administrator in the legacy store and in the
User DocType. Those are both relevant to authentication.

In closed mode, the patch denies signup and seeds the legacy store from a
private verifier. The normal migration copies that verified value to the User
DocType. Startup stops before binding an HTTP port if the verifier is absent,
invalid, corresponds to the demo password, or doesn't match an existing
administrator on either store. It does not rotate, rewrite, or take over a
previous database. Use a **new disposable** database to try it.

## Build and run

1. Check out upstream Loom at the documented pin in a separate directory.
   Apply `runtime-patches/disable-realtime.patch` first if building the Help
   Desk, then apply `runtime-patches/closed-local-auth.patch`, using
   `git -C "$upstream" apply "$PWD/runtime-patches/<patch>"`. Build
   `loom_cli` with `cargo build --locked --bin loom_cli` and a separate target
   directory (do not share a Cargo target with an unpatched build).
2. From a controlling terminal, run
   `python3 scripts/create-local-admin.py /absolute/private/path/loom-admin.verifier`.
   This generates a high-entropy temporary password, displays it in that
   terminal once, and writes only its verifier to a new mode-0600 file.
   Keep the file outside version control. Treat the verifier as a secret.
3. Set `CLASSDESK_LOCAL_AUTH=closed` and
   `CLASSDESK_ADMIN_VERIFIER_FILE=/absolute/private/path/loom-admin.verifier`.
   Retain the file for every start, install and migration. Use the regular
   [loopback launcher](APP-DEVELOPMENT.md) with the patched executable and a
   fresh local `classdesk_demo` database. Sign in as `Administrator` with the
   generated password, not the upstream default.
4. For a repeatable test run
   `./scripts/e2e_local_auth.sh "$upstream" "/absolute/path/to/loom_cli"`.
   This script needs PostgreSQL 17, Bash, curl and Python and uses fresh
   loopback databases. It tests unchanged ordinary demos, startup refusal,
   signup denial and generated admin login across a restart.

The existing `demo-accounts.py` helper intentionally uses signup and **does
not work** with closed auth. This proof does not implement an invitation or
managed user-provisioning workflow.

## Still unsuitable for real users or production

Pinned Loom retains its legacy fast SHA-256 verifier with a fixed salt
prefix, broad demo middleware and browser sessions without production TLS
configuration. Neither the password generator nor closed signup audits
authorization elsewhere, adds modern password storage, enforces throttling,
or implements account recovery/rotation. Equipment Booking may still use
upstream realtime; Help Desk disables it separately. This is a tightly
scoped local boot/control check, not approval to put the service online.

The patches apply to upstream Loom and accompany its
[upstream source and license](https://github.com/shridarpatil/loom/blob/08d59c2af7a20b5c3bd80c33650f75b92a6face3/LICENSE).
No Loom binary is distributed here.
