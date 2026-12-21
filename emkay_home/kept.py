"""What was installed in the house's OpenVoiceOS by hand, kept through updates.

ovos_core's packages live in its container, and an update makes that anew: it
installs skills.list again, but a skill from the store or from `pip install` in
Emkay Terminal was gone. So the house remembers those, and installs them again.

This file runs in ovos_core, where only OVOS' own Python is – standard library
only. emkay_home puts it in the OVOS config volume when it starts (seed()), and
ovos_core's entrypoint (compose; services.d in the add-on) runs it:

    python emkay-kept.py start    before OVOS: skills.list, and in a new container the kept ones
    python emkay-kept.py watch    beside it: notices what is installed and removed

Each is installed by itself, with what the house already has held where it is:
one that needs another version of something in the house doesn't fit, and is left
out instead of taking the rest down with it. It stays in the list, is told of on
the house page, and is tried again at the next update.

    emkay-kept.json   {"items": [{"name", "spec", "version", "state": "ok" | "failed", "error"}],
                       "house": [{"name", "error"}]}: lines of skills.list that could not be installed
"""
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

LOG = logging.getLogger("emkay-kept")
FILE = "emkay-kept.json"
SCRIPT = "emkay-kept.py"
#: a package with entry points in these groups is a skill or a plugin of OVOS'
GROUPS = ("opm.", "ovos.", "mycroft.")


def canon(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name or "").lower()


# --- the list, as both containers read it --------------------------------------------

def load(folder) -> dict:
    try:
        d = json.loads((Path(folder) / FILE).read_text())
    except (OSError, ValueError):
        d = {}
    return {"items": [i for i in d.get("items", []) if i.get("name")], "house": d.get("house", [])}


def save(folder, data: dict) -> None:
    f = Path(folder) / FILE
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1))
    tmp.replace(f)


def forget(folder, name: str) -> bool:
    data = load(folder)
    left = [i for i in data["items"] if i["name"] != name]
    if len(left) == len(data["items"]):
        return False
    save(folder, {**data, "items": left})
    return True


def missing(folder) -> list:
    """The names of what could not be installed."""
    data = load(folder)
    return [i["name"] for i in data["items"] if i.get("state") == "failed"] + [i["name"] for i in data["house"]]


def seed(folder) -> None:
    """This file into the OVOS config volume, for ovos_core to run."""
    shutil.copyfile(__file__, Path(folder) / SCRIPT)


# --- in ovos_core --------------------------------------------------------------------

def installed() -> dict:
    """{name: {"name", "version", "plugin", "needs", "url"}} of every package here."""
    from importlib import metadata
    out = {}
    for d in metadata.distributions():
        name = d.metadata["Name"]
        if not name or canon(name) in out:
            continue
        try:
            url = json.loads(d.read_text("direct_url.json") or "null")
        except ValueError:
            url = None
        out[canon(name)] = {
            "name": name, "version": d.version, "url": url,
            "plugin": any(e.group.startswith(GROUPS) for e in d.entry_points),
            "needs": {canon(m.group(0)) for r in d.requires or [] if (m := re.match(r"[A-Za-z0-9._-]+", r))}}
    return out


def spec_of(p: dict):
    """What to install it by again; None for a folder of its own (that is Your own skills' to keep)."""
    url = p.get("url")
    if not url:
        return p["name"]
    if url.get("vcs_info", {}).get("vcs") == "git":
        rev = url["vcs_info"].get("requested_revision")
        return f"{p['name']} @ git+{url['url']}" + (f"@{rev}" if rev else "")
    return None


def by_hand(here: dict, house: set, brought: set) -> dict:
    """The plugins here that are neither the house's nor came along with another one."""
    new = {n: p for n, p in here.items() if p["plugin"] and n not in house and n not in brought}
    for n, p in list(new.items()):
        for other in p["needs"] & set(new) - {n}:
            brought.add(other)
    return {n: p for n, p in new.items() if n not in brought and spec_of(p)}


