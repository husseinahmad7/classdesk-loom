#!/usr/bin/env bash
# Prove two native apps and one selective source upgrade on disposable PostgreSQL.
set -euo pipefail
unset CLASSDESK_MANAGED_BOOKING_FIXTURE CLASSDESK_MANAGED_ROLE_POLICY_FILE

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
"$pgbin/createdb" -h 127.0.0.1 -p "$pg_port" -U classdesk_demo classdesk_demo_fresh

export CLASSDESK_LOCAL_AUTH=managed CLASSDESK_LOCAL_DEMO=yes CLASSDESK_PORT="$loom_port"
export DATABASE_URL="postgresql://classdesk_demo:$PGPASSWORD@127.0.0.1:$pg_port/classdesk_demo_fresh"
export CLASSDESK_ADMIN_VERIFIER_FILE="$tmp/admin.phc"
umask 077
if [[ -n ${LOOM_BRIDGE_BINARY:-} ]]; then
    [[ "$LOOM_BRIDGE_BINARY" == /* && -x "$LOOM_BRIDGE_BINARY" ]] || exit 2
    bridge="$LOOM_BRIDGE_BINARY"
else
    cargo build --locked --manifest-path "$root/Cargo.toml" --target-dir "$tmp/build"
    bridge="$tmp/build/debug/classdesk-loom-bridge"
fi
"$bridge" app helpdesk v1 "$tmp/site"
"$bridge" app new equipment_booking "$tmp/booking"
mv "$tmp/booking/apps/equipment_booking" "$tmp/site/apps/equipment_booking"
for name in admin a b agent clerk reviewer; do
    python3 -c 'import secrets; print(secrets.token_urlsafe(32), end="")' > "$tmp/$name"
done
"$loom_cli" local-account verifier "$CLASSDESK_ADMIN_VERIFIER_FILE" < "$tmp/admin"
runtime() { "$root/scripts/app-runtime.sh" "$1" "$tmp/site" classdesk_helpdesk "$upstream" "$loom_cli"; }
sql() { "$pgbin/psql" -X -h 127.0.0.1 -p "$pg_port" -U classdesk_demo -d classdesk_demo_fresh -v ON_ERROR_STOP=1 -At "$@"; }
runtime install
# Native install scans the shared installed apps directory. Both role fixtures must exist.
if [[ "${CLASSDESK_TEST_OPERATOR_ROLES:-}" == yes ]]; then
    export CLASSDESK_MANAGED_ROLE_POLICY_FILE="$tmp/app-role-policy.json"
    cat > "$CLASSDESK_MANAGED_ROLE_POLICY_FILE" <<'JSON'
{"version":1,"grants":[
  {"app":"equipment_booking","module":"Equipment Booking","role":"Equipment Booking Clerk"},
  {"app":"equipment_booking","module":"Equipment Booking","role":"Equipment Booking Reviewer"}
]}
JSON
    bad_grant() {
        if "$loom_cli" local-account add-app rejected@example.test "$1" "$2" < "$tmp/clerk" > "$tmp/denied.log" 2>&1; then
            echo "Unexpected app role acceptance" >&2; return 1
        fi
        grep -q 'Role is not approved for that installed app' "$tmp/denied.log"
    }
    bad_grant classdesk_helpdesk "Equipment Booking Clerk"
    bad_grant equipment_booking "Administrator"
    bad_grant equipment_booking "Equipment Booking Unknown"
    for label in a b; do "$loom_cli" local-account add "$label@example.test" requester < "$tmp/$label"; done
    "$loom_cli" local-account add agent@example.test agent < "$tmp/agent"
    "$loom_cli" local-account add-app clerk@example.test equipment_booking "Equipment Booking Clerk" < "$tmp/clerk"
    "$loom_cli" local-account add-app reviewer@example.test equipment_booking "Equipment Booking Reviewer" < "$tmp/reviewer"
    if "$loom_cli" local-account add-app clerk@example.test equipment_booking "Equipment Booking Reviewer" < "$tmp/clerk" > "$tmp/denied.log" 2>&1; then
        echo "Unexpected duplicate managed identity acceptance" >&2; exit 1
    fi
    grep -q 'Managed identity already exists' "$tmp/denied.log"
    echo "PASS explicit scoped roles provisioned through operator CLI; wrong app, unknown, admin and duplicate refused"
else
for label in a b clerk reviewer; do "$loom_cli" local-account add "$label@example.test" requester < "$tmp/$label"; done
"$loom_cli" local-account add agent@example.test agent < "$tmp/agent"
# Test fixture only. The shipped managed CLI intentionally does not issue booking roles.
sql <<'SQL' >/dev/null
DO $test$
BEGIN
    IF (SELECT count(*) FROM role WHERE id IN ('Equipment Booking Clerk','Equipment Booking Reviewer')) <> 2 THEN
        RAISE EXCEPTION 'Missing installed Equipment Booking role fixtures';
    END IF;
    UPDATE "user" SET roles_json=jsonb_build_array(
       CASE id WHEN 'clerk@example.test' THEN 'Equipment Booking Clerk'
               ELSE 'Equipment Booking Reviewer' END)
    WHERE id IN ('clerk@example.test','reviewer@example.test') AND enabled
      AND id=email AND password_hash LIKE '$argon2id$%';
    IF NOT FOUND OR (SELECT count(*) FROM "user" WHERE
       (id='clerk@example.test' AND roles_json::jsonb='["Equipment Booking Clerk"]'::jsonb) OR
       (id='reviewer@example.test' AND roles_json::jsonb='["Equipment Booking Reviewer"]'::jsonb)) <> 2 THEN
        RAISE EXCEPTION 'Expected two managed-only fixture identities';
    END IF;
END
$test$;
SQL
fi
base="http://127.0.0.1:$loom_port"
start() {
    if [[ "${CLASSDESK_TEST_COMBINED_DESKS:-}" == yes ]]; then
        "$root/scripts/app-runtime.sh" serve-desks "$tmp/site" classdesk_helpdesk "$upstream" "$loom_cli" equipment_booking >"$tmp/server.log" 2>&1 &
    else
        "$root/scripts/app-runtime.sh" serve "$tmp/site" classdesk_helpdesk "$upstream" "$loom_cli" >"$tmp/server.log" 2>&1 &
    fi
    loom_pid=$!
    for _ in {1..100}; do
        if curl --noproxy '*' -fs --max-time 1 "$base/api/health" >/dev/null; then return; fi
        if ! kill -0 "$loom_pid" 2>/dev/null; then break; fi
        sleep .2
    done
    tail -30 "$tmp/server.log" >&2
    return 1
}
stop() { kill "$loom_pid"; wait "$loom_pid" 2>/dev/null || true; loom_pid=''; }
snapshot() {
    (cd "$tmp/site/apps/equipment_booking" && find . -type f -print0 | sort -z | xargs -0 sha256sum)
    sql <<'SQL'
SELECT 'equipment_booking_request'::regclass::oid;
SELECT jsonb_build_array(name,module,meta) FROM "__doctype" WHERE name='Equipment Booking Request';
SELECT coalesce(jsonb_agg(to_jsonb(c) ORDER BY c.ordinal_position),'[]') FROM information_schema.columns c
  WHERE table_schema='public' AND table_name='equipment_booking_request';
SELECT coalesce(jsonb_agg(jsonb_build_array(conname,pg_get_constraintdef(oid)) ORDER BY conname),'[]')
  FROM pg_constraint WHERE conrelid='equipment_booking_request'::regclass;
SELECT coalesce(jsonb_agg(jsonb_build_array(indexname,indexdef) ORDER BY indexname),'[]')
  FROM pg_indexes WHERE schemaname='public' AND tablename='equipment_booking_request';
SELECT jsonb_agg(to_jsonb(r) ORDER BY id) FROM equipment_booking_request r;
SELECT jsonb_agg(to_jsonb(r) ORDER BY id) FROM role r
  WHERE id IN ('Equipment Booking Clerk','Equipment Booking Reviewer');
SELECT jsonb_agg(jsonb_build_array(id,enabled,roles_json) ORDER BY id)
  FROM "user" WHERE id IN ('clerk@example.test','reviewer@example.test');
SQL
}
refuses_start() {
    local rc=0
    timeout 6s "$root/scripts/app-runtime.sh" serve "$tmp/site" classdesk_helpdesk "$upstream" "$loom_cli" >"$tmp/refusal.log" 2>&1 || rc=$?
    [[ "$rc" -ne 0 && "$rc" -ne 124 ]]
    grep -q 'Unsupported managed account storage' "$tmp/refusal.log"
    ! curl --noproxy '*' -fs --max-time 1 "$base/api/health" >/dev/null 2>&1
}
if [[ "${CLASSDESK_TEST_OPERATOR_ROLES:-}" == yes ]]; then
    saved_role_policy="$CLASSDESK_MANAGED_ROLE_POLICY_FILE"
    unset CLASSDESK_MANAGED_ROLE_POLICY_FILE
    refuses_start
    export CLASSDESK_MANAGED_ROLE_POLICY_FILE="$saved_role_policy"
    chmod 644 "$saved_role_policy"
    rc=0
    timeout 6s "$root/scripts/app-runtime.sh" serve "$tmp/site" classdesk_helpdesk "$upstream" "$loom_cli" >"$tmp/refusal.log" 2>&1 || rc=$?
    [[ "$rc" -ne 0 && "$rc" -ne 124 ]]
    grep -q 'Invalid managed app role policy' "$tmp/refusal.log"
    chmod 600 "$saved_role_policy"
    echo "PASS scoped accounts require private configured policy at startup"
else
refuses_start
echo "PASS default managed profile refuses Equipment Booking identities without test opt-in"
export CLASSDESK_MANAGED_BOOKING_FIXTURE=yes
# An identically populated loopback DB with the wrong name is still rejected.
"$pgbin/createdb" -h 127.0.0.1 -p "$pg_port" -U classdesk_demo \
    --template=classdesk_demo_fresh classdesk_demo
DATABASE_URL="${DATABASE_URL%/*}/classdesk_demo" refuses_start
echo "PASS fixture flag does not enable roles on another database"
sql -c "UPDATE \"user\" SET roles_json='[\"Equipment Booking Reviewer\"]' WHERE id='clerk@example.test'" >/dev/null
refuses_start
echo "PASS fixture profile refuses an account mapped to the other booking role"
sql -c "UPDATE \"user\" SET roles_json='[\"Equipment Booking Clerk\"]' WHERE id='clerk@example.test'" >/dev/null
fi
browser_both() {
    if [[ "${CLASSDESK_TEST_COMBINED_BROWSER:-}" == yes ]]; then
        [[ "${CLASSDESK_TEST_COMBINED_DESKS:-}" == yes ]] || return 2
        python3 "$root/tests/browser_two_apps.py" "$base" "$tmp" "$1"
    fi
}
start
python3 "$root/tests/two_apps_http.py" "$base" v1 "$tmp"
browser_both v1
stop
snapshot > "$tmp/before"
ticket_oid="$(sql -c "SELECT 'class_desk_help_desk_ticket'::regclass::oid")"
ticket_count="$(sql -c 'SELECT count(*) FROM class_desk_help_desk_ticket')"
python3 "$root/scripts/upgrade-helpdesk.py" "$bridge" "$tmp/site"
runtime migrate
[[ "$(sql -c "SELECT 'class_desk_help_desk_ticket'::regclass::oid")" == "$ticket_oid" ]]
[[ "$(sql -c "SELECT count(*) FROM class_desk_help_desk_ticket WHERE category IS NULL")" == "$ticket_count" ]]
start
snapshot > "$tmp/after"
cmp "$tmp/before" "$tmp/after"
echo "PASS unchanged Equipment Booking source/version, table identity, columns, constraints, indexes, exact rows and roles"
python3 "$root/tests/two_apps_http.py" "$base" v2 "$tmp"
browser_both v2
stop
start
python3 "$root/tests/two_apps_http.py" "$base" restart "$tmp"
browser_both restart
stop
if [[ "${CLASSDESK_TEST_OPERATOR_ROLES:-}" == yes ]]; then
    echo "PASS same-install native composition; operator-provisioned roles without fixture bypass"
elif [[ "${CLASSDESK_TEST_COMBINED_DESKS:-}" == yes ]]; then
    echo "PASS two served desk asset trees and same-install native composition; fixture-only Booking roles"
else
    echo "PASS managed same-install native composition; single Help Desk browser frontend only"
fi
