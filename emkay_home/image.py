"""A house on one of the ready-made images (emkay-home-bootable), and its updates.

There the whole machine is updated at once, by the machine itself: emkay-home-update
writes a new image to the other side of the disk, tries it, and goes back if the house
doesn't come up. It tells how it is in REQUESTS/updates.json, and looks for what this
leaves beside it: update-check and update-apply. No such file: not such a house.

    {"state": "idle" | "checking" | "newest" | "new" | "fetching" | "writing" | "trying"
              | "updated" | "failed" | "stopped" | "small",
     "version", "build", "at", "new"?, "new_build"?, "why"?}
"""
import json
import logging

from . import settings

LOG = logging.getLogger("emkay-home")
FILE = "updates.json"
#: when it is doing something already, it isn't asked again
BUSY = ("checking", "fetching", "writing", "trying")


def told() -> dict:
    """What the machine last said; {} when this isn't one of the images."""
    try:
        d = json.loads((settings.REQUESTS / FILE).read_text())
        return d if isinstance(d, dict) and d.get("state") else {}
    except (OSError, ValueError):
        return {}


def name(version, build) -> str:
    """A release by its version; one built from main by when it was."""
    return version if version and version != "dev" else (build or "")


def status() -> dict:
    d = told()
    if not d:
        return {"image": False}
    state = d["state"]
    return {"image": True, "state": "fetching" if state == "writing" else state,
            "name": name(d.get("version"), d.get("build")), "new": name(d.get("new"), d.get("new_build")),
            "why": str(d.get("why") or ""), "can_check": state not in BUSY + ("new", "small"), "can_update": state == "new"}


def ask(what: str) -> dict:
    s = status()
    if s.get({"check": "can_check", "apply": "can_update"}[what]):
        (settings.REQUESTS / f"update-{what}").touch()
        LOG.info("asked the machine: %s", what)
    return s
