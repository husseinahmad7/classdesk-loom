#!/usr/bin/env bash
# First launch creates a synthetic workspace; later launches reopen it.
set -euo pipefail
umask 077
die() { printf '%s\n' "$*" >&2; exit 2; }
[[ $# == 3 && "$1" == /* && "$2" == /* && "$3" == /* && "$(id -u)" != 0 ]] ||
    die "Usage (as a regular Linux user): $0 ABSOLUTE_SAMPLE_WORKSPACE ABSOLUTE_LOOM_CHECKOUT ABSOLUTE_LOOM_CLI"
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
work="$1"; upstream="$(cd "$2" && pwd -P)"; cli="$3"
[[ -x "$cli" && "$(git -C "$upstream" rev-parse HEAD)" == 08d59c2af7a20b5c3bd80c33650f75b92a6face3 ]] ||
    die "Use the patched runtime from the documented pinned Loom build."
pgbin="${PGBIN:-$(pg_config --bindir)}"
pgshare=()
[[ -z "${PGSHARE:-}" ]] || pgshare=(-L "$PGSHARE")
[[ "$("$pgbin/postgres" --version)" =~ ^postgres\ \(PostgreSQL\)\ 17\.12($|\ ) ]] ||
    die "PostgreSQL 17.12 is required. Set PGBIN to its bin directory."
port="${CLASSDESK_SAMPLE_PORT:-8800}"
[[ "$port" =~ ^[1-9][0-9]{0,4}$ ]] && ((port <= 65535)) || die "Invalid CLASSDESK_SAMPLE_PORT."

# Never point tools at caller-supplied databases or inherit session profiles.
for name in ${!PG@} ${!CLASSDESK_@}; do unset "$name"; done
unset DATABASE_URL
[[ ! -L "$work" ]] || die "The sample workspace cannot be a symlink."
fresh=no
if mkdir -m 700 -- "$work" 2>/dev/null; then fresh=yes; fi
[[ -d "$work" && "$(stat -c '%a:%u' -- "$work")" == "700:$(id -u)" ]] ||
    die "Choose a new absolute sample directory in an existing parent directory."
work="$(cd "$work" && pwd -P)"
marker="$work/.classdesk-loom-sample-v1"
if [[ "$fresh" == no ]]; then
    [[ -f "$marker" && ! -L "$marker" && "$(< "$marker")" == 'classdesk-loom-sample-v1' ]] ||
        die "Refusing an existing or incomplete directory. Pick a new workspace instead."
fi
exec 9>"$work/launcher.lock"
flock -n 9 || die "This sample workspace is already running."
pg_started=no; loom_pid=''
cleanup() {
    if [[ -n "$loom_pid" ]]; then kill "$loom_pid" 2>/dev/null || true; wait "$loom_pid" 2>/dev/null || true; fi
    if [[ "$pg_started" == yes ]]; then
        "$pgbin/pg_ctl" -D "$work/db" -m fast -w stop >/dev/null 2>&1 ||
            printf 'PostgreSQL did not stop cleanly; inspect %s/postgres.log.\n' "$work" >&2
    fi
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
project="$work/site"
export CLASSDESK_LOCAL_AUTH=managed CLASSDESK_LOCAL_DEMO=yes CLASSDESK_PORT="$port"
export CLASSDESK_ADMIN_VERIFIER_FILE="$work/admin.phc"
policy="$work/role-policy.json"
runtime() { "$root/scripts/app-runtime.sh" "$1" "$project" course_enrolment "$upstream" "$cli" "${@:2}"; }
password() { python3 -c 'import secrets; print(secrets.token_urlsafe(32))'; }

# Do the potentially long build before opening a database listener.
if [[ "$fresh" == yes ]]; then
    cargo +1.94.0 build --locked --manifest-path "$root/Cargo.toml" --target-dir "$work/build"
    bridge="$work/build/debug/classdesk-loom-bridge"
    "$bridge" app from-spec "$root/fixtures/course-enrolment-app.json" "$project"
    "$bridge" app new equipment_booking "$work/booking"
    mv -- "$work/booking/apps/equipment_booking" "$project/apps/equipment_booking"
    mkdir -- "$work/logins"
    for label in applicant reviewer clerk book-reviewer; do password > "$work/logins/$label.password"; done
    password > "$work/db.password"
    password | "$cli" local-account verifier "$CLASSDESK_ADMIN_VERIFIER_FILE"
    "$pgbin/initdb" -D "$work/db" "${pgshare[@]}" --username=classdesk_demo --encoding=UTF8 --no-locale         --auth-local=scram-sha-256 --auth-host=scram-sha-256 --pwfile="$work/db.password" > "$work/init.log"
fi
pg_port="$(python3 - "$port" <<'PY'
import socket
import sys
with socket.socket() as a, socket.socket() as b:
    # Refuse an occupied app port rather than report another site's URL.
    a.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    a.bind(("127.0.0.1", int(sys.argv[1])))
    b.bind(("127.0.0.1", 0))
    print(b.getsockname()[1])
PY
)"
export PGPASSWORD="$(< "$work/db.password")"
export DATABASE_URL="postgresql://classdesk_demo:$PGPASSWORD@127.0.0.1:$pg_port/classdesk_demo"
if "$pgbin/pg_ctl" -D "$work/db" status >/dev/null 2>&1; then
    die "This sample database is already running. Stop it before reopening."
fi
# Set ownership before start so an interrupt during pg_ctl still cleans up.
pg_started=yes
"$pgbin/pg_ctl" -D "$work/db" -l "$work/postgres.log"     -o "-h 127.0.0.1 -p $pg_port -c unix_socket_directories=''" -w start 9>&- >/dev/null
if [[ "$fresh" == yes ]]; then
    "$pgbin/createdb" -h 127.0.0.1 -p "$pg_port" -U classdesk_demo classdesk_demo
    runtime install
    python3 - "$root/fixtures/course-enrolment-role-policy.json" "$policy" <<'PY'
import json
import sys
from pathlib import Path
src, dest = map(Path, sys.argv[1:])
value = json.loads(src.read_text())
value["grants"] += [
    {"app": "equipment_booking", "module": "Equipment Booking", "role": "Equipment Booking " + role}
    for role in ("Clerk", "Reviewer")
]
dest.write_text(json.dumps(value) + "\n")
PY
    export CLASSDESK_MANAGED_ROLE_POLICY_FILE="$policy"
    provision() { "$cli" local-account add-app "$1@example.test" "$2" "$3" < "$work/logins/$1.password"; }
    provision applicant course_enrolment "Course Enrolment Applicant"
    provision reviewer course_enrolment "Course Enrolment Reviewer"
    provision clerk equipment_booking "Equipment Booking Clerk"
    provision book-reviewer equipment_booking "Equipment Booking Reviewer"
    printf 'classdesk-loom-sample-v1\n' > "$marker"
else
    export CLASSDESK_MANAGED_ROLE_POLICY_FILE="$policy"
fi
unset PGPASSWORD

"$root/scripts/app-runtime.sh" serve-desks "$project" course_enrolment "$upstream" "$cli" equipment_booking     9>&- > "$work/server.log" 2>&1 &
loom_pid=$!
base="http://127.0.0.1:$port"
for _ in {1..100}; do
    kill -0 "$loom_pid" 2>/dev/null || break
    if curl --noproxy '*' -fs --max-time 1 "$base/api/health" >/dev/null; then
        cat <<URLS
Course Enrolment:   $base/desks/course_enrolment/index.html
Equipment Booking:  $base/desks/equipment_booking/index.html
Sample account passwords: $work/logins
Press Ctrl+C to stop. Run the same command to reopen these sample records.
URLS
        wait "$loom_pid"
        exit
    fi
    sleep .2
done
tail -40 "$work/server.log" >&2
die "Loom did not start."
