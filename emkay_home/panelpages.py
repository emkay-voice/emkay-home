"""The pages of what was installed by hand, in the house's control panel.

ovos_core and the panel are containers of their own, so the panel keeps a copy of the
packages that bring a page (ovos_webui.mirror). It copies what skills.list names and
what ovos-core installs over the bus – not what `pip install` in Emkay Terminal puts
in, which nobody tells it about. But ovos_core writes down what it has (kept.py), in
the config volume the panel reads too: that is followed here, so a skill gets its page
however it came, and loses it when it is removed.

Runs in the panel (panelrun.py), where only the panel's own packages are.
"""
import logging
import threading
import time
from pathlib import Path

from . import kept

LOG = logging.getLogger("emkay-home")


def by_hand(folder) -> dict:
    """{canonical name: name} of what ovos_core has and PyPI can give the panel a copy of."""
    items = kept.load(folder)["items"]
    # from GitHub, or a folder of its own: what PyPI has by that name may be something else
    other = {kept.canon(i["name"]) for i in items if i.get("spec", i["name"]) != i["name"]}
    names = [p["name"] for p in kept.here(folder).values() if not p.get("folder")]
    names += [i["name"] for i in items if i.get("state") != "failed"]
    return {kept.canon(n): n for n in names if kept.canon(n) not in other}


def stamp(folder) -> tuple:
    out = []
    for name in (kept.HERE, kept.FILE):
        try:
            out.append((Path(folder) / name).stat().st_mtime_ns)
        except OSError:
            out.append(0)
    return tuple(out)


def look(mirror, jobs, folder, before: dict) -> dict:
    """Ask for the pages of what is new, and take out those of what is gone. Returns what there is now."""
    now = by_hand(folder)
    if set(now) - set(before):
        jobs.put(("catch_up", None))
    listed = {kept.canon(n) for n in mirror.listed()}
    gone = sorted(set(before) - set(now) - listed)
    if gone:
        jobs.put(("uninstall", gone))
    return now


def watch(mirror, jobs, folder, before: dict, seen: tuple, seconds=10) -> None:
    while True:
        time.sleep(seconds)
        try:
            now = stamp(folder)
            if now != seen:
                before, seen = look(mirror, jobs, folder, before), now
        except Exception:  # noqa: BLE001 - the panel runs on without it
            LOG.exception("could not look for new pages")


def follow(mirror, folder) -> None:
    """Teach the panel's mirror what is in the house besides skills.list."""
    in_list, worth, start = mirror.listed, mirror.worth_copying, mirror.start

    def listed():
        names = in_list()
        there = {kept.canon(n) for n in names}
        return names + [n for c, n in sorted(by_hand(folder).items()) if c not in there]

    def worth_copying(name, where=None):
        # the panel goes by the name, and doesn't know every kind of plugin; the house knows it is one
        if worth(name, where):
            return True
        known = {kept.canon(n) for n in listed()}
        return kept.canon(name) in known and not mirror._own(name, where or mirror.folder())

    def begin(bus, where):
        # looked at before the start copies, so nothing falls between the two
        before, seen = by_hand(folder), stamp(folder)
        m = start(bus, where)
        if m is not None:
            threading.Thread(target=watch, args=(mirror, m.jobs, folder, before, seen),
                             name="pages-by-hand", daemon=True).start()
        return m

    mirror.listed, mirror.worth_copying, mirror.start = listed, worth_copying, begin