class Core:
    """ovos_core's side: its container, its skills.list and the kept ones."""

    def __init__(self, home=None, prefix=None):
        home = Path(home or os.path.expanduser("~"))
        self.conf = home / ".config/mycroft"
        self.list = self.conf / "skills.list"
        self.state = home / ".local/state/mycroft/skills.state"     # ovos-docker's: what it installed
        # in the container itself, so it goes when that is made anew
        self.mark = Path(prefix or sys.prefix) / ".emkay-kept.json"
        self.channel = ("https://raw.githubusercontent.com/OpenVoiceOS/ovos-releases/"
                        f"{os.environ.get('OVOS_RELEASES_REF', 'main')}/constraints-{os.environ.get('OVOS_CHANNEL', 'alpha')}.txt")

    # what is told apart from the machine, for the tests
    installed = staticmethod(installed)

    def run(self, args: list) -> str:
        """uv pip install …: "" or why it failed."""
        uv = shutil.which("uv")
        p = subprocess.run([*([uv, "pip"] if uv else [sys.executable, "-m", "pip"]), "install", *args],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
        print(p.stdout, flush=True)
        return "" if p.returncode == 0 else (p.stdout.strip()[-600:] or "it failed")

    def fetch(self, url: str):
        try:
            with urllib.request.urlopen(url, timeout=10) as r:
                return r.read().decode("utf-8", "replace")
        except (OSError, ValueError):
            return None

    # -- its notes --
    def notes(self) -> dict:
        try:
            return json.loads(self.mark.read_text())
        except (OSError, ValueError):
            return {}

    def note(self, **more) -> None:
        self.mark.write_text(json.dumps({**self.notes(), **more}))

    @staticmethod
    def lines(path) -> list:
        try:
            text = Path(path).read_text()
        except OSError:
            return []
        return [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.strip().startswith("#")]

    def hold(self) -> str:
        """Constraints: everything here stays the version it is, and what isn't here follows OVOS' channel."""
        here = self.installed()
        pins = [f"{p['name']}=={p['version']}" for p in here.values() if not p["url"]]
        for ln in (self.fetch(self.channel) or "").splitlines():
            m = re.match(r"[A-Za-z0-9._-]+", ln.strip())
            if m and canon(m.group(0)) not in here:
                pins.append(ln.strip())
        return "\n".join(pins) + "\n"

    def one(self, *specs) -> str:
        """Install one thing by the first of `specs` that fits: "" or why none did."""
        with tempfile.TemporaryDirectory() as d:
            c, r = Path(d) / "hold.txt", Path(d) / "one.txt"
            c.write_text(self.hold())
            error = ""
            for spec in specs:
                r.write_text(spec + "\n")
                error = self.run(["-r", str(r), "-c", str(c)])
                if not error:
                    return ""
            return error

    # -- before OVOS --
    def start(self) -> None:
        new = not self.mark.exists()
        self.note(busy=True)
        try:
            before = set(self.installed())
            if new or self.lines(self.list) != self.lines(self.state):
                self.install_list()
            here = set(self.installed())
            notes = self.notes()
            self.note(house=sorted(here if new else set(notes.get("house", [])) | (here - before)))
            if new:
                self.note(restore=True)
                self.restore()
        finally:
            self.note(busy=False)

    def install_list(self) -> None:
        """skills.list, all at once as ovos-docker does; when that doesn't work out, line by
        line, so one that doesn't fit is left out and OVOS starts with the rest."""
        lines = self.lines(self.list)
        if not lines:
            return
        failed = []
        if self.run(["-r", str(self.list), "-c", self.channel]):
            for ln in sorted(lines, key=lambda ln: "# emkay-home " in ln):    # your own skills last
                own = re.search(r"# emkay-home (\S+)$", ln)
                bare = re.sub(r"\s+#.*$", "", ln)
                if own:
                    error = self.one(bare)
                else:
                    error = self.run([bare, "-c", self.channel])
                if error:
                    LOG.warning("%s could not be installed: %s", bare, error)
                    failed.append({"name": own.group(1) if own else bare, "error": error})
            if len(failed) == len(lines):
                self.note(late=True)    # nothing came: no network – ovos-docker's entrypoint tries again
                return
        save(self.conf, {**load(self.conf), "house": failed})
        self.state.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(self.list, self.state)

    def restore(self) -> None:
        """The kept ones, each by itself. Without the network they wait (watch() tries again)."""
        items = load(self.conf)["items"]
        if items and self.fetch("https://pypi.org/simple/pip/") is None:
            LOG.warning("no way to PyPI: the skills installed by hand wait")
            return
        for i in items:
            specs = [i["spec"]]
            # an alpha is only taken when it is asked for
            if i["spec"] == i["name"] and re.search(r"\d(a|b|rc|\.dev)\d+", i.get("version") or ""):
                specs.insert(0, f"{i['name']}>={i['version']}")
            i["error"] = self.one(*specs)
            i["state"] = "failed" if i["error"] else "ok"
            LOG.info("%s: %s", i["name"], "installed again" if not i["error"] else f"doesn't fit: {i['error']}")
            save(self.conf, {**load(self.conf), "items": items})
        self.note(restore=False)

    # -- beside OVOS --
    def look(self) -> None:
        """One look at what is installed: remember what is new, forget what was removed."""
        notes = self.notes()
        if notes.get("busy", True):
            return
        if notes.get("late"):               # what ovos-docker's entrypoint installed is the house's too
            if self.lines(self.list) == self.lines(self.state):
                self.note(late=False, house=sorted(self.installed()))
            return
        if notes.get("restore"):
            self.restore()
            return
        brought = set(notes.get("brought", []))
        known = len(brought)
        here = self.installed()
        mine = by_hand(here, set(notes.get("house", [])), brought)
        if self.notes().get("busy", True):          # it began installing while we looked
            return
        if len(brought) != known:
            self.note(brought=sorted(brought))
        data = load(self.conf)
        items = [i for i in data["items"] if i.get("state") == "failed" and canon(i["name"]) not in here]
        items += [{"name": p["name"], "spec": spec_of(p), "version": p["version"], "state": "ok", "error": ""}
                  for p in mine.values()]
        items.sort(key=lambda i: i["name"].lower())
        if items != data["items"]:
            LOG.info("kept through updates: %s", ", ".join(i["name"] for i in items) or "nothing")
            save(self.conf, {**data, "items": items})

    def watch(self, seconds=20) -> None:
        while True:
            time.sleep(seconds)
            try:
                self.look()
            except Exception:  # noqa: BLE001 - OVOS runs on without it
                LOG.exception("could not look at what is installed")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
    getattr(Core(), {"start": "start", "watch": "watch"}[sys.argv[1]])()
