# Metadata-driven application starter

Generate the fictional Course Enrolment desk without modifying Loom core or
copying a handwritten app. The JSON specification is versioned application
input; it is not a Frappe export and does not change your framework settings.

## Generate and run

Build the bridge with Rust 1.94 and a locked Cargo build:

```sh
cargo build --locked
target/debug/classdesk-loom-bridge app from-spec fixtures/course-enrolment-app.json ./enrolment-project
```

Use a new project directory. The command refuses an existing destination,
unsupported metadata, duplicate field keys and unsafe path or schema names.
It generates the Loom DocType, role fixtures, a validation hook, and the
browser form and queue using one shared metadata-rendered desk.

In a regular account with PostgreSQL 17.12, the pinned Loom executable, and
Python Playwright/Chromium installed from the pinned browser requirements,
exercise the whole flow using a disposable database:

```sh
CLASSDESK_BROWSER_TEST=yes scripts/e2e_app.sh \
  "$loom_checkout" "$absolute_loom_cli" --course-enrolment
```

See [APP-DEVELOPMENT](APP-DEVELOPMENT.md) for the pinned upstream build and
how to select `PGBIN` and `CHROMIUM`. The test starts and stops IPv4 loopback
services, provisions fictional accounts through the managed Loom CLI, and never
uses public signup, HTTP role assignment, or manual SQL. Do not run it against
real student data.

## Set up local demo accounts without public signup

The Course Enrolment launcher requires the managed profile. Follow
[Managed auth](MANAGED-AUTH.md) to build the pinned patched runtime, configure a
disposable loopback database and create an owner-only administrator verifier.
Install the app before enabling the role policy, so the installed module and
custom roles exist. From a shell with the same local demo environment:

```bash
export CLASSDESK_LOCAL_AUTH=managed
scripts/app-runtime.sh install ./enrolment-project course_enrolment "$loom_checkout" "$absolute_loom_cli"
# Only use this example for the reviewed Course Enrolment spec.
# Set PRIVATE_DIR to an absolute private directory outside the generated desk.
install -m 600 fixtures/course-enrolment-role-policy.json "$PRIVATE_DIR/course-roles.json"
export CLASSDESK_MANAGED_ROLE_POLICY_FILE="$PRIVATE_DIR/course-roles.json"

read -r -s -p "Fictional applicant password: " password; printf '\n'
printf '%s' "$password" | "$absolute_loom_cli" local-account add-app \
    applicant@example.test course_enrolment "Course Enrolment Applicant"
unset password
read -r -s -p "Fictional reviewer password: " password; printf '\n'
printf '%s' "$password" | "$absolute_loom_cli" local-account add-app \
    reviewer@example.test course_enrolment "Course Enrolment Reviewer"
unset password

scripts/app-runtime.sh serve ./enrolment-project course_enrolment "$loom_checkout" "$absolute_loom_cli"
```

Keep the verifier and policy configured on restart. They stay outside the
browser's public files. The proof verifies that public signup is unavailable,
the old demo administrator password fails, unapproved roles and duplicate
accounts are refused, and each role can sign in independently after restart.

## Create a different app without editing the framework

Library Card is a separate fictional desk: a reader requests a card at a
branch, then a librarian can review and approve it. It uses its own app slug,
fields and roles rather than a copy of the Course Enrolment desk. Generate it
from its JSON specification:

```bash
target/debug/classdesk-loom-bridge app from-spec fixtures/library-card-app.json ./library-project
```

Follow the same managed operator setup above, substituting `library_card`,
the [Library Card policy](fixtures/library-card-role-policy.json) and its
`Library Card Applicant` and `Library Card Reviewer` roles. The role policy
is private operator input, not generated or enabled by the scaffold. Newly
generated metadata apps contain a marker so the operator wrapper refuses to
install or serve them with public signup.

Run the repeatable test against the same pinned managed runtime:

```bash
CLASSDESK_BROWSER_TEST=yes scripts/e2e_app.sh \
  "$loom_checkout" "$absolute_loom_cli" --library-card
```

This example exercises fictional records, Arabic labels, permission boundaries,
reviewer approval and data persistence in its own disposable database. It is
not a public library service or proof of arbitrary multi-app composition.

## Reviewer CSV download

Sign in as the reviewer, filter the queue if needed, and choose
**Download filtered CSV**. It saves only matches from the current list page
in the selected language, with the application fields and status. It does
not export account information, other pages, or data from another app.
A fresh reviewer-authorized API read is required; an expired session cannot
export cached results.

