#!/usr/bin/env bash
# Test managed Argon2id credentials against disposable Loom/PostgreSQL.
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
"$tmp/build/debug/classdesk-loom-bridge" app helpdesk v2 "$tmp/auth"
export CLASSDESK_LOCAL_AUTH=managed CLASSDESK_LOCAL_DEMO=yes CLASSDESK_PORT="$loom_port"
export DATABASE_URL="postgresql://classdesk_demo:$PGPASSWORD@127.0.0.1:$pg_port/classdesk_demo"
export CLASSDESK_ADMIN_VERIFIER_FILE="$tmp/admin.phc"
python3 - "$tmp" <<'PYSECRET'
import os, secrets, sys
from pathlib import Path
for name in ("admin", "a", "a-new", "b", "agent"):
    fd=os.open(Path(sys.argv[1])/name, os.O_WRONLY|os.O_CREAT|os.O_EXCL, 0o600)
    with os.fdopen(fd,"w") as f: f.write(secrets.token_urlsafe(32))
PYSECRET
"$loom_cli" local-account verifier "$CLASSDESK_ADMIN_VERIFIER_FILE" < "$tmp/admin"
runtime() { "$root/scripts/app-runtime.sh" "$1" "$tmp/auth" classdesk_helpdesk "$upstream" "$loom_cli"; }
runtime install
for name in a b; do "$loom_cli" local-account add "$name@example.test" requester < "$tmp/$name"; done
"$loom_cli" local-account add agent@example.test agent < "$tmp/agent"
if "$loom_cli" local-account add a@example.test agent < "$tmp/agent"; then exit 1; fi
if "$loom_cli" local-account add other@example.test administrator < "$tmp/a"; then exit 1; fi
base="http://127.0.0.1:$loom_port"
start() {
    "$root/scripts/app-runtime.sh" serve "$tmp/auth" classdesk_helpdesk "$upstream" "$loom_cli" >"$tmp/server.log" 2>&1 &
    loom_pid=$!
    for _ in {1..80}; do
        if curl --noproxy '*' -fs --max-time 1 "$base/api/health" >/dev/null; then return; fi
        if ! kill -0 "$loom_pid" 2>/dev/null; then break; fi
        sleep .2
    done
    tail -20 "$tmp/server.log" >&2
    return 1
}
stop() { kill "$loom_pid"; wait "$loom_pid" 2>/dev/null || true; loom_pid=''; }
unset CLASSDESK_HANDOFF_REFERENCE
start
if [[ "${CLASSDESK_VERIFY_REFERENCE:-}" == yes ]]; then
    python3 "$root/tests/reference_handoff.py" "$base" "$tmp" off
fi
python3 "$root/tests/managed_auth_http.py" "$base" create "$tmp" "$loom_cli"
stop
start
python3 "$root/tests/managed_auth_http.py" "$base" restart "$tmp" "$loom_cli"
stop
if [[ "${CLASSDESK_VERIFY_REFERENCE:-}" == yes ]]; then
    python3 - "$tmp/auth/apps/classdesk_helpdesk/desk/config.json" <<'PYCONFIG'
import json
from pathlib import Path
import sys
config = Path(sys.argv[1])
data = json.loads(config.read_text())
assert data["handoffProvider"] is None
data["handoffProvider"] = "same-origin-v1"
config.write_text(json.dumps(data))
PYCONFIG
    export CLASSDESK_HANDOFF_REFERENCE=1
    start
    python3 "$root/tests/reference_handoff.py" "$base" "$tmp" on
    stop
    unset CLASSDESK_HANDOFF_REFERENCE
fi
result="$("$pgbin/psql" -h 127.0.0.1 -p "$pg_port" -U classdesk_demo -d classdesk_demo -At -v ON_ERROR_STOP=1 <<'SQL'
SELECT
    (SELECT count(*) FROM "__user") = 1
    AND (SELECT count(*) FROM "user") = 4
    AND (SELECT count(DISTINCT split_part(password_hash,'$',5)) FROM "user") = 4
    AND (SELECT bool_and(password_hash LIKE '$argon2id$%' AND char_length(password_hash) <= 140 AND new_password IS NULL AND id=email) FROM "user")
    AND (SELECT u.password_hash=l.password_hash AND u.enabled=l.enabled AND u.roles_json=l.roles
         FROM "user" u JOIN "__user" l ON u.email=l.email WHERE u.id='Administrator');
SQL
)"
[[ "$result" == t ]]
echo "PASS four distinct Argon2id salts, canonical managed users, matched legacy admin only"
if grep -qF '$argon2id$' "$tmp/server.log"; then
    echo "Verifier format unexpectedly appeared in the server log" >&2; exit 1
fi
"$pgbin/psql" -h 127.0.0.1 -p "$pg_port" -U classdesk_demo -d classdesk_demo -v ON_ERROR_STOP=1 \
    -c "UPDATE \"__user\" SET enabled=false WHERE email='Administrator'" >/dev/null
if timeout 10s "$root/scripts/app-runtime.sh" serve "$tmp/auth" classdesk_helpdesk "$upstream" "$loom_cli" >"$tmp/refusal.log" 2>&1; then
    echo "Mismatched legacy administrator unexpectedly started" >&2; exit 1
fi
grep -q 'Unsupported managed account storage' "$tmp/refusal.log"
! curl --noproxy '*' -fs --max-time 1 "$base/api/health" >/dev/null 2>&1
echo "PASS startup refused inconsistent legacy administrator"
