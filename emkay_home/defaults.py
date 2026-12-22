"""The skills that come with the house, also in a house that has been there a while.

profile/skills.list is what a new house gets (tools/sync_profile.py makes it from
Emkay's own). It was copied once, so an older house kept the list of its first day.
Now each start holds the house's skills.list up against it:

- what is new on the list comes into the house, and is shown once as new
- what has left the list stays, as if you had fetched it: it can be removed on its
  page (kept.py keeps it through updates). Only what is of no use in a house, or was
  turned off, goes
- lines that aren't ours – your own skills, what another part of the house added, a
  line written by hand – are left alone, and so is what was taken out by hand
- what is turned off stays off (OVOS' blacklist; nothing here touches it)

    DATA/defaults.json   {"had": [names on the list the last time], "new": [packages not seen yet]}
"""
import json
import logging
import re
import shutil

from . import house, kept, settings, skills

LOG = logging.getLogger("emkay-home")
FILE = settings.DATA / "defaults.json"
#: the groups of ovos-core the first houses' list named, and what they brought that isn't on the list any more
OVOS_GROUPS = "ovos-core"
ONCE = ("ovos-skill-nato-alphabet", "ovos-skill-morse-code", "ovos-skill-icanhazdadjokes", "ovos-skill-ovosblog",
        "ovos-skill-horoscope-readings", OVOS_GROUPS)
GROUPS_BROUGHT = ("ovos-skill-personal", "ovos-skill-hello-world", "ovos-skill-boot-finished", "ovos-skill-diagnostics",
                  "ovos-skill-audio-recording", "ovos-skill-dictation", "ovos-skill-ddg", "ovos-skill-wolfie",
                  "ovos-skill-wikihow", "ovos-skill-ip")
#: no loss: a demo, OVOS' own words for what ovos-skill-about-emkay says, a chime for a machine that starts, and
#: English jokes in the way of ovos-skill-knockknock
OF_NO_USE = ("ovos-skill-hello-world", "ovos-skill-personal", "ovos-skill-boot-finished", "ovos-skill-icanhazdadjokes")


def name_of(line: str) -> str:
    """The package on a line of skills.list; "" for a comment, or a line of the house's own skills (skills.py)."""
    if "# emkay-home " in line:
        return ""
    req = line.split("#", 1)[0].strip()
    m = re.match(r"[A-Za-z0-9][A-Za-z0-9._-]*", req)
    return kept.canon(m.group(0)) if m and not re.search(r"^\S*[/:]", req) else ""


def ours() -> dict:
    """{name: line} of the list that came with this version."""
    text = (house.PROFILE / "skills.list").read_text()
    return {name_of(ln): ln.strip() for ln in text.splitlines() if name_of(ln)}


def _state():
    try:
        return json.loads(FILE.read_text())
    except (OSError, ValueError):
        return None


def _save(had, new) -> None:
    FILE.parent.mkdir(parents=True, exist_ok=True)
    kept.write(FILE, json.dumps({"had": sorted(had), "new": sorted(new)}))


def new() -> list:
    """The packages that came with an update and haven't been seen on the page yet."""
    return (_state() or {}).get("new") or []


def seen() -> None:
    st = _state()
    if st and st.get("new"):
        _save(st["had"], [])


def follow(first: bool) -> bool:
    """Bring the house's list up to this version's. `first`: the list was put there just now. True if it changed;
    ovos_core is then started again, and installs (kept.py)."""
    want, st = ours(), _state()
    if first:
        _save(want, [])
        return False
    path = settings.OVOS_CONFIG / "skills.list"
    before = path.read_text().splitlines()
    there = {name_of(ln) for ln in before} - {""}
    had = set(st["had"]) if st else (there & (set(ONCE) | set(want)))
    here = kept.here(settings.OVOS_CONFIG)
    lines, left = [], []
    for ln in before:
        n = name_of(ln)
        if n in want:
            lines.append(want[n])
        elif n and n in had:
            left += GROUPS_BROUGHT if n == OVOS_GROUPS else [n]
        else:
            lines.append(ln)
    # taken out by hand: it was on the list, and isn't in the house's any more
    lines += [ln for n, ln in want.items() if n not in there and n not in had]
    added = [n for n in want if n not in there and n not in had]
    if lines == before:
        if st is None or had != set(want):
            _save(set(want), (st or {}).get("new") or [])
        return False
    shutil.copyfile(path, path.with_name("skills.list.before"))
    kept.write(path, "\n".join(lines) + "\n")
    _hand_over([n for n in left if n in here], here)
    fresh = [n for n in added if n.startswith(("ovos-skill-", "ovos-adventure-plugin-")) and n not in here]
    _save(set(want), {*((st or {}).get("new") or []), *fresh})
    LOG.info("the house's skills: %s came, %s left the list", ", ".join(added) or "none", ", ".join(left) or "none")
    house.restart_ovos()
    return True


def _hand_over(names: list, here: dict) -> None:
    """What left the list: yours from now on, or gone. ovos_core does it when it starts (kept.py, move)."""
    off = set((skills._json(settings.OVOS_CONFIG / "mycroft.conf").get("skills") or {}).get("blacklisted_skills") or [])
    handed, dropped = [], []
    for n in names:
        p = here[n]
        if n in OF_NO_USE or (p["ids"] and set(p["ids"]) <= off):
            dropped.append(n)
        else:
            handed.append({"name": p["name"], "spec": p["name"], "version": p["version"], "state": "ok", "error": ""})
    if handed or dropped:
        kept.write(settings.OVOS_CONFIG / kept.MOVED, json.dumps({"handed": handed, "dropped": dropped}))
