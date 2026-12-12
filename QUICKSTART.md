# Try ClassDesk Loom locally

Try two fictional desks: sign in as a clerk to request equipment and as a reviewer to decide it; then apply for a course, approve it as a different user, and download the matching applications. This is a **local preview for operators**, not a hosted app or a Frappe replacement.

## 1. Prepare a fresh Linux checkout

Use a regular non-root Linux account with Bash, Git, curl, Python 3.12 with venv, Rustup, C build tools (GCC, make, Bison, Flex, pkg-config), PostgreSQL **17.12** server/client binaries, and Chromium system dependencies. No personal logins, existing database, secrets, or SQL setup are needed. The first build downloads pinned dependencies.

From the checkout root:

```bash
rustup toolchain install 1.94.0 --profile minimal
work="$(mktemp -d)"
python3.12 -m venv "$work/venv"
source "$work/venv/bin/activate"
python -m pip install -r tests/requirements-browser.txt
export PLAYWRIGHT_BROWSERS_PATH="$work/browsers"
python -m playwright install --only-shell chromium
```

If Playwright reports missing system libraries, use its Linux dependencies instructions or install them through your package manager, then return to your regular user. If you do not already have PostgreSQL 17.12, build the CI-pinned version with `scripts/build_proof_postgres.sh "$work/postgres"` and set `export PGBIN="$work/postgres/install/bin"`. Otherwise set `PGBIN` to your 17.12 bin directory if your `pg_config` points elsewhere.

## 2. Run the real two-desk check

```bash
scripts/verify_preview.sh "$work/loom-proof"
```

The command in GitHub Actions is the same. It builds the pinned and patched Loom CLI, starts disposable loopback services, and uses Chromium and the API to exercise the real app entry points:

| Desk | What the operator check exercises |
| --- | --- |
| Equipment Booking | A clerk submits a booking, a reviewer can act on it, and unrelated roles cannot use the queue. Bookings and their permissions survive changes to the other app. |
| Course Enrolment | An applicant submits an application, a reviewer approves it, and other roles cannot download it. The reviewer CSV contains only matching rows on the current page, not every applicant. |

Look for **PASS ClassDesk Loom preview**. The check shuts down its services and removes temporary databases and credentials; it does not leave a web URL running. When finished, deactivate the venv and remove the known temporary directory created above if you no longer need the build artifacts.

## 3. Try with sample data (persistent, loopback only)

The build verification above deliberately destroys its test database. To **open the two example desks**, reuse its pinned runtime with a **separate** named sample workspace:

```bash
mkdir -p "$HOME/.local/share"
scripts/try_sample.sh "$HOME/.local/share/classdesk-loom-sample" \
  "$work/loom-proof/upstream" "$work/loom-proof/cargo-target/debug/loom_cli"
```

The first invocation builds the converter, creates its own local PostgreSQL cluster,
installs both desks and provisions four fictional accounts with random passwords.
Open the two printed URLs. Each account is `<label>@example.test` with its corresponding
`<label>.password` file in the printed private logins directory. Use **applicant** to
submit a fictional course application and **reviewer** in a separate browser session
to approve it or download the filtered CSV. Use **clerk** and **book-reviewer** for
the analogous Equipment Booking workflow. Signup is closed.

Press Ctrl+C to stop the server and its PostgreSQL instance; run the **same**
command to reopen the same records, decisions and accounts. Use
`CLASSDESK_SAMPLE_PORT=8801` before the command if local port 8800 is occupied.
Keep the original pinned checkout and binary; do not remove `$work` while the
sample still uses that runtime. Choose a new path if first-time initialization
was interrupted; the launcher never repairs or overwrites an unrecognized workspace.
This self-contained sample uses private files and loopback; do not add real records
or expose either service over a network.

For the focused launch/reopen regression, run
`python3 tests/sample_launcher.py "$work/loom-proof/upstream" "$work/loom-proof/cargo-target/debug/loom_cli"`.
It uses independent scratch and checks both URLs, closed signup, role separation
and Arabic submissions surviving a full stop/reopen.

To try a separate example created only from its own specification, see
[Library Card](METADATA-APPS.md#create-a-different-app-without-editing-the-framework).
The verification command tests it in a separate disposable database; the
persistent two-desk launcher is unchanged.

## Optional background receipt proof

The verification command also reconciles a fictional approved page through the existing reviewer API into a private local SQLite ledger. It saves only stable application IDs. The proof fails before commit, retries, submits duplicates, then reopens the ledger in a later process after Loom restarts. It never uses an administrator API or sends messages. This is a bounded reconciliation proof, not an atomic enqueue or a complete register. See [receipt scope and design](BACKGROUND-RECEIPTS.md).

## Recovery boundary

The check adds one optional Enrolment field, verifies Booking is unchanged, and restores a synthetic logical backup into a distinct disposable PostgreSQL 17.12 instance on the same host. It does not copy session or API-key data, private policy/verifier files, or PostgreSQL cluster-wide roles and grants. It is not off-host backup, point-in-time recovery, or a supported production restore. See [the recovery proof](METADATA-APPS.md#recover-both-apps-into-a-separate-disposable-postgresql-instance).
