#!/usr/bin/env python3
"""The Home Assistant app's version, and what is new in it.

Home Assistant offers an update when `version` in ha-addon/emkay_home/config.yaml
changes, and shows CHANGELOG.md beside it. main is published all the time, so a
version isn't made for each push: app-release.yml makes one a night, when what is
in the app has changed. A version is its date – 2026.12.22, a second one the same
day 2026.12.22.1 – and the tag app-<version> is the commit it is made from.

    python tools/app_release.py plan            # "<version> <commit>…", or nothing: nothing is new
    python tools/app_release.py write 2026.12.22

What is new is written under "## Next" in CHANGELOG.md when someone has done that;
otherwise it is the titles of what was merged since the last version.
"""
import datetime
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = "ha-addon/emkay_home"
CONFIG, CHANGELOG = f"{APP}/config.yaml", f"{APP}/CHANGELOG.md"
#: what the app is made of
PARTS = ("emkay_home", "image/requirements.txt", "panel", "speech", "caddy", "pyproject.toml", APP,
         "tools/fetch_gui_web.py", "tools/fetch_xterm.py",
         f":!{CHANGELOG}", ":!*.md")
PULLS = "https://github.com/emkay-voice/emkay-home/pull"
FIRST = "# What is new in Emkay Home\n"


def git(*args) -> str:
    return subprocess.run(["git", "-C", str(ROOT), *args], check=True, capture_output=True, text=True).stdout.strip()


def tags() -> list:
    return [t[4:] for t in git("tag", "--list", "app-*", "--sort=-creatordate").splitlines()]


def commits() -> list:
    """[(commit, title)] of what changed the app since its last version, the newest first."""
    last = tags()[:1]
    out = git("log", "--format=%H %s", *([f"app-{last[0]}..HEAD"] if last else ["-50"]), "--", *PARTS)
    found = [tuple(ln.split(" ", 1)) for ln in out.splitlines()]
    return [(c, t) for c, t in found if not t.startswith("Home Assistant app: ")]


def next_version(today: datetime.date, taken: list) -> str:
    day = f"{today.year}.{today.month}.{today.day}"
    if day not in taken:
        return day
    n = 1
    while f"{day}.{n}" in taken:
        n += 1
    return f"{day}.{n}"


def line(title: str) -> str:
    m = re.match(r"(.*?)\s*\(#(\d+)\)$", title)
    return f"- {m[1]} ([#{m[2]}]({PULLS}/{m[2]}))" if m else f"- {title}"


def changelog(text: str, version: str, titles: list) -> str:
    """CHANGELOG.md with this version at the top: what is under "## Next", or the titles."""
    body = text.removeprefix(FIRST).strip()
    m = re.match(r"## Next\n(.*?)(?=^## |\Z)", body, re.S | re.M)
    new = m[1].strip() if m else ""
    if m:
        body = body[m.end():].strip()
    return f"{FIRST}\n## {version}\n\n{new or chr(10).join(map(line, titles))}\n" + (f"\n{body}\n" if body else "")


def write(version: str) -> None:
    c = ROOT / CONFIG
    text, n = re.subn(r'^version: ".*"$', f'version: "{version}"', c.read_text(), flags=re.M)
    assert n == 1, f"no version in {CONFIG}"
    c.write_text(text)
    log = ROOT / CHANGELOG
    log.write_text(changelog(log.read_text() if log.exists() else "", version, [t for _, t in commits()]))


def main(what: str, *args) -> None:
    if what == "plan":
        found = commits()
        if found:
            print(next_version(datetime.date.today(), tags()), *(c for c, _ in found))
    elif what == "write":
        write(*args)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(*(sys.argv[1:] or [""]))
