#!/usr/bin/env bash
# Test opt-in local auth on disposable Loom/PostgreSQL.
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
"$tmp/build/debug/classdesk-loom-bridge" app new local_auth "$tmp/auth"
unset CLASSDESK_LOCAL_AUTH CLASSDESK_ADMIN_VERIFIER_FILE
export CLASSDESK_LOCAL_DEMO=yes CLASSDESK_PORT="$loom_port"
export DATABASE_URL="postgresql://classdesk_demo:$PGPASSWORD@127.0.0.1:$pg_port/classdesk_demo"
base="http://127.0.0.1:$loom_port"
runtime() { "$root/scripts/app-runtime.sh" "$1" "$tmp/auth" local_auth "$upstream" "$loom_cli"; }
start() {
    "$root/scripts/app-runtime.sh" serve "$tmp/auth" local_auth "$upstream" "$loom_cli" >"$tmp/server.log" 2>&1 &
    loom_pid=$!
    for _ in {1..80}; do
        if curl --noproxy '*' -fs --max-time 1 "$base/api/health" >/dev/null; then return; fi
        if ! kill -0 "$loom_pid" 2>/dev/null; then break; fi
        sleep .2
    done
    tail -25 "$tmp/server.log" >&2
    return 1
}
stop() {
    kill "$loom_pid"
    wait "$loom_pid" 2>/dev/null || true
    loom_pid=''
}
refuses() {
    local reason="$1"
    if timeout 10s "$root/scripts/app-runtime.sh" serve "$tmp/auth" local_auth "$upstream" "$loom_cli" >"$tmp/refusal.log" 2>&1; then
        echo "Startup unexpectedly succeeded" >&2
        exit 1
    fi
    grep -qF "$reason" "$tmp/refusal.log" || { tail -25 "$tmp/refusal.log" >&2; exit 1; }
    ! curl --noproxy '*' -fs --max-time 1 "$base/api/health" >/dev/null 2>&1
}

runtime install
start
python3 "$root/tests/local_auth_http.py" "$base" demo "$tmp/unused"
stop

export CLASSDESK_LOCAL_AUTH=closed
refuses 'owner-only (0600)'
python3 - "$tmp" <<'PYSECRET'
import hashlib, os, secrets, sys
from pathlib import Path
root = Path(sys.argv[1])
password = secrets.token_urlsafe(32)
for name, plaintext in (("secret", password), ("valid-verifier", password), ("default-verifier", "admin"), ("wrong-verifier", secrets.token_urlsafe(32))):
    value = plaintext if name == "secret" else hashlib.sha256(("loom_salt_"+plaintext).encode("ascii")).hexdigest()+chr(10)
    fd = os.open(root / name, os.O_WRONLY|os.O_CREAT|os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="ascii") as file:
        file.write(value)
PYSECRET
export CLASSDESK_ADMIN_VERIFIER_FILE="$tmp/valid-verifier"
refuses 'Existing legacy administrator does not match'
"$pgbin/createdb" -h 127.0.0.1 -p "$pg_port" -U classdesk_demo classdesk_demo_fresh
export DATABASE_URL="postgresql://classdesk_demo:$PGPASSWORD@127.0.0.1:$pg_port/classdesk_demo_fresh"
chmod 644 "$tmp/valid-verifier"
refuses 'owner-only (0600)'
chmod 600 "$tmp/valid-verifier"
ln -s "$tmp/valid-verifier" "$tmp/verifier-symlink"
export CLASSDESK_ADMIN_VERIFIER_FILE="$tmp/verifier-symlink"
refuses 'owner-only (0600)'
export CLASSDESK_ADMIN_VERIFIER_FILE="$tmp/default-verifier"
refuses 'private non-demo admin verifier'
printf 'not-a-verifier\n' > "$tmp/malformed"
chmod 600 "$tmp/malformed"
export CLASSDESK_ADMIN_VERIFIER_FILE="$tmp/malformed"
refuses 'private non-demo admin verifier'
export CLASSDESK_ADMIN_VERIFIER_FILE="$tmp/valid-verifier"
runtime install
start
python3 "$root/tests/local_auth_http.py" "$base" closed "$tmp/secret"
stop
export CLASSDESK_ADMIN_VERIFIER_FILE="$tmp/wrong-verifier"
refuses 'Existing legacy administrator does not match'
export CLASSDESK_ADMIN_VERIFIER_FILE="$tmp/valid-verifier"
start
python3 "$root/tests/local_auth_http.py" "$base" closed "$tmp/secret"
stop
# A disagreement in either of the auth stores must block startup. Modify
# just the disposable test copy after finishing all auth/restart checks.
"$pgbin/psql" -h 127.0.0.1 -p "$pg_port" -U classdesk_demo -d classdesk_demo_fresh -v ON_ERROR_STOP=1 \
    -c "UPDATE \"user\" SET password_hash='synthetic-mismatch' WHERE id='Administrator'" >/dev/null
refuses 'Existing DocType administrator does not match'
echo "PASS fail-closed startup controls, both auth stores and unchanged credential across restart"
