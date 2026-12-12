"""Stage the one reviewed generated Course Enrolment upgrade; no database writes."""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

if len(sys.argv) != 3:
    sys.exit("Usage: upgrade-enrolment.py BRIDGE_BINARY DISPOSABLE_V1_PROJECT")
bridge, project = map(lambda p: Path(p).resolve(strict=True), sys.argv[1:])
fixture = Path(__file__).resolve().parents[1] / "fixtures"
app = Path("apps/course_enrolment")
active = project / app
expected = {"desk/config.json", "doctypes/course_enrolment_application.json",
            "doctypes/course_enrolment_application.rhai", "loom_app.toml"}


def read_app(tree):
    if not tree.is_dir() or tree.is_symlink():
        sys.exit("Expected a regular generated application directory; no source changed.")
    files = {}
    for path in tree.rglob("*"):
        if path.is_symlink() or (not path.is_file() and not path.is_dir()):
            sys.exit("Unexpected file type; no source changed.")
        if path.is_file():
            files[path.relative_to(tree).as_posix()] = path.read_bytes()
    return files


with tempfile.TemporaryDirectory(prefix=".enrolment-upgrade-", dir=project) as work:
    work = Path(work)
    for version, spec in (("v1", "course-enrolment-app.json"), ("v2", "course-enrolment-app-v2.json")):
        subprocess.run([bridge, "app", "from-spec", fixture / spec, work / version], check=True)
    v1, v2 = (work / version / app for version in ("v1", "v2"))
    old, new = read_app(v1), read_app(v2)
    if (project / "apps").is_symlink():
        sys.exit("Course Enrolment source isn't the unchanged generated v1; no source changed.")
    # Prior preview checkouts generated the exact same v1 files without this marker.
    legacy_old = {key: value for key, value in old.items() if key != ".classdesk-managed-metadata"}
    if read_app(active) not in (old, legacy_old):
        sys.exit("Course Enrolment source isn't the unchanged generated v1; no source changed.")
    if old.keys() != new.keys() or {name for name in old if old[name] != new[name]} != expected:
        sys.exit("Unexpected generated source changes; no source changed.")
    # A separate copy of the original tree stays outside apps/ until staging succeeds.
    # This helper is for a stopped disposable proof site, not a deployment transaction.
    rollback = project / ".course-enrolment-v1"
    if rollback.exists() or rollback.is_symlink():
        sys.exit("An earlier source backup exists; no source changed.")
    os.rename(active, rollback)
    try:
        os.rename(v2, active)
    except OSError:
        os.rename(rollback, active)
        raise

print("Staged Course Enrolment v2. The database is unchanged until the native migration.")
