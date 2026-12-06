#!/usr/bin/env bash
# Run against a new, disposable loopback database only.
set -euo pipefail
if [[ $# != 5 || ( "$1" != install && "$1" != serve ) ]]; then
    echo "Usage: $0 install|serve PROJECT APP_SLUG LOOM_CHECKOUT ABSOLUTE_LOOM_CLI" >&2
    exit 2
fi
mode="$1"; project="$(cd "$2" && pwd)"; slug="$3"; upstream="$(cd "$4" && pwd)"; cli="$5"
pin=08d59c2af7a20b5c3bd80c33650f75b92a6face3
[[ "$slug" =~ ^[a-z][a-z0-9_]{0,23}$ && -f "$project/apps/$slug/loom_app.toml" ]] || { echo "Missing generated app" >&2; exit 2; }
[[ "$cli" == /* && -x "$cli" && "$(git -C "$upstream" rev-parse HEAD)" == "$pin" ]] || { echo "Use the documented pinned Loom checkout and absolute CLI path" >&2; exit 2; }
[[ ${CLASSDESK_LOCAL_DEMO:-} == yes && "${DATABASE_URL:-}" =~ ^postgres(ql)?://[^@/?]+@127\.0\.0\.1:[0-9]+/classdesk_demo$ ]] || {
    echo "Set CLASSDESK_LOCAL_DEMO=yes and provide a disposable loopback classdesk_demo PostgreSQL URL via DATABASE_URL." >&2
    exit 2
}
cd "$project"
if [[ ! -e core_doctypes && ! -L core_doctypes ]]; then
    ln -s "$upstream/core_doctypes" core_doctypes
fi
[[ -L core_doctypes && "$(readlink core_doctypes)" == "$upstream/core_doctypes" ]] || { echo "Unexpected core_doctypes path" >&2; exit 2; }
if [[ "$mode" == install ]]; then
    exec "$cli" install-app "$slug"
fi
port="${CLASSDESK_PORT:-8000}"
[[ "$port" =~ ^[1-9][0-9]{0,4}$ ]] || { echo "Invalid port" >&2; exit 2; }
exec "$cli" serve --host 127.0.0.1 --port "$port" --apps-dir "$project/apps" --frontend-dir "$project/apps/$slug/desk"
