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

What the house has is held: HOLD names the version of each of its packages, and
ovos-core's installer (the store) and pip in Emkay Terminal both follow it, so an
install can add to the house but never change what is there. And the store is
looked through beforehand (Core.look_through_store): what wouldn't fit isn't shown.

    emkay-hold.txt    constraints for pip and uv: the house's packages as they are
    emkay-fits.json   {"hold", "checked", "packages": {name: {"version", "fits", "why"}}, "installed": [names]}
    emkay-kept.json   {"items": [{"name", "spec", "version", "state": "ok" | "failed", "error"}],
                       "house": [{"name", "error"}]: lines of skills.list that could not be installed,
                       "handed": [names] that came with the house once and are yours now}
    emkay-moved.json  {"handed": [items], "dropped": [names]}: what left the house's list (defaults.py), until
                       the next start has done it. A file of its own: the watch that runs meanwhile may be an older one
    emkay-move-in/    another house's part of OVOS, to be put in place at the next start (move.py)
    emkay-here.json   {name: {"name", "version", "ids", "summary", "folder"}}: the skills that are installed
"""
import importlib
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
from importlib import metadata
from pathlib import Path

LOG = logging.getLogger("emkay-kept")
FILE = "emkay-kept.json"
SCRIPT = "emkay-kept.py"
HOLD = "emkay-hold.txt"
FITS = "emkay-fits.json"
HERE = "emkay-here.json"
MOVED = "emkay-moved.json"
MOVE_IN = "emkay-move-in"
#: the store the house's control panel shows, and how a house is called in it
STORE = "https://store.emkay.ai/data/skills.json"
DEVICE = "home"
AGENT = "emkay-home (+https://github.com/emkay-voice/emkay-home)"
#: a package with entry points in these groups is a skill or a plugin of OVOS'
GROUPS = ("opm.", "ovos.", "mycroft.")
#: and in these it is a skill, by its id
SKILLS = ("opm.skill", "ovos.plugin.skill")


def canon(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name or "").lower()


def name_of(line: str) -> str:
    """The package on a line of skills.list; "" for a comment, or a line of the house's own skills (skills.py)."""
    if "# emkay-home " in line:
        return ""
    req = line.split("#", 1)[0].strip()
    m = re.match(r"[A-Za-z0-9][A-Za-z0-9._-]*", req)
    return canon(m.group(0)) if m and not re.search(r"^\S*[/:]", req) else ""


# --- the list, as both containers read it --------------------------------------------

def load(folder) -> dict:
    try:
        d = json.loads((Path(folder) / FILE).read_text())
    except (OSError, ValueError):
        d = {}
    return {"items": [i for i in d.get("items", []) if i.get("name")], "house": d.get("house", []),
            "handed": d.get("handed", [])}


def save(folder, data: dict) -> None:
    f = Path(folder) / FILE
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1))
    tmp.replace(f)


def write(path, text: str) -> None:
    """Whole or not at all: someone else reads it."""
    tmp = Path(path).with_suffix(".tmp")
    tmp.write_text(text)
    tmp.replace(path)


def fits(folder) -> dict:
    try:
        return json.loads((Path(folder) / FITS).read_text())
    except (OSError, ValueError):
        return {}


def here(folder) -> dict:
    """The skills ovos_core has, by package (shelf.py)."""
    try:
        return json.loads((Path(folder) / HERE).read_text())
    except (OSError, ValueError):
        return {}


#: what ovos_core loads. The rest has its place elsewhere in the house – speech, the home's brands,
#: the calendars and the control panel's pages are containers of their own – and would do nothing there
KINDS = ("skill", "pipeline", "transformer", "adventure", "chat", "translate", "lang_detect", "media_provider")


def in_store(records: list, device: str = DEVICE) -> list:
    """The store's records that are for this kind of device, work there, and that ovos_core can use."""
    out = []
    for r in records if isinstance(records, list) else []:
        if not isinstance(r, dict) or not isinstance(r.get("package"), str):
            continue
        if r.get("kind", "skill") not in KINDS:
            continue
        where = r.get("where")
        if where is not None and device not in where:
            continue
        if (r.get("status_by_where") or {}).get(device, r.get("status")) in ("works", "untested", "builtin"):
            out.append(r)
    return out


def shown(records: list, checked: dict) -> list:
    """What of the store can be installed in this house: not there yet, and changes nothing that is."""
    packages, here = checked.get("packages") or {}, set(checked.get("installed") or [])
    return [r for r in in_store(records)
            if canon(r["package"]) not in here and (packages.get(canon(r["package"])) or {}).get("fits")]


