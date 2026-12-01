"""The house's own skills: made in Emkay Blocks and sent to the house – or
uploaded as a zip, or given as a link to GitHub.

Blocks (served from the house, /blocks/) sends a skill's files – the ones its
Download gives, with blocks.json, the blocks it was made from – and the house
keeps them in its OVOS config volume and installs them in its OVOS:

    /ovos-config/emkay-skills/<package>/<rev>/…      (emkay_home)
    ~/.config/mycroft/emkay-skills/<package>/<rev>/  (ovos_core)

and a line in skills.list, which ovos_core installs from when it starts. A
new revision is a new folder, so the line changes and the skill is installed
again (and the old folder goes). The house page lists them, with Edit (back
into Blocks, from blocks.json) and Remove.

A zip is kept the same way (its top folder taken off). A GitHub link is only
a line in skills.list (git+https://github.com/<owner>/<repo>), with a note of
it in emkay-skills/<repo>/github.json; Edit opens it in Blocks from GitHub.
Every line the house writes ends in "# emkay-home <package>", so it knows its
own.

Removing takes the line and the files away and puts the skill on OVOS'
blacklist (skills.blacklisted_skills in mycroft.conf): ovos_core installs from
skills.list but never uninstalls, so the package stays in it until the
container is made anew – blacklisted, it isn't loaded. Sending the same skill
again takes it off the list.
"""
import base64
import io
import json
import re
import shutil
import time
import zipfile

from . import house, settings

ROOT = settings.OVOS_CONFIG / "emkay-skills"
#: the same folder, as ovos_core sees it
IN_OVOS = f"{settings.OVOS_CONFIG_IN_OVOS}/emkay-skills"
NAME = re.compile(r"^[a-z0-9][a-z0-9_-]{1,80}$")
MAX_BYTES = 8 * 1024 * 1024


class SkillError(ValueError):
    pass


def _list_path():
    return settings.OVOS_CONFIG / "skills.list"


def _lines():
    try:
        return _list_path().read_text().splitlines()
    except OSError:
        return []


def _mark(name):
    return f"# emkay-home {name}"


def _set_line(name, line):
    """skills.list with the line for `name` replaced (None: taken out)."""
    lines = [ln for ln in _lines() if not ln.rstrip().endswith(_mark(name))]
    if line:
        lines.append(f"{line}  {_mark(name)}")
    _list_path().write_text("\n".join(lines) + "\n")


def _blacklist(skill_id, on):
    path = settings.OVOS_CONFIG / "mycroft.conf"
    try:
        conf = json.loads(path.read_text())
    except (OSError, ValueError):
        conf = {}
    skills = conf.setdefault("skills", {})
    black = [s for s in skills.get("blacklisted_skills", []) if s != skill_id]
    if on:
        black.append(skill_id)
    if black or "blacklisted_skills" in skills:
        skills["blacklisted_skills"] = black
    path.write_text(json.dumps(conf, indent=2))


def _current(name):
    """The newest revision folder of a skill, or None."""
    d = ROOT / name
    revs = sorted((p for p in d.iterdir() if p.is_dir() and p.name.isdigit()), key=lambda p: int(p.name)) \
        if d.is_dir() else []
    return revs[-1] if revs else None


