#!/usr/bin/env bash
# Run against a new, disposable loopback database only.
set -euo pipefail
if [[ $# -lt 5 ]] || { [[ "$1" != serve-desks ]] && [[ $# != 5 || ( "$1" != install && "$1" != serve && "$1" != migrate ) ]]; }; then
    echo "Usage: $0 install|serve|migrate PROJECT APP_SLUG LOOM_CHECKOUT ABSOLUTE_LOOM_CLI" >&2
    echo "       $0 serve-desks PROJECT PRIMARY_APP LOOM_CHECKOUT ABSOLUTE_LOOM_CLI [OTHER_APP ...]" >&2
    exit 2
fi
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
mode="$1"; project="$(cd "$2" && pwd)"; slug="$3"; upstream="$(cd "$4" && pwd)"; cli="$5"
pin=08d59c2af7a20b5c3bd80c33650f75b92a6face3
[[ "$slug" =~ ^[a-z][a-z0-9_]{0,23}$ && -f "$project/apps/$slug/loom_app.toml" ]] || { echo "Missing generated app" >&2; exit 2; }
[[ "$cli" == /* && -x "$cli" && "$(git -C "$upstream" rev-parse HEAD)" == "$pin" ]] || { echo "Use the documented pinned Loom checkout and absolute CLI path" >&2; exit 2; }
[[ ${CLASSDESK_LOCAL_DEMO:-} == yes && "${DATABASE_URL:-}" =~ ^postgres(ql)?://[^@/?]+@127\.0\.0\.1:[0-9]+/classdesk_demo(_fresh)?$ ]] || {
    echo "Set CLASSDESK_LOCAL_DEMO=yes and provide a disposable loopback classdesk_demo or classdesk_demo_fresh PostgreSQL URL via DATABASE_URL." >&2
    exit 2
}
# The scaffold marker identifies a version-1 metadata desk. Treat an unexpected
# symlink as present too; failure to resolve it must not weaken the auth gate.
metadata_desk() {
    local config="$project/apps/$1/.classdesk-managed-metadata"
    [[ -e "$config" || -L "$config" ]]
}
# Loom loads all installed app APIs from apps/, not only the displayed desk.
# An operator cannot select a different homepage to open a metadata site.
if [[ "${CLASSDESK_LOCAL_AUTH:-}" != managed ]]; then
    for app in "$project"/apps/*; do
        [[ -d "$app" ]] || continue
        desk="${app##*/}"
        if [[ "$desk" == course_enrolment ]] || metadata_desk "$desk"; then
            echo "Metadata desks require managed local auth; public signup is not supported." >&2
            exit 2
        fi
    done
fi
case "${CLASSDESK_LOCAL_AUTH:-}" in
    '') ;;
    closed|managed)
        if [[ "$CLASSDESK_LOCAL_AUTH" == managed ]]; then
            { [[ "$slug" == classdesk_helpdesk || "$slug" == course_enrolment ]] || metadata_desk "$slug"; } &&
                git -C "$upstream" apply --reverse --check "$root/runtime-patches/managed-local-auth.patch" 2>/dev/null &&
                "$cli" local-account rotate-password --help >/dev/null || {
                    echo "Managed auth needs the documented patched managed runtime for Help Desk or a metadata desk." >&2; exit 2;
                }
        else
            auth_patch="$root/runtime-patches/closed-local-auth.patch"
            git -C "$upstream" apply --reverse --check "$auth_patch" 2>/dev/null &&
                LC_ALL=C grep -aq -- CLASSDESK_ADMIN_VERIFIER_FILE "$cli" || {
                    echo "Closed local auth needs the documented patched checkout and binary." >&2; exit 2;
                }
        fi
        verifier="${CLASSDESK_ADMIN_VERIFIER_FILE:-}"
        [[ -f "$verifier" && ! -L "$verifier" &&
           "$(stat -c '%a:%u' -- "$verifier")" == "600:$(id -u)" ]] || {
            echo "Closed local auth needs an owner-only (0600) administrator verifier file." >&2; exit 2;
        }
        CLASSDESK_ADMIN_VERIFIER_FILE="$(realpath -- "$verifier")"
        export CLASSDESK_LOCAL_AUTH CLASSDESK_ADMIN_VERIFIER_FILE
        ;;
    *) echo "Unknown CLASSDESK_LOCAL_AUTH profile; use closed, managed or leave it unset." >&2; exit 2 ;;
esac
if [[ -n "${CLASSDESK_HANDOFF_REFERENCE:-}" ]]; then
    reference_patch="$root/runtime-patches/reference-handoff.patch"
    [[ "$mode" == serve && "$slug" == classdesk_helpdesk &&
       "${CLASSDESK_LOCAL_AUTH:-}" == managed && "$CLASSDESK_HANDOFF_REFERENCE" == 1 ]] &&
        git -C "$upstream" apply --reverse --check "$reference_patch" 2>/dev/null &&
        LC_ALL=C grep -aq -- CLASSDESK_HANDOFF_REFERENCE "$cli" || {
            echo "The reference handoff needs the patched managed loopback Help Desk runtime." >&2; exit 2;
        }
fi
cd "$project"
if [[ ! -e core_doctypes && ! -L core_doctypes ]]; then
    ln -s "$upstream/core_doctypes" core_doctypes
fi
[[ -L core_doctypes && "$(readlink core_doctypes)" == "$upstream/core_doctypes" ]] || { echo "Unexpected core_doctypes path" >&2; exit 2; }
if [[ "$slug" == classdesk_helpdesk || "${CLASSDESK_LOCAL_AUTH:-}" == managed ]]; then
    patch="$root/runtime-patches/disable-realtime.patch"
    git -C "$upstream" apply --reverse --check "$patch" 2>/dev/null || {
        echo "This desk needs Loom built with the documented opt-in realtime patch." >&2; exit 2;
    }
    LC_ALL=C grep -aq -- CLASSDESK_DISABLE_REALTIME "$cli" || {
        echo "This binary is not from the patched Loom build. Use a separate Cargo target for it." >&2; exit 2;
    }
    export CLASSDESK_DISABLE_REALTIME=1
fi
if [[ "$mode" == install ]]; then
    exec "$cli" install-app "$slug"
fi
if [[ "$mode" == migrate ]]; then
    exec "$cli" migrate --apps-dir "$project/apps"
fi
port="${CLASSDESK_PORT:-8000}"
[[ "$port" =~ ^[1-9][0-9]{0,4}$ ]] || { echo "Invalid port" >&2; exit 2; }
if [[ "$mode" == serve-desks ]]; then
    shift 5
    scratch="$(mktemp -d)"
    pid=''
    cleanup() {
        if [[ -n "$pid" ]]; then kill "$pid" 2>/dev/null || true; wait "$pid" 2>/dev/null || true; fi
        rm -rf -- "$scratch"
    }
    trap cleanup EXIT
    trap 'exit 130' INT
    trap 'exit 143' TERM
    python3 "$root/scripts/stage-desks.py" "$project" "$scratch/frontend" "$slug" "$@"
    "$cli" serve --host 127.0.0.1 --port "$port" --apps-dir "$project/apps" --frontend-dir "$scratch/frontend" &
    pid=$!
    wait "$pid"
    exit
fi
exec "$cli" serve --host 127.0.0.1 --port "$port" --apps-dir "$project/apps" --frontend-dir "$project/apps/$slug/desk"