def forget(folder, name: str) -> bool:
    data = load(folder)
    left = [i for i in data["items"] if i["name"] != name]
    if len(left) == len(data["items"]):
        return False
    save(folder, {**data, "items": left})
    return True


def put_in_place(new, folder, before) -> None:
    """Each file or folder at the top of `new` takes the place of the one in `folder`, which goes to `before`."""
    folder.mkdir(parents=True, exist_ok=True)
    before.mkdir(parents=True, exist_ok=True)
    for p in sorted(new.iterdir()):
        there = folder / p.name
        if there.exists() or there.is_symlink():
            shutil.move(str(there), str(before / p.name))
        shutil.move(str(p), str(there))


def missing(folder) -> list:
    """The names of what could not be installed."""
    data = load(folder)
    return [i["name"] for i in data["items"] if i.get("state") == "failed"] + [i["name"] for i in data["house"]]


def seed(folder) -> None:
    """This file into the OVOS config volume, for ovos_core to run."""
    shutil.copyfile(__file__, Path(folder) / SCRIPT)


# --- in ovos_core --------------------------------------------------------------------

def stamp(paths) -> tuple:
    """When each folder of packages was last changed, and each package in it: an install or a removal
    changes the folder, and one done in place changes the package's .dist-info."""
    out = []
    for folder in paths:
        try:
            out.append((folder, os.stat(folder or ".").st_mtime_ns))
            with os.scandir(folder or ".") as it:
                out += sorted((e.name, e.stat().st_mtime_ns) for e in it
                              if e.name.endswith((".dist-info", ".egg-info")))
        except OSError:
            out.append((folder, None))
    return tuple(out)


#: the last look at what is installed, and when the folders were as it found them
_seen = (None, {})


