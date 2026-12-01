"""The house's own skills: made in Emkay Blocks and sent to the house.

Blocks (served from the house, /blocks/) sends a skill's files – the ones its
Download gives, with blocks.json, the blocks it was made from – and the house
keeps them in its OVOS config volume and installs them in its OVOS:

    /ovos-config/emkay-skills/<package>/<rev>/…      (emkay_home)
    ~/.config/mycroft/emkay-skills/<package>/<rev>/  (ovos_core)

and a line in skills.list, which ovos_core installs from when it starts. A
new revision is a new folder, so the line changes and the skill is installed
again (and the old folder goes). The house page lists them, with Edit (back
into Blocks, from blocks.json) and Remove.

Removing takes the line and the files away and puts the skill on OVOS'
blacklist (skills.blacklisted_skills in mycroft.conf): ovos_core installs from
skills.list but never uninstalls, so the package stays in it until the
container is made anew – blacklisted, it isn't loaded. Sending the same skill
again takes it off the list.
"""
import json
import re
import shutil
import time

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


def _set_line(name, line):
    """skills.list with the line for `name` replaced (None: taken out)."""
    prefix = f"{IN_OVOS}/{name}/"
    lines = [ln for ln in _lines() if not ln.strip().startswith(prefix)]
    if line:
        lines.append(line)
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


def _info(name):
    rev = _current(name)
    if rev is None:
        return None
    try:
        blocks = json.loads((rev / "blocks.json").read_text())
    except (OSError, ValueError):
        blocks = {}
    return {"name": name, "title": blocks.get("title") or name, "skill_id": blocks.get("skillId") or "",
            "description": blocks.get("description") or "", "saved": int(rev.name) / 1000,
            "blocks": bool(blocks)}


def all_skills():
    if not ROOT.is_dir():
        return []
    found = (_info(d.name) for d in ROOT.iterdir() if d.is_dir() and NAME.match(d.name))
    return sorted((s for s in found if s), key=lambda s: s["title"].lower())


def put(name, files):
    """A skill from Blocks: kept, and installed when OVOS starts again."""
    if not isinstance(name, str) or not NAME.match(name):
        raise SkillError("name")
    if not isinstance(files, dict) or not files or "blocks.json" not in files:
        raise SkillError("files")
    if sum(len(str(v)) for v in files.values()) > MAX_BYTES:
        raise SkillError("size")
    rev = ROOT / name / str(int(time.time() * 1000))
    for path, text in files.items():
        parts = str(path).split("/")
        if not path or any(p in ("", ".", "..") for p in parts) or not isinstance(text, str):
            raise SkillError("path")
    for path, text in files.items():
        f = rev.joinpath(*path.split("/"))
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text)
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
    """A skill's files, for Edit in Blocks."""
    if not NAME.match(name or "") or (rev := _current(name)) is None:
        return None
    return {"name": name, "files": {str(f.relative_to(rev)): f.read_text()
                                    for f in rev.rglob("*") if f.is_file()}}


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