The file uses UTF-8 with a BOM for Arabic, standard CSV quoting, and a text
prefix on cells that could otherwise be interpreted as formulas. When opening
in a spreadsheet, import the columns as text to avoid its own type
conversions. This is a local file, not an emailed report or all-records export.

## Additive metadata upgrade proof

Run this against the same pinned managed runtime and a disposable PostgreSQL
17.12 instance (the script starts and stops its own cluster):

```bash
scripts/e2e_enrolment_upgrade.sh "$loom_checkout" "$absolute_loom_cli"
```

The test generates Course Enrolment v1 and Equipment Booking, provisions
four separate app roles through the managed CLI, then records approved and
pending applications plus an approved booking. With the server stopped, the
staging helper refuses edited source and replaces only the exact generated
Course Enrolment tree with v2. Loom's native site-wide migration adds one
nullable field, **Preferred schedule**. Existing decisions are unchanged
and existing records have no inferred schedule.

The proof compares the sibling Booking source, app version, table identity,
schema, data and grants before and after migration. It also compares the
upgraded logical schema with a fresh two-app v2 install and checks both
apps' new writes and access rules after restart. No manual SQL changes;
inspection queries check the two disposable databases.

This is one supported additive example for the unchanged proof site, not a
general source migration tool or a rollback for live databases. The staging
helper leaves the prior generated source outside `apps/`, but source alone
does not restore a database. Renames, type changes, removals and upgrades
of customized applications are not proven.

## Recover both apps into a separate disposable PostgreSQL instance

```bash
CLASSDESK_ENROLMENT_RESTORE_TEST=yes scripts/e2e_enrolment_upgrade.sh \
  "$loom_checkout" "$absolute_loom_cli"
```

The recovery gate uses PostgreSQL 17.12 on both sides. It stops Loom, writes
a private custom-format `pg_dump` of the upgraded synthetic database, then
makes one extra source-only application to test the snapshot boundary. It
stops the source and initializes an independent loopback instance with a
different cluster identity, port and database password. It restores into an
empty database in one transaction, using `--no-owner --no-privileges` and
`--exit-on-error`. It compares the recovered app schemas, namespaced roles,
identity/role assignments and exact Enrolment and Booking records **before**
allowing Loom to start on the target.

Session and API-key table **data** are excluded from the archive. Normal
managed user password verifiers remain application data and are sensitive,
even when not plaintext. The proof uses a 0600 temporary archive and erases
the disposable work directory at exit; it does not upload archive bytes.
The operator still needs matching trusted app files and separate private
administrator-verifier and managed-role policy files. The target recreates
the required disposable PostgreSQL login rather than copying cluster-wide
roles or grants. After boot, all four app roles authenticate and retain their
boundaries, public signup stays closed, existing decisions and IDs survive,
the later source-only record is absent, and both apps' new writes survive
another restart.

This proves an offline logical restore on the same PostgreSQL version with
synthetic data. It does not cover live point-in-time recovery, major-version
migration, encrypted off-host storage, rotation of application credentials,
or retention and restore of real customer data.

## Specification format version 1

- Supply one ASCII app slug, an English title, an Arabic title, and one to
  eight fields with stable keys and English/Arabic labels. Fields default to
  required. Set `required: false` for optional Data or Text fields. Specify
  `app_version` to version the generated app (default `0.1.0`).
- The first field is required short `Data`; later fields may be `Data` or `Text`.
  The app generates a server-side validation hook and assigns owner from the
  session, not the caller's submitted value.
- The **Applicant** role creates but cannot read the queue or approve. The
  **Reviewer** reads and approves, but cannot submit a new application as
  an applicant, edit records, or delete them. Anonymous visitors cannot read
  applications. Approval uses Loom's native Submit
  transition from Pending to Approved.
- The review filter applies to the page returned by Loom, not the full
  database. The browser sends requests only to the same-origin Loom API.
- Use distinct app slugs and English titles for separate apps; cross-app
  installation of generated specs is not in this proof.

This first version does not include link fields, relations, arbitrary
workflow rules, bulk database exports, general migrations of arbitrary metadata or automatic managed role provisioning.
The managed wrapper is exercised for Course Enrolment and Library Card. The
local operator reviews and provides the explicit role policy. This remains an
isolated local proof, not a customer account service. No hosted app is created.
