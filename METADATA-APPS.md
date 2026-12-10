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
services, provisions fictional accounts through Loom HTTP, and never uses
manual SQL. Do not run it against real student data.

## Version 1 contract

- Supply one ASCII app slug, an English title, an Arabic title, and one to
  eight required fields with stable keys and English/Arabic labels.
- The first field is short `Data`; later fields may be `Data` or `Text`.
  The app generates a server-side validation hook and assigns owner from the
  session, not the caller's submitted value.
- The **Applicant** role creates but cannot read the queue or approve. The
  **Reviewer** reads and approves, but cannot submit a new application as
  an applicant, edit records, or delete them. An unrelated signed-in user
  cannot read or submit applications. Approval uses Loom's native Submit
  transition from Pending to Approved.
- The review filter applies to the page returned by Loom, not the full
  database. The browser sends requests only to the same-origin Loom API.
- Use distinct app slugs and English titles for separate apps; cross-app
  installation of generated specs is not in this proof.

This first version does not include link fields, relations, arbitrary
workflow rules, report exports, general managed-role provisioning, or
versioned changes to installed metadata. The proof uses synthetic users
in the pinned local starter profile, which has demo bootstrap credentials
and signup; it is not a production configuration. No hosted app is created.
