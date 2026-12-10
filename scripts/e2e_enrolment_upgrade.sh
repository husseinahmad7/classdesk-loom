#!/usr/bin/env bash
# Prove additive metadata migration across two apps on disposable PostgreSQL.
set -euo pipefail
unset CLASSDESK_MANAGED_BOOKING_FIXTURE CLASSDESK_MANAGED_ROLE_POLICY_FILE
unset CLASSDESK_HANDOFF_REFERENCE
umask 077

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if [[ $# != 2 ]]; then
    printf 'Usage: %s LOOM_CHECKOUT ABSOLUTE_LOOM_CLI\n' "$0" >&2
    exit 2
fi
upstream="$(cd "$1" && pwd)"
loom_cli="$2"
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

tmp="$(mktemp -d "${TMPDIR:-/tmp}/classdesk-loom.XXXXXX")"
loom_pid=''
cleanup() {
    if [[ -n "$loom_pid" ]]; then
        kill "$loom_pid" 2>/dev/null || true
        wait "$loom_pid" 2>/dev/null || true
    fi
    "$pgbin/pg_ctl" -D "$tmp/recovery-db" -m fast -w stop >/dev/null 2>&1 || true
    "$pgbin/pg_ctl" -D "$tmp/db" -m fast -w stop >/dev/null 2>&1 || true
    rm -rf -- "$tmp"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

read -r pg_port loom_port restore_port < <(python3 - <<'PY'
import socket
with socket.socket() as a, socket.socket() as b, socket.socket() as c:
    for sock in (a, b, c):
        sock.bind(("127.0.0.1", 0))
    print(*(sock.getsockname()[1] for sock in (a, b, c)))
PY
)

export PGPASSWORD="$(python3 -c 'import secrets; print(secrets.token_urlsafe(24))')"
"$pgbin/initdb" -D "$tmp/db" "${pg_share[@]}" --username=classdesk_demo --encoding=UTF8 --no-locale \
    --auth-local=scram-sha-256 --auth-host=scram-sha-256 --pwfile=<(printf '%s\n' "$PGPASSWORD") > "$tmp/init.log"
"$pgbin/pg_ctl" -D "$tmp/db" -l "$tmp/postgres.log" \
    -o "-h 127.0.0.1 -p $pg_port -c unix_socket_directories=''" -w start
dbname=classdesk_demo
"$pgbin/createdb" -h 127.0.0.1 -p "$pg_port" -U classdesk_demo "$dbname"
export CLASSDESK_LOCAL_AUTH=managed CLASSDESK_LOCAL_DEMO=yes CLASSDESK_PORT="$loom_port"
export DATABASE_URL="postgresql://classdesk_demo:$PGPASSWORD@127.0.0.1:$pg_port/$dbname"
export CLASSDESK_ADMIN_VERIFIER_FILE="$tmp/admin.phc"
cargo build --locked --manifest-path "$root/Cargo.toml" --target-dir "$tmp/build"
bridge="$tmp/build/debug/classdesk-loom-bridge"
project="$tmp/site"
"$bridge" app from-spec "$root/fixtures/course-enrolment-app.json" "$project"
"$bridge" app new equipment_booking "$tmp/booking"
mv "$tmp/booking/apps/equipment_booking" "$project/apps/equipment_booking"

for label in admin applicant reviewer clerk book-reviewer; do
    python3 -c 'import secrets; print(secrets.token_urlsafe(32))' > "$tmp/$label.password"
done
"$loom_cli" local-account verifier "$CLASSDESK_ADMIN_VERIFIER_FILE" < "$tmp/admin.password"
runtime() { "$root/scripts/app-runtime.sh" "$1" "$project" course_enrolment "$upstream" "$loom_cli" "${@:2}"; }
sql() { "$pgbin/psql" -X -h 127.0.0.1 -p "$pg_port" -U classdesk_demo -d "$dbname" -v ON_ERROR_STOP=1 -At "$@"; }

runtime install
export CLASSDESK_MANAGED_ROLE_POLICY_FILE="$tmp/role-policy.json"
python3 - "$root/fixtures/course-enrolment-role-policy.json" "$CLASSDESK_MANAGED_ROLE_POLICY_FILE" <<'PY'
import json
import sys
from pathlib import Path

parsed = json.loads(Path(sys.argv[1]).read_text())
parsed["grants"] += [
    {"app": "equipment_booking", "module": "Equipment Booking", "role": "Equipment Booking " + role}
    for role in ("Clerk", "Reviewer")
]
Path(sys.argv[2]).write_text(json.dumps(parsed))
PY
provision() { "$loom_cli" local-account add-app "$1@example.test" "$2" "$3" < "$tmp/$1.password"; }
provision applicant course_enrolment "Course Enrolment Applicant"
provision reviewer course_enrolment "Course Enrolment Reviewer"
provision clerk equipment_booking "Equipment Booking Clerk"
provision book-reviewer equipment_booking "Equipment Booking Reviewer"

base="http://127.0.0.1:$loom_port"
start() {
    "$root/scripts/app-runtime.sh" serve-desks "$project" course_enrolment "$upstream" "$loom_cli" equipment_booking >"$tmp/server.log" 2>&1 &
    loom_pid=$!
    for _ in {1..100}; do
        if curl --noproxy '*' -fs --max-time 1 "$base/api/health" >/dev/null; then return; fi
        if ! kill -0 "$loom_pid" 2>/dev/null; then break; fi
        sleep .2
    done
    tail -40 "$tmp/server.log" >&2
    return 1
}
stop() { kill "$loom_pid"; wait "$loom_pid" 2>/dev/null || true; loom_pid=''; }

logical_schema() {
    sql -v table="$1" -v doctype="$2" <<'SQL'
SELECT jsonb_build_array(name,module,meta) FROM "__doctype" WHERE name=:'doctype';
SELECT jsonb_agg(jsonb_build_array(column_name,data_type,is_nullable,column_default,character_maximum_length) ORDER BY column_name)
  FROM information_schema.columns WHERE table_schema='public' AND table_name=:'table';
SELECT coalesce(jsonb_agg(jsonb_build_array(conname,pg_get_constraintdef(oid)) ORDER BY conname),'[]')
  FROM pg_constraint WHERE conrelid=:'table'::regclass;
SELECT coalesce(jsonb_agg(jsonb_build_array(indexname,indexdef) ORDER BY indexname),'[]')
  FROM pg_indexes WHERE schemaname='public' AND tablename=:'table';
SQL
}
booking_snapshot() {
    (cd "$project/apps/equipment_booking" && find . -type f -print0 | sort -z | xargs -0 sha256sum)
    logical_schema equipment_booking_request "Equipment Booking Request"
    sql <<'SQL'
SELECT 'equipment_booking_request'::regclass::oid;
SELECT jsonb_agg(to_jsonb(r) ORDER BY id) FROM equipment_booking_request r;
SELECT jsonb_agg(to_jsonb(r) ORDER BY id) FROM role r
  WHERE id IN ('Equipment Booking Clerk','Equipment Booking Reviewer');
SELECT jsonb_agg(jsonb_build_array(id,enabled,roles_json) ORDER BY id)
  FROM "user" WHERE id IN ('clerk@example.test','book-reviewer@example.test');
SELECT jsonb_build_array(app->'name',app->'modules') FROM "__site_config",
  jsonb_array_elements(value) app WHERE key='installed_apps' AND app->>'name'='equipment_booking';
SQL
}
both_schemas() {
    grep '^version = ' "$project/apps/equipment_booking/loom_app.toml"
    grep '^version = ' "$project/apps/course_enrolment/loom_app.toml"
    logical_schema equipment_booking_request "Equipment Booking Request"
    logical_schema course_enrolment_application "Course Enrolment Application"
    sql <<'SQL'
SELECT jsonb_agg(jsonb_build_array(id,role_name,module,is_custom) ORDER BY id) FROM role
  WHERE module IN ('Course Enrolment','Equipment Booking');
SELECT jsonb_agg(jsonb_build_array(app->'name',app->'modules') ORDER BY app->>'name')
  FROM "__site_config",jsonb_array_elements(value) app
  WHERE key='installed_apps' AND app->>'name' IN ('course_enrolment','equipment_booking');
SQL
}

start
python3 "$root/tests/enrolment_upgrade_http.py" "$base" v1 "$tmp"
stop
booking_snapshot > "$tmp/booking-before"
oid="$(sql -c "SELECT 'course_enrolment_application'::regclass::oid")"
[[ "$(sql -c 'SELECT count(*) FROM course_enrolment_application')" == 2 ]]

# The staging script must refuse customized v1 source rather than overwrite it.
config="$project/apps/course_enrolment/desk/config.json"
cp "$config" "$tmp/config"
printf '\n' >> "$config"
if python3 "$root/scripts/upgrade-enrolment.py" "$bridge" "$project" >"$tmp/refusal" 2>&1; then
    echo "Unexpected acceptance of edited source" >&2; exit 1
fi
grep -q "source isn't the unchanged generated v1" "$tmp/refusal"
[[ "$(wc -c < "$config")" -eq "$(($(wc -c < "$tmp/config") + 1))" ]]
cp "$tmp/config" "$config"
python3 "$root/scripts/upgrade-enrolment.py" "$bridge" "$project"
runtime migrate
[[ "$(sql -c "SELECT 'course_enrolment_application'::regclass::oid")" == "$oid" ]]
[[ "$(sql -c 'SELECT count(*) FROM course_enrolment_application WHERE preferred_schedule IS NULL')" == 2 ]]
start
booking_snapshot > "$tmp/booking-after"
cmp "$tmp/booking-before" "$tmp/booking-after"
echo "PASS sibling Booking source/version, table identity, schema, exact data and role assignments unchanged"
python3 "$root/tests/enrolment_upgrade_http.py" "$base" v2 "$tmp"
stop
start
python3 "$root/tests/enrolment_upgrade_http.py" "$base" restart "$tmp"
stop
both_schemas > "$tmp/upgraded-schema"
source_project="$project"

# Independent clean v2 installation of both apps, compared by logical names/types/defaults
# rather than allocation differences such as the physical column order and OIDs.
dbname=classdesk_demo_fresh
"$pgbin/createdb" -h 127.0.0.1 -p "$pg_port" -U classdesk_demo "$dbname"
export DATABASE_URL="postgresql://classdesk_demo:$PGPASSWORD@127.0.0.1:$pg_port/$dbname"
unset CLASSDESK_MANAGED_ROLE_POLICY_FILE
project="$tmp/fresh"
"$bridge" app from-spec "$root/fixtures/course-enrolment-app-v2.json" "$project"
"$bridge" app new equipment_booking "$tmp/fresh-booking"
mv "$tmp/fresh-booking/apps/equipment_booking" "$project/apps/equipment_booking"
runtime install
both_schemas > "$tmp/fresh-schema"
diff -u "$tmp/upgraded-schema" "$tmp/fresh-schema"
echo "PASS upgraded and fresh v2 have equivalent DocTypes, logical tables, constraints, indexes, and app roles"


# Backup and restore to a distinct temporary PostgreSQL installation. No app
# is pointed at the target until the offline schema/data/role checks pass.
if [[ "${CLASSDESK_ENROLMENT_RESTORE_TEST:-}" != yes ]]; then exit 0; fi
fresh_project="$project"
project="$source_project"
dbname=classdesk_demo
export DATABASE_URL="postgresql://classdesk_demo:$PGPASSWORD@127.0.0.1:$pg_port/$dbname"
export CLASSDESK_MANAGED_ROLE_POLICY_FILE="$tmp/role-policy.json"
restorable_state() {
    (cd "$project/apps" && find course_enrolment equipment_booking -type f -print0 | sort -z | xargs -0 sha256sum)
    both_schemas
    sql <<'SQL'
SELECT jsonb_agg(to_jsonb(r) ORDER BY id) FROM course_enrolment_application r;
SELECT jsonb_agg(to_jsonb(r) ORDER BY id) FROM equipment_booking_request r;
SELECT jsonb_agg(to_jsonb(r) ORDER BY id) FROM role r
  WHERE module IN ('Course Enrolment','Equipment Booking');
SELECT jsonb_agg(jsonb_build_array(id,enabled,roles_json) ORDER BY id) FROM "user"
  WHERE id IN ('applicant@example.test','reviewer@example.test','clerk@example.test','book-reviewer@example.test');
SQL
}
restorable_state > "$tmp/source-expected"
source_identity="$(sql -c 'SELECT system_identifier FROM pg_control_system()')"
[[ -n "$source_identity" && "$(sql -c 'SELECT count(*) FROM "__session"')" -gt 0 ]]
archive="$tmp/site.dump"
"$pgbin/pg_dump" -h 127.0.0.1 -p "$pg_port" -U classdesk_demo -d "$dbname" \
    --format=custom --no-owner --no-privileges \
    --exclude-table-data=public.__session --exclude-table-data=public.__user_api_key \
    --file="$archive"
[[ "$(stat -c '%a' "$archive")" == 600 ]]

# A write made after taking the backup must not appear at the restore target.
start
python3 "$root/tests/enrolment_upgrade_http.py" "$base" after-backup "$tmp"
stop
restorable_state > "$tmp/source-late"
if cmp -s "$tmp/source-expected" "$tmp/source-late"; then
    echo "Expected a source write after the backup." >&2
    exit 1
fi
"$pgbin/pg_ctl" -D "$tmp/db" -m fast -w stop

# New PGDATA, port and PostgreSQL password; the same supported disposable
# login/database names. PostgreSQL instance-wide users/grants are not imported.
export PGPASSWORD="$(python3 -c 'import secrets; print(secrets.token_urlsafe(24))')"
pg_port="$restore_port"
"$pgbin/initdb" -D "$tmp/recovery-db" "${pg_share[@]}" --username=classdesk_demo --encoding=UTF8 --no-locale \
    --auth-local=scram-sha-256 --auth-host=scram-sha-256 --pwfile=<(printf '%s\n' "$PGPASSWORD") > "$tmp/recovery-init.log"
"$pgbin/pg_ctl" -D "$tmp/recovery-db" -l "$tmp/recovery-postgres.log" \
    -o "-h 127.0.0.1 -p $pg_port -c unix_socket_directories=''" -w start
"$pgbin/createdb" -h 127.0.0.1 -p "$pg_port" -U classdesk_demo "$dbname"
target_identity="$(sql -c 'SELECT system_identifier FROM pg_control_system()')"
[[ -n "$target_identity" && "$target_identity" != "$source_identity" ]]
[[ "$(sql -c "SELECT count(*) FROM pg_tables WHERE schemaname='public'")" == 0 ]]
"$pgbin/pg_restore" -h 127.0.0.1 -p "$pg_port" -U classdesk_demo -d "$dbname" \
    --single-transaction --exit-on-error --no-owner --no-privileges "$archive"

project="$fresh_project"
restorable_state > "$tmp/restored-before-app"
cmp "$tmp/source-expected" "$tmp/restored-before-app"
[[ "$(sql -c 'SELECT count(*) FROM "__session"')" == 0 ]]
[[ "$(sql -c 'SELECT count(*) FROM "__user_api_key"')" == 0 ]]
echo "PASS separate PostgreSQL instance matches source snapshot before app startup; sessions and API keys excluded"

# The archive is not a substitute for reviewed source, verifier or role policy.
install -m 600 "$tmp/admin.phc" "$tmp/recovery-admin.phc"
install -m 600 "$tmp/role-policy.json" "$tmp/recovery-policy.json"
export CLASSDESK_ADMIN_VERIFIER_FILE="$tmp/recovery-admin.phc"
export CLASSDESK_MANAGED_ROLE_POLICY_FILE="$tmp/recovery-policy.json"
export DATABASE_URL="postgresql://classdesk_demo:$PGPASSWORD@127.0.0.1:$pg_port/$dbname"
start
python3 "$root/tests/enrolment_upgrade_http.py" "$base" restored-write "$tmp"
stop
start
python3 "$root/tests/enrolment_upgrade_http.py" "$base" restored-restart "$tmp"
stop
