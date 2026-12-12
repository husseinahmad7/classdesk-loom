#!/usr/bin/env bash
# Run the same synthetic, loopback preview check as GitHub Actions.
set -euo pipefail
umask 077
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if [[ $# != 1 || "$1" != /* || -e "$1" || -L "$1" ]]; then
    printf 'Usage: %s NEW_ABSOLUTE_WORK_DIRECTORY\n' "$0" >&2
    exit 2
fi
if [[ "$(id -u)" == 0 ]]; then
    echo "Run as a regular Linux user, not root." >&2
    exit 2
fi

# The proof creates its own loopback database and fictional accounts.
unset DATABASE_URL PGPASSWORD PGSERVICE PGSERVICEFILE PGOPTIONS
unset CLASSDESK_LOCAL_AUTH CLASSDESK_ADMIN_VERIFIER_FILE
unset CLASSDESK_MANAGED_ROLE_POLICY_FILE CLASSDESK_MANAGED_BOOKING_FIXTURE
unset CLASSDESK_HANDOFF_REFERENCE
export RUSTUP_TOOLCHAIN=1.94.0
export CARGO_PROFILE_DEV_DEBUG=0
export CLASSDESK_VERIFY_OPERATOR_BROWSER=yes CLASSDESK_BROWSER_TEST=yes
export CLASSDESK_ENROLMENT_RESTORE_TEST=yes CLASSDESK_ENROLMENT_RECEIPT_TEST=yes

"$root/scripts/verify_managed_auth.sh" "$1"
upstream="$1/upstream"
loom_cli="$1/cargo-target/debug/loom_cli"
"$root/scripts/e2e_app.sh" "$upstream" "$loom_cli" --course-enrolment
"$root/scripts/e2e_app.sh" "$upstream" "$loom_cli" --library-card
"$root/scripts/e2e_enrolment_upgrade.sh" "$upstream" "$loom_cli"
echo "PASS ClassDesk Loom preview: Booking, Enrolment, isolated upgrade and recovery"