def installed(paths=None) -> dict:
    """{name: {"name", "version", "plugin", "needs", "url", "ids", "summary"}} of every package here.
    Read again only when the packages' folders changed: reading them all takes a core for seconds."""
    global _seen
    paths = list(sys.path if paths is None else paths)
    now = stamp(paths)                  # before reading: what changes meanwhile is read at the next look
    if _seen[0] == now:
        return dict(_seen[1])
    importlib.invalidate_caches()       # importlib.metadata's own list of a folder can be behind it
    out = {}
    for d in metadata.distributions(path=paths):
        name = d.metadata["Name"]
        if not name or canon(name) in out:
            continue
        try:
            url = json.loads(d.read_text("direct_url.json") or "null")
        except ValueError:
            url = None
        out[canon(name)] = {
            "name": name, "version": d.version, "url": url, "summary": d.metadata.get("Summary") or "",
            "ids": sorted({e.name for e in d.entry_points if e.group in SKILLS}),
            "plugin": any(e.group.startswith(GROUPS) for e in d.entry_points),
            "needs": {canon(m.group(0)) for r in d.requires or [] if (m := re.match(r"[A-Za-z0-9._-]+", r))}}
    _seen = (now, out)
    return dict(out)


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
        # what the image came with (core/Dockerfile); not there in ovos-docker's own
        self.image = Path(prefix or sys.prefix) / "emkay-image.list"
        self.channel = ("https://raw.githubusercontent.com/OpenVoiceOS/ovos-releases/"
                        f"{os.environ.get('OVOS_RELEASES_REF', 'main')}/constraints-{os.environ.get('OVOS_CHANNEL', 'alpha')}.txt")
        self.channel_read = (0.0, "")

    # what is told apart from the machine, for the tests
    installed = staticmethod(installed)

    def run(self, args: list) -> str:
        """uv pip install …: "" or why it failed."""
        uv = shutil.which("uv")
        p = subprocess.run([*([uv, "pip"] if uv else [sys.executable, "-m", "pip"]), "install", *args],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
        print(p.stdout, flush=True)
        return "" if p.returncode == 0 else (p.stdout.strip()[-600:] or "it failed")

    def remove(self, names: list) -> None:
        uv = shutil.which("uv")
        subprocess.run([*([uv, "pip", "uninstall"] if uv else [sys.executable, "-m", "pip", "uninstall", "-y"]), *names])

    def fetch(self, url: str, accept="*/*"):
        try:
            # by name: the store turns Python's own away
            req = urllib.request.Request(url, headers={"User-Agent": AGENT, "Accept": accept})
            with urllib.request.urlopen(req, timeout=10) as r:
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
        """Constraints: the house's packages stay the version they are, and what isn't here follows
        OVOS' channel. What was installed by hand isn't held: it can be updated, and removed
        (ovos-core removes nothing that its constraints name)."""
        here = self.installed()
        mine = {canon(i["name"]) for i in load(self.conf)["items"]}
        pins = sorted(f"{p['name']}=={p['version']}" for n, p in here.items() if not p["url"] and n not in mine)
        if time.time() - self.channel_read[0] > 3600 or not self.channel_read[1]:
            self.channel_read = (time.time(), self.fetch(self.channel) or self.channel_read[1])
        for ln in self.channel_read[1].splitlines():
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
    def move_in(self) -> None:
        """Another house moves in here: what belongs to OVOS, before it starts."""
        new = self.conf / MOVE_IN
        if not new.is_dir():
            return
        home = self.conf.parent.parent
        before = home / ".local/share/mycroft/emkay-before"
        shutil.rmtree(before, ignore_errors=True)
        try:
            for name, folder in (("ovos-config", self.conf), ("ovos-share", home / ".local/share/mycroft"),
                                 ("ovos-data", home / ".local/share"),
                                 ("ovos-state", home / ".local/state/mycroft")):
                if (new / name).is_dir():
                    put_in_place(new / name, folder, before / name)
            self.mark.unlink(missing_ok=True)       # as a new container: its list, and what was installed by hand
        finally:
            shutil.rmtree(new, ignore_errors=True)

    def start(self) -> None:
        try:
            self.move_in()
        except OSError:
            LOG.exception("another house could not move in")
        # new until its first start has come to the end: stopped halfway (the house asks for a
        # restart when it is set up), what was installed by then is the house's too
        new = "house" not in self.notes()
        self.note(busy=True)
        try:
            self.move()
            before = set(self.installed())
            if new or self.lines(self.list) != self.lines(self.state):
                self.install_list()
            here = set(self.installed())
            notes = self.notes()
            handed = set(load(self.conf)["handed"])
            self.note(house=sorted((here if new else set(notes.get("house", [])) | (here - before)) - handed),
                      restore=new or notes.get("restore", False))
            if new:
                self.restore()
            self.write_hold()
        finally:
            self.note(busy=False)

    def move(self) -> None:
        """What came with the house once: yours from now on, or out."""
        f = self.conf / MOVED
        try:
            moved = json.loads(f.read_text())
        except (OSError, ValueError):
            return
        data = load(self.conf)
        have = {canon(i["name"]) for i in data["items"]}
        items = data["items"] + [i for i in moved.get("handed", []) if canon(i["name"]) not in have]
        names = {*data["handed"], *(canon(i["name"]) for i in moved.get("handed", []))}
        save(self.conf, {**data, "items": sorted(items, key=lambda i: i["name"].lower()), "handed": sorted(names)})
        out = [n for n in moved.get("dropped", []) if n in self.installed()]
        if out:
            self.remove(out)
        f.unlink()

    def write_hold(self) -> str:
        text = self.hold()
        f = self.conf / HOLD
        if not f.exists() or f.read_text() != text:
            write(f, text)
        return text

    def install_list(self) -> None:
        """skills.list, all at once as ovos-docker does; when that doesn't work out, line by
        line, so one that doesn't fit is left out and OVOS starts with the rest."""
        lines = self.lines(self.list)
        if not lines:
            return
        if self.lines(self.image):
            self.add_to_image(lines)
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

    def add_to_image(self, lines: list) -> None:
        """The house's skills came with the image: only what the list has besides them is installed, each
        by itself, and what isn't on the list any more is taken out. Without the network the first waits
        (look() tries again), and OVOS starts with what is there."""
        came = self.lines(self.image)
        if not self.notes().get("fitted"):
            self.take_out(lines, came)
            self.note(fitted=True)
        here = self.installed()
        more = [ln for ln in lines if not (ln in came and name_of(ln) in here)]
        self.note(more=bool(more) and not self.network())
        failed = []
        for ln in more:
            own = re.search(r"# emkay-home (\S+)$", ln)
            bare = re.sub(r"\s+#.*$", "", ln)
            error = self.one(bare)
            if error:
                LOG.warning("%s could not be installed: %s", bare, error)
                failed.append({"name": own.group(1) if own else bare, "error": error})
        save(self.conf, {**load(self.conf), "house": failed})
        self.state.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(self.list, self.state)

    def take_out(self, lines: list, came: list) -> None:
        """A skill the image has and the house's list hasn't: taken off the list here once, so it stays away.
        Not one that was installed by hand, or that another one needs."""
        wanted = {name_of(ln) for ln in lines} | {canon(i["name"]) for i in load(self.conf)["items"]}
        here = self.installed()
        out = {name_of(ln) for ln in came} & set(here) - wanted
        while kept := {n for n in out if any(n in p["needs"] for o, p in here.items() if o not in out)}:
            out -= kept
        if out:
            LOG.info("not on this house's list: %s", ", ".join(sorted(out)))
            self.remove(sorted(out))

    def network(self) -> bool:
        return self.fetch("https://pypi.org/simple/pip/") is not None

    def restore(self) -> None:
        """The kept ones, each by itself. Without the network they wait (watch() tries again)."""
        items = load(self.conf)["items"]
        if items and not self.network():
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
        if notes.get("more"):               # the list's own additions to the image: no network when OVOS started
            if self.network():
                before = set(self.installed())
                self.install_list()
                self.note(house=sorted(set(notes.get("house", [])) | (set(self.installed()) - before)))
            return
        if notes.get("restore"):
            self.restore()
            return
        brought = set(notes.get("brought", []))
        known = len(brought)
        here = self.installed()
        mine = by_hand(here, set(notes.get("house", [])) - set(load(self.conf)["handed"]), brought)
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
        self.write_hold()

    def note_skills(self) -> None:
        """The skills that are here, for the house page: another container, which can't look for itself."""
        now = {n: {"name": p["name"], "version": p["version"], "ids": p["ids"], "summary": p["summary"],
                   "folder": spec_of(p) is None} for n, p in self.installed().items() if p.get("ids")}
        if now != here(self.conf):
            write(self.conf / HERE, json.dumps(now))

    # -- the store --
    def newest(self, name: str):
        """The newest release, alphas too: what the control panel asks for on OVOS' alpha channel."""
        text = self.fetch(f"https://pypi.org/simple/{name}/", "application/vnd.pypi.simple.v1+json")
        try:
            from packaging.version import InvalidVersion, Version
            files = json.loads(text or "")["files"]
        except (ValueError, KeyError, ImportError):
            return None
        found = []
        for f in files:
            m = re.match(r".+?-(\d[^-]*?)(?:-.*\.whl|\.tar\.gz|\.zip)$", f["filename"])
            if m and not f.get("yanked"):
                try:
                    found.append(Version(m.group(1)))
                except InvalidVersion:
                    pass
        return str(max(found)) if found else None

    def try_out(self, spec: str) -> str:
        """Would it install with the house as it is? "" or why not. Nothing is installed, and no
        package's own code runs (--no-build); one that can't be told that way counts as fitting,
        as it is held to the same when it is installed."""
        uv = shutil.which("uv")
        if not uv:
            return ""
        p = subprocess.run([uv, "pip", "install", "--dry-run", "--no-build", "--prerelease=allow", spec,
                            "-c", str(self.conf / HOLD)],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
        if p.returncode == 0 or re.search(r"[Bb]uilding (source distributions|from source)\s+is\s+disabled|--no-build", p.stdout):
            return ""
        return p.stdout.strip()[-600:] or "it failed"

    def look_through_store(self) -> None:
        """Which of the store's packages fit this house. Again when the house changed, and once a day."""
        import hashlib
        if self.notes().get("busy", True) or not (self.conf / HOLD).exists():
            return
        hold = hashlib.sha256((self.conf / HOLD).read_bytes()).hexdigest()
        old = fits(self.conf)
        here = self.installed()
        fresh = time.time() - old.get("checked", 0) < 24 * 3600
        if fresh and old.get("hold") == hold and old.get("installed") == sorted(here):
            return
        try:
            records = in_store(json.loads(self.fetch(STORE) or ""))
        except ValueError:
            return                      # no network: what was found before stands
        packages = {}
        for name in sorted({canon(r["package"]) for r in records} - set(here)):
            known = (old.get("packages") or {}).get(name) or {}
            version = known.get("version") if fresh and known else self.newest(name)
            if not version:
                continue
            if old.get("hold") == hold and known.get("version") == version:
                packages[name] = known
                continue
            why = self.try_out(f"{name}=={version}")
            packages[name] = {"version": version, "fits": not why, "why": why}
        LOG.info("the store: %s of %s fit this house", sum(p["fits"] for p in packages.values()), len(packages))
        write(self.conf / FITS, json.dumps({"hold": hold, "checked": old["checked"] if fresh else time.time(),
                                            "installed": sorted(here), "packages": packages}))

    def watch(self, seconds=20) -> None:
        while True:
            try:
                self.note_skills()
            except Exception:  # noqa: BLE001 - OVOS runs on without it
                LOG.exception("could not note the skills")
            time.sleep(seconds)
            try:
                self.look()
                self.look_through_store()
            except Exception:  # noqa: BLE001 - OVOS runs on without it
                LOG.exception("could not look at what is installed")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
    getattr(Core(), {"start": "start", "watch": "watch"}[sys.argv[1]])()
