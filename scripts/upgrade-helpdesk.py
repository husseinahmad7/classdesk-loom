"""Replace only known v1 generated files with the corresponding v2 files."""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

if len(sys.argv) != 3:
    sys.exit("Usage: upgrade-helpdesk.py BRIDGE_BINARY V1_PROJECT")
binary, project = map(lambda p: Path(p).resolve(strict=True), sys.argv[1:])
app = Path("apps/classdesk_helpdesk")
active = project / app

# Do not overwrite customized source, follow symlinks, or guess a schema version.
with tempfile.TemporaryDirectory(prefix=".helpdesk-upgrade-", dir=project) as scratch:
    scratch = Path(scratch)
    for version in ("v1", "v2"):
        subprocess.run([binary, "app", "helpdesk", version, scratch / version], check=True)
    baseline, target = (scratch / version / app for version in ("v1", "v2"))
    paths = {p.relative_to(baseline) for p in baseline.rglob("*") if p.is_file()}
    if any(p.is_symlink() for p in (project / "apps", active, *active.rglob("*"))):
        sys.exit("The active source must not contain symbolic links; no files changed.")
    actual = {p.relative_to(active) for p in active.rglob("*") if p.is_file()}
    if actual != paths or any((active / p).read_bytes() != (baseline / p).read_bytes() for p in paths):
        sys.exit("Source isn't an unchanged generated v1 app; no files changed.")
    expected_changes = {
        Path("api/my_tickets.rhai"), Path("desk/config.json"),
        Path("doctypes/classdesk_help_desk_ticket.json"), Path("loom_app.toml"),
    }
    changes = {p for p in paths if (target / p).read_bytes() != (baseline / p).read_bytes()}
    if changes != expected_changes:
        sys.exit("Unexpected generated file changes; no files changed.")
    for path in sorted(changes):
        os.replace(target / path, active / path)

print("Staged the v2 source. The database was not touched; run app-runtime.sh migrate before restarting.")
