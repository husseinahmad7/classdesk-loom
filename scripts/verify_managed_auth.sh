#!/usr/bin/env bash
# Build and exercise one exact patched Loom binary in a fresh absolute target.
set -euo pipefail
umask 077
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
[[ $# == 1 && "$1" == /* && ! -e "$1" && ! -L "$1" ]] || {
    echo "Usage: $0 NEW_ABSOLUTE_WORK_DIRECTORY" >&2; exit 2;
}
[[ "$(id -u)" != 0 ]] || { echo "Run the proof as a regular user." >&2; exit 2; }
mkdir -- "$1"
work="$(cd "$1" && pwd -P)"
upstream="$work/upstream"
target="$work/cargo-target"
[[ ! -e "$target" ]] || { echo "Cargo target must be new." >&2; exit 2; }
pin=08d59c2af7a20b5c3bd80c33650f75b92a6face3
export RUSTUP_TOOLCHAIN=1.94.0
[[ "$(rustc --version)" == 'rustc 1.94.0 '* ]] || { echo "Install Rust 1.94.0 first." >&2; exit 2; }
export PGBIN="${PGBIN:-$(pg_config --bindir)}"
[[ "$PGBIN" == /* && "$("$PGBIN/postgres" --version)" =~ ^postgres\ \(PostgreSQL\)\ 17\.12(\ |$) ]] || {
    echo "PGBIN must name the absolute PostgreSQL 17.12 bin directory." >&2; exit 2;
}
git clone --quiet --no-checkout https://github.com/shridarpatil/loom.git "$upstream"
git -C "$upstream" checkout --quiet --detach "$pin"
for patch in disable-realtime closed-local-auth managed-local-auth reference-handoff; do
    git -C "$upstream" apply --check "$root/runtime-patches/$patch.patch"
    git -C "$upstream" apply "$root/runtime-patches/$patch.patch"
done
# The build's JSON, not Cargo's default target location, identifies the artifact.
(
    cd "$upstream"
    cargo build --locked --target-dir "$target" --bin loom_cli --message-format=json-render-diagnostics
) >"$work/cargo-artifacts.jsonl"
loom_cli="$(python3 - "$work/cargo-artifacts.jsonl" "$target" <<'PY'
import json
from pathlib import Path
import sys

events = (json.loads(line) for line in Path(sys.argv[1]).read_text().splitlines())
matches = [row for row in events if row.get("reason") == "compiler-artifact"
           and row["target"]["name"] == "loom_cli" and row["target"]["kind"] == ["bin"]
           and row.get("executable")]
target = Path(sys.argv[2]).resolve(strict=True)
if len(matches) != 1 or matches[0]["fresh"]:
    sys.exit("Expected exactly one newly compiled Loom CLI artifact")
path = Path(matches[0]["executable"]).resolve(strict=True)
if not path.is_relative_to(target):
    sys.exit("Cargo reported the Loom CLI outside the requested target")
print(path)
PY
)"
before="$(sha256sum "$loom_cli" | cut -d' ' -f1)"
printf 'Loom commit: %s\nCargo executable: %s\nCLI sha256 before proof: %s\n' "$pin" "$loom_cli" "$before"
CLASSDESK_VERIFY_REFERENCE=yes "$root/scripts/e2e_managed_auth.sh" "$upstream" "$loom_cli"
"$root/scripts/e2e_two_apps.sh" "$upstream" "$loom_cli"
if [[ "${CLASSDESK_VERIFY_OPERATOR_BROWSER:-}" == yes ]]; then
    (
        cd "$upstream"
        CARGO_PROFILE_TEST_DEBUG=0 cargo test --locked --target-dir "$target"             -p loom_core --lib managed_roles::tests
    )
    PYTHONDONTWRITEBYTECODE=1 python3 "$root/tests/test_stage_desks.py"
    CLASSDESK_TEST_OPERATOR_ROLES=yes CLASSDESK_TEST_COMBINED_DESKS=yes CLASSDESK_TEST_COMBINED_BROWSER=yes         "$root/scripts/e2e_two_apps.sh" "$upstream" "$loom_cli"
fi
[[ "$(sha256sum "$loom_cli" | cut -d' ' -f1)" == "$before" ]]
echo "PASS the newly built absolute CLI artifact completed the proof unchanged"
