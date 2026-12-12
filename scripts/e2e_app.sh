#!/usr/bin/env bash
# Install and run a generated app in a disposable local cluster.
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if [[ $# -lt 2 || $# -gt 3 || ( $# == 3 && "$3" != --course-enrolment && "$3" != --library-card ) ]]; then
    printf 'Usage: %s LOOM_CHECKOUT ABSOLUTE_LOOM_CLI [--course-enrolment|--library-card]\n' "$0" >&2
    exit 2
fi
upstream="$(cd "$1" && pwd)"
loom_cli="$2"
sample="${3:-}"
slug=equipment_booking
case "$sample" in
    --course-enrolment) slug=course_enrolment; title="Course Enrolment"; spec=course-enrolment ;;
    --library-card) slug=library_card; title="Library Card"; spec=library-card ;;
esac
if [[ -n "$sample" ]]; then
    unset CLASSDESK_LOCAL_AUTH CLASSDESK_ADMIN_VERIFIER_FILE
    unset CLASSDESK_MANAGED_ROLE_POLICY_FILE CLASSDESK_MANAGED_BOOKING_FIXTURE
    unset CLASSDESK_HANDOFF_REFERENCE
fi
pin=08d59c2af7a20b5c3bd80c33650f75b92a6face3
if [[ ! -x "$loom_cli" ]] || [[ "$(git -C "$upstream" rev-parse HEAD)" != "$pin" ]]; then
    printf 'Use a built Loom CLI from the documented pinned checkout.\n' >&2
    exit 2
fi
if [[ "$(id -u)" == 0 ]]; then
    printf 'Run as a regular user. PostgreSQL cannot be started as root.\n' >&2
    exit 2
fi
pgbin="${PGBIN:-$(pg_config --bindir)}"
pg_share=()
if [[ -n "${PGSHARE:-}" ]]; then
    pg_share=(-L "$PGSHARE")
fi

