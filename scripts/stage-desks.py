"""Build a public-assets-only frontend tree for a disposable same-origin installation."""
import os
import re
import sys
import tempfile
from pathlib import Path

PUBLIC_ASSETS = ("index.html", "config.json", "app.js", "style.css")
SLUG = re.compile(r"[a-z][a-z0-9_]{0,23}")


def build(project, output, slugs):
    if not slugs or len(slugs) != len(set(slugs)) or not all(SLUG.fullmatch(s) for s in slugs):
        raise ValueError("Provide unique generated app slugs")
    apps = project / "apps"
    desk_bytes = {}
    for slug in slugs:
        app = apps / slug
        desk = app / "desk"
        if any(p.is_symlink() or not p.is_dir() for p in (apps, app, desk)):
            raise ValueError(f"{slug} must be a regular generated app directory")
        files = [desk / n for n in PUBLIC_ASSETS]
        if not (app / "loom_app.toml").is_file() or any(p.is_symlink() or not p.is_file() for p in files):
            raise ValueError(f"{slug} is missing regular generated frontend files")
        desk_bytes[slug] = {p.name: p.read_bytes() for p in files}
    if output.exists() or output.is_symlink():
        raise ValueError("Frontend directory already exists; choose a fresh path")
    with tempfile.TemporaryDirectory(prefix=".loom-desks-", dir=output.parent) as tmp:
        staged = Path(tmp) / "frontend"
        for slug, assets in desk_bytes.items():
            dest = staged / "desks" / slug
            dest.mkdir(parents=True)
            for name, body in assets.items():
                (dest / name).write_bytes(body)
        (staged / "index.html").write_text(
            '<!doctype html><html lang="en"><meta charset="utf-8"><title>ClassDesk</title>'
            '<h1>ClassDesk apps</h1><ul>'
            + "".join(f'<li><a href="/desks/{slug}/index.html">{slug}</a></li>' for slug in slugs)
            + '</ul></html>\n', encoding="utf-8")
        os.rename(staged, output)


if __name__ == "__main__":
    if len(sys.argv) < 4:
        sys.exit("Usage: stage-desks.py PROJECT NEW_FRONTEND_DIR APP_SLUG [APP_SLUG ...]")
    try:
        build(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3:])
    except (OSError, ValueError) as e:
        sys.exit(str(e))
