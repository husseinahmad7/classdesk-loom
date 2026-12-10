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

## Version 1 contract

- Supply one ASCII app slug, an English title, an Arabic title, and one to
  eight required fields with stable keys and English/Arabic labels.
- The first field is short `Data`; later fields may be `Data` or `Text`.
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
workflow rules, bulk database exports, managed provisioning for arbitrary generated
apps, or versioned changes to installed metadata. The managed launcher is
verified for this Course Enrolment sample; its policy is reviewed and set by
the local operator, not generated or enabled automatically. This remains an
isolated local proof, not a customer account service. No hosted app is created.