umask 077
tmp="$(mktemp -d "${TMPDIR:-/tmp}/classdesk-loom.XXXXXX")"
loom_pid=''
cleanup() {
    if [[ -n "$loom_pid" ]]; then
        kill "$loom_pid" 2>/dev/null || true
        wait "$loom_pid" 2>/dev/null || true
    fi
    "$pgbin/pg_ctl" -D "$tmp/db" -m fast -w stop >/dev/null 2>&1 || true
    rm -rf -- "$tmp"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

read -r pg_port loom_port < <(python3 - <<'PY'
import socket
with socket.socket() as a, socket.socket() as b:
    a.bind(("127.0.0.1", 0))
    b.bind(("127.0.0.1", 0))
    print(a.getsockname()[1], b.getsockname()[1])
PY
)

export PGPASSWORD="$(python3 -c 'import secrets; print(secrets.token_urlsafe(24))')"
"$pgbin/initdb" -D "$tmp/db" "${pg_share[@]}" --username=classdesk_demo --encoding=UTF8 --no-locale \
    --auth-local=scram-sha-256 --auth-host=scram-sha-256 --pwfile=<(printf '%s\n' "$PGPASSWORD") > "$tmp/init.log"
"$pgbin/pg_ctl" -D "$tmp/db" -l "$tmp/postgres.log" \
    -o "-h 127.0.0.1 -p $pg_port -c unix_socket_directories=''" -w start
"$pgbin/createdb" -h 127.0.0.1 -p "$pg_port" -U classdesk_demo classdesk_demo


cargo build --locked --manifest-path "$root/Cargo.toml" --target-dir "$tmp/build"
bridge="$tmp/build/debug/classdesk-loom-bridge"
if [[ -n "$sample" ]]; then
    "$bridge" app from-spec "$root/fixtures/$spec-app.json" "$tmp/site"
else
    "$bridge" app new "$slug" "$tmp/site"
fi
export DATABASE_URL="postgresql://classdesk_demo:$PGPASSWORD@127.0.0.1:$pg_port/classdesk_demo"
export CLASSDESK_LOCAL_DEMO=yes CLASSDESK_PORT="$loom_port"
if [[ -n "$sample" ]]; then
    if "$root/scripts/app-runtime.sh" install "$tmp/site" "$slug" "$upstream" "$loom_cli" > "$tmp/refused.log" 2>&1; then
        echo "Unexpected open-profile acceptance"; exit 1
    fi
    grep -q 'Metadata desks require managed local auth' "$tmp/refused.log"
    # The HTTP runtime loads every installed app's APIs, not just its homepage.
    "$bridge" app new equipment_booking "$tmp/secondary"
    mv "$tmp/secondary/apps/equipment_booking" "$tmp/site/apps/equipment_booking"
    if timeout 5 "$root/scripts/app-runtime.sh" serve "$tmp/site" equipment_booking "$upstream" "$loom_cli" > "$tmp/refused.log" 2>&1; then
        echo "Unexpected unmanaged alternate homepage acceptance"; exit 1
    fi
    grep -q 'Metadata desks require managed local auth' "$tmp/refused.log"
    mv "$tmp/site/apps/equipment_booking" "$tmp/secondary/apps/equipment_booking"
    export CLASSDESK_LOCAL_AUTH=managed CLASSDESK_ADMIN_VERIFIER_FILE="$tmp/admin.phc"
    for label in admin applicant reviewer; do
        python3 -c 'import secrets; print(secrets.token_urlsafe(32))' > "$tmp/$label.password"
    done
    "$loom_cli" local-account verifier "$CLASSDESK_ADMIN_VERIFIER_FILE" < "$tmp/admin.password"
fi
"$root/scripts/app-runtime.sh" install "$tmp/site" "$slug" "$upstream" "$loom_cli"
if [[ -n "$sample" ]]; then
    # Enable only the operator-approved role bindings once the app is installed.
    install -m 600 "$root/fixtures/$spec-role-policy.json" "$tmp/role-policy.json"
    export CLASSDESK_MANAGED_ROLE_POLICY_FILE="$tmp/role-policy.json"
    "$loom_cli" local-account add-app applicant@example.test "$slug" "$title Applicant" < "$tmp/applicant.password"
    "$loom_cli" local-account add-app reviewer@example.test "$slug" "$title Reviewer" < "$tmp/reviewer.password"
    for role in Administrator "$title Unknown"; do
        if "$loom_cli" local-account add-app refused@example.test "$slug" "$role" < "$tmp/reviewer.password" > "$tmp/refused.log" 2>&1; then
            echo "Unexpected unapproved role acceptance"; exit 1
        fi
        grep -q 'Role is not approved for that installed app' "$tmp/refused.log"
    done
    if "$loom_cli" local-account add-app applicant@example.test "$slug" "$title Reviewer" < "$tmp/reviewer.password" > "$tmp/refused.log" 2>&1; then
        echo "Unexpected duplicate identity acceptance"; exit 1
    fi
    grep -q 'Managed identity already exists' "$tmp/refused.log"
    echo "PASS $title accounts provisioned through the operator CLI; unapproved and duplicate roles refused"
fi
base="http://127.0.0.1:$loom_port"
start_loom() {
    "$root/scripts/app-runtime.sh" serve "$tmp/site" "$slug" "$upstream" "$loom_cli" >>"$tmp/loom.log" 2>&1 &
    loom_pid=$!
    for _ in {1..80}; do
        if curl --noproxy '*' -fs --max-time 1 "$base/api/health" >/dev/null; then return; fi
        if ! kill -0 "$loom_pid" 2>/dev/null; then break; fi
        sleep .2
    done
    tail -60 "$tmp/loom.log" >&2
    return 1
}
start_loom
if [[ -n "$sample" ]]; then
    python3 "$root/tests/metadata_app_http.py" "$base" create "$tmp/test-state" "$title" "$tmp" || { tail -60 "$tmp/loom.log" >&2; exit 1; }
    kill "$loom_pid"
    wait "$loom_pid" 2>/dev/null || true
    loom_pid=''
    start_loom
    python3 "$root/tests/metadata_app_http.py" "$base" restart "$tmp/test-state" "$title"
    if [[ "${CLASSDESK_BROWSER_TEST:-}" == yes ]]; then
        python3 "$root/tests/browser_metadata_app.py" "$base" "$tmp/test-state" "$title"
    fi
    exit 0
fi
python3 "$root/tests/smoke_app.py" "$base" create "$tmp/test-state" || { tail -60 "$tmp/loom.log" >&2; exit 1; }
kill "$loom_pid"
wait "$loom_pid" 2>/dev/null || true
loom_pid=''
start_loom
python3 "$root/tests/smoke_app.py" "$base" restart "$tmp/test-state" || { tail -60 "$tmp/loom.log" >&2; exit 1; }
if [[ "${CLASSDESK_BROWSER_TEST:-}" == yes ]]; then
    python3 "$root/tests/browser_app.py" "$base" "$tmp/test-state"
fi
