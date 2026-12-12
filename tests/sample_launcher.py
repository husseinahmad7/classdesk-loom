"""Start the actual sample launcher twice; assert persistence and role separation."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import runpy
import signal
import socket
import subprocess
import sys
import tempfile
import time
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener

ROOT = Path(__file__).resolve().parents[1]
UPSTREAM, EXE = map(lambda value: str(Path(value).resolve(strict=True)), sys.argv[1:])
HTTP = build_opener(ProxyHandler({}))


@contextmanager
def run_sample(work, port):
    log = work.parent / "sample-test.log"
    env = {**os.environ, "CLASSDESK_SAMPLE_PORT": str(port)}
    base = f"http://127.0.0.1:{port}"
    with log.open("w") as out:
        proc = subprocess.Popen(
            [ROOT / "scripts/try_sample.sh", work, UPSTREAM, EXE],
            stdout=out, stderr=subprocess.STDOUT, env=env,
        )
        try:
            deadline = time.monotonic() + 180
            while proc.poll() is None and time.monotonic() < deadline:
                if "Press Ctrl+C" in log.read_text(errors="replace"):
                    break
                time.sleep(0.2)
            else:
                raise RuntimeError(log.read_text(errors="replace"))
            other = subprocess.run(
                [ROOT / "scripts/try_sample.sh", work, UPSTREAM, EXE],
                capture_output=True, check=False, env=env, timeout=10,
            )
            assert other.returncode == 2 and b"already running" in other.stderr
            for slug in ("course_enrolment", "equipment_booking"):
                url = f"{base}/desks/{slug}/index.html"
                assert url in log.read_text()
                with HTTP.open(url, timeout=2) as page:
                    assert page.status == 200 and b"app.js" in page.read()
            yield base
        finally:
            if proc.poll() is None:
                proc.send_signal(signal.SIGTERM)
                try:
                    assert proc.wait(timeout=20) == 143
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
                    raise
            assert not (work / "db/postmaster.pid").exists()
            try:
                HTTP.open(base + "/api/health", timeout=1).close()
            except URLError:
                pass
            else:
                raise AssertionError("Loom still serves after termination")


with tempfile.TemporaryDirectory(prefix="loom-sample-proof-") as tmp:
    parent = Path(tmp)
    work = parent / "sample"
    unrelated = parent / "existing"
    unrelated.mkdir(mode=0o700)
    sentinel = unrelated / "keep.txt"
    sentinel.write_text("unchanged")
    attempt = subprocess.run(
        [ROOT / "scripts/try_sample.sh", unrelated, UPSTREAM, EXE],
        capture_output=True, check=False, timeout=10,
    )
    assert attempt.returncode == 2 and sentinel.read_text() == "unchanged"
    assert list(unrelated.iterdir()) == [sentinel]

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    helper = ROOT / "tests/enrolment_upgrade_http.py"
    before = sys.argv
    try:
        # Keep HTTP proof scratch separate from the launcher workspace.
        accounts = parent / "proof-accounts"
        accounts.mkdir(mode=0o700)
        for phase in ("v1", "sample-reopen"):
            with run_sample(work, port) as base:
                for file in (work / "logins").glob("*.password"):
                    link = accounts / file.name
                    if not link.is_symlink():
                        link.symlink_to(file)
                sys.argv = [str(helper), base, phase, str(accounts)]
                runpy.run_path(str(helper), run_name="__main__")
    finally:
        sys.argv = before

print("PASS persistent loopback sample: both URLs, isolated roles, closed signup, Arabic records and decisions after reopen")
