#!/usr/bin/env bash
# Start an isolated local cluster and run the actual generated schemas.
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

mkdir -p "$tmp/apps/school/doctypes"
cargo build --locked --manifest-path "$root/Cargo.toml" --target-dir "$tmp/build"
converter="$tmp/build/debug/classdesk-loom-bridge"
for fixture in registration private-notes; do
    "$converter" convert --accept-demo-mappings "$root/fixtures/$fixture.json" \
        "$tmp/apps/school/doctypes/$fixture.json"
done
cd "$upstream"
DATABASE_URL="postgresql://classdesk_demo:$PGPASSWORD@127.0.0.1:$pg_port/classdesk_demo" \
    "$loom_cli" serve --host 127.0.0.1 --port "$loom_port" --apps-dir "$tmp/apps" > "$tmp/loom.log" 2>&1 &
loom_pid=$!
base="http://127.0.0.1:$loom_port"
for _ in {1..50}; do
    if curl --noproxy '*' -fs --max-time 1 "$base/api/health" >/dev/null; then break; fi
    if ! kill -0 "$loom_pid" 2>/dev/null; then break; fi
    sleep .2
done
python3 "$root/tests/smoke_loom.py" "$base" || { tail -50 "$tmp/loom.log" >&2; exit 1; }
