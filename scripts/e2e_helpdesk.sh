#!/usr/bin/env bash
# Run the ClassDesk Help Desk v1→v2 upgrade and a fresh v2 control.
set -euo pipefail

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
"$pgbin/createdb" -h 127.0.0.1 -p "$pg_port" -U classdesk_demo classdesk_demo



cargo build --locked --manifest-path "$root/Cargo.toml" --target-dir "$tmp/build"
bridge="$tmp/build/debug/classdesk-loom-bridge"
"$bridge" app helpdesk v1 "$tmp/helpdesk"
"$bridge" app helpdesk v2 "$tmp/fresh"
export CLASSDESK_LOCAL_DEMO=yes CLASSDESK_PORT="$loom_port"
export DATABASE_URL="postgresql://classdesk_demo:$PGPASSWORD@127.0.0.1:$pg_port/classdesk_demo"
base="http://127.0.0.1:$loom_port"
runtime() { "$root/scripts/app-runtime.sh" "$1" "$2" classdesk_helpdesk "$upstream" "$loom_cli"; }
start_loom() {
    "$root/scripts/app-runtime.sh" serve "$1" classdesk_helpdesk "$upstream" "$loom_cli" >>"$tmp/loom.log" 2>&1 &
    loom_pid=$!
    for _ in {1..80}; do
        if curl --noproxy '*' -fs --max-time 1 "$base/api/health" >/dev/null; then return; fi
        if ! kill -0 "$loom_pid" 2>/dev/null; then break; fi
        sleep .2
    done
    tail -40 "$tmp/loom.log" >&2
    return 1
}
stop_loom() {
    # Reap the wrapper AND the runtime; call the script directly in start_loom below.
    kill "$loom_pid"
    wait "$loom_pid" 2>/dev/null || true
    loom_pid=''
}
test_phase() {
    python3 "$root/tests/helpdesk_http.py" "$base" "$1" "${2:-$tmp/test-state}" || { tail -45 "$tmp/loom.log" >&2; exit 1; }
}
schema_sql() {
    "$pgbin/psql" -h 127.0.0.1 -p "$pg_port" -U classdesk_demo -d "$1" -v ON_ERROR_STOP=1 -Atc "$2"
}
inspect_sql="SELECT column_name || ':' || data_type || ':' || is_nullable FROM information_schema.columns WHERE table_schema='public' AND table_name='class_desk_help_desk_ticket' ORDER BY column_name"
identity_sql="SELECT 'class_desk_help_desk_ticket'::regclass::oid"
runtime install "$tmp/helpdesk"
start_loom "$tmp/helpdesk"
test_phase v1
stop_loom
row_v1="$(schema_sql classdesk_demo "SELECT count(*) FROM class_desk_help_desk_ticket")"
oid_v1="$(schema_sql classdesk_demo "$identity_sql")"
schema_v1="$(schema_sql classdesk_demo "$inspect_sql")"
[[ "$row_v1" == 2 && "$schema_v1" != *category:* ]]

python3 "$root/scripts/upgrade-helpdesk.py" "$bridge" "$tmp/helpdesk"
runtime migrate "$tmp/helpdesk"
[[ "$(schema_sql classdesk_demo "$identity_sql")" == "$oid_v1" ]]
[[ "$(schema_sql classdesk_demo "SELECT count(*) FROM class_desk_help_desk_ticket WHERE category IS NULL")" == 2 ]]
schema_v2="$(schema_sql classdesk_demo "$inspect_sql")"
[[ "$schema_v2" == *category:character\ varying:YES* ]]
start_loom "$tmp/helpdesk"
test_phase upgraded
if [[ "${CLASSDESK_BROWSER_TEST:-}" == yes ]]; then
    python3 "$root/tests/browser_helpdesk.py" "$base" "$tmp/test-state" upgraded
fi
stop_loom

"$pgbin/createdb" -h 127.0.0.1 -p "$pg_port" -U classdesk_demo classdesk_demo_fresh
export DATABASE_URL="postgresql://classdesk_demo:$PGPASSWORD@127.0.0.1:$pg_port/classdesk_demo_fresh"
runtime install "$tmp/fresh"
[[ "$(schema_sql classdesk_demo_fresh "$inspect_sql")" == "$schema_v2" ]]
start_loom "$tmp/fresh"
test_phase fresh "$tmp/test-state-fresh"
if [[ "${CLASSDESK_BROWSER_TEST:-}" == yes ]]; then
    python3 "$root/tests/browser_helpdesk.py" "$base" "$tmp/test-state-fresh" fresh
fi
echo "PASS same upgraded table OID; fresh and upgraded v2 column contracts match"