def _json(path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def _info(name):
    gh = _json(ROOT / name / "github.json")
    if gh.get("url"):
        return {"name": name, "title": gh.get("title") or name, "skill_id": gh.get("skill_id") or "",
                "description": gh["url"], "saved": gh.get("saved", 0), "github": gh["url"], "blocks": False}
    rev = _current(name)
    if rev is None:
        return None
    blocks = _json(rev / "blocks.json")
    return {"name": name, "title": blocks.get("title") or name,
            "skill_id": blocks.get("skillId") or _skill_id(rev) or "",
            "description": blocks.get("description") or "", "saved": int(rev.name) / 1000,
            "blocks": bool(blocks)}


def _skill_id(rev):
    """A skill's id from its entry point (ovos.plugin.skill), for one that
    wasn't made in Blocks: in pyproject.toml or setup.py."""
    for f in ("pyproject.toml", "setup.py"):
        try:
            text = (rev / f).read_text()
        except OSError:
            continue
        i = text.find("ovos.plugin.skill")
        if i < 0:
            continue
        m = re.search(r"""["']?([A-Za-z0-9_.-]+)["']?\s*=\s*["']?[A-Za-z0-9_.]+:[A-Za-z0-9_]+""", text[i + 17:])
        if m:
            return m.group(1)
        m = re.search(r"""PLUGIN_ENTRY_POINT\s*=\s*f?["']([^=]+?)\s*=""", text)
        if m and "{" not in m.group(1):
            return m.group(1)
    return None


def all_skills():
    if not ROOT.is_dir():
        return []
    found = (_info(d.name) for d in ROOT.iterdir() if d.is_dir() and NAME.match(d.name))
    return sorted((s for s in found if s), key=lambda s: s["title"].lower())


def put(name, files):
    """A skill from Blocks: kept, and installed when OVOS starts again."""
    if not isinstance(name, str) or not NAME.match(name):
        raise SkillError("name")
    if not isinstance(files, dict) or not files or not ({"blocks.json", "pyproject.toml", "setup.py"} & set(files)):
        raise SkillError("files")
    # a file that isn't text comes as {"b64": …} (Emkay Code sends its sounds and pictures so)
    try:
        files = {p: (base64.b64decode(v["b64"], validate=True) if isinstance(v, dict) and isinstance(v.get("b64"), str) else v)
                 for p, v in files.items()}
    except ValueError:
        raise SkillError("files")
    if sum(len(v) for v in files.values()) > MAX_BYTES:
        raise SkillError("size")
    (ROOT / name / "github.json").unlink(missing_ok=True)   # was a GitHub link: now its own files
    rev = ROOT / name / str(int(time.time() * 1000))
    for path, data in files.items():
        parts = str(path).split("/")
        if not path or any(p in ("", ".", "..") for p in parts) or not isinstance(data, (str, bytes)):
            raise SkillError("path")
    for path, data in files.items():
        f = rev.joinpath(*path.split("/"))
        f.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(data, bytes):
            f.write_bytes(data)
        else:
            f.write_text(data)
    # the older revisions go, now that this one is there
    for old in (ROOT / name).iterdir():
        if old != rev and old.is_dir():
            shutil.rmtree(old, ignore_errors=True)
    _set_line(name, f"{IN_OVOS}/{name}/{rev.name}")
    info = _info(name)
    if info["skill_id"]:
        _blacklist(info["skill_id"], False)
    house.restart_ovos()
    return info


def get(name):
    """A skill's files, for Edit in Blocks: text as it is, the rest (pictures,
    sounds) base64 – as Blocks reads a zip. A GitHub skill: its link."""
    import base64
    info = _info(name) if NAME.match(name or "") else None
    if info is None:
        return None
    if info.get("github"):
        return {"name": name, "github": info["github"]}
    rev = _current(name)
    files, media = {}, {}
    for f in rev.rglob("*"):
        if f.is_file() and not any(p in ("build", "__pycache__") or p.endswith(".egg-info")
                                   for p in f.relative_to(rev).parts):
            data = f.read_bytes()
            try:
                files[str(f.relative_to(rev))] = data.decode("utf-8")
            except UnicodeDecodeError:
                media[str(f.relative_to(rev))] = base64.b64encode(data).decode()
    return {"name": name, "files": files, "media": media}


def from_zip(data, filename=""):
    """A skill as a zip (Blocks' Download, GitHub's Download ZIP …)."""
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise SkillError("zip")
    names = [n for n in z.namelist() if not n.endswith("/") and "__MACOSX" not in n]
    if not names or sum(i.file_size for i in z.infolist()) > MAX_BYTES:
        raise SkillError("size" if names else "zip")
    # one folder around it all (as zips mostly are): taken off
    top = names[0].split("/")[0] + "/"
    strip = top if len(top) > 1 and all(n.startswith(top) for n in names) else ""
    files = {n[len(strip):]: z.read(n) for n in names if n[len(strip):]}
    name = _package_name(files) or _clean(strip.rstrip("/") or filename.rsplit(".", 1)[0])
    return put(name, files)


def _clean(text):
    return re.sub(r"[^a-z0-9_-]+", "-", text.lower()).strip("-")[:80]


def _package_name(files):
    for f, pattern in (("pyproject.toml", r'^name\s*=\s*["\']([^"\']+)'), ("setup.py", r'name\s*=\s*["\']([^"\']+)')):
        data = files.get(f)
        if data:
            m = re.search(pattern, data.decode("utf-8", "replace") if isinstance(data, bytes) else data, re.M)
            if m and NAME.match(_clean(m.group(1))):
                return _clean(m.group(1))
    return None


GITHUB = re.compile(r"^(?:https?://)?github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?$")


def from_github(url):
    """A skill on GitHub: a line in skills.list, installed from there."""
    m = GITHUB.match((url or "").strip())
    if not m:
        raise SkillError("github")
    owner, repo = m.groups()
    name = _clean(repo)
    if not NAME.match(name):
        raise SkillError("github")
    url = f"https://github.com/{owner}/{repo}"
    shutil.rmtree(ROOT / name, ignore_errors=True)
    (ROOT / name).mkdir(parents=True, exist_ok=True)
    # OVOS' own way of naming a skill installed from GitHub: <repo>.<owner>
    skill_id = f"{repo}.{owner}".lower()
    (ROOT / name / "github.json").write_text(json.dumps({"url": url, "title": repo, "skill_id": skill_id,
                                                         "saved": time.time()}))
    _set_line(name, f"git+{url}")
    _blacklist(skill_id, False)
    house.restart_ovos()
    return _info(name)


def remove(name):
    info = _info(name) if NAME.match(name or "") else None
    if info is None:
        return False
    _set_line(name, None)
    shutil.rmtree(ROOT / name, ignore_errors=True)
    if info["skill_id"]:
        _blacklist(info["skill_id"], True)
    house.restart_ovos()
    return True
