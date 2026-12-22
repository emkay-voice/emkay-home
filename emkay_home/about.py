"""Which Emkay Home this is, and whether there is a newer one (About Emkay Home).

The image is built with the commit it is made from (EMKAY_HOME_COMMIT,
image.yml); built on the machine itself it has none, and only the version is told.
As a Home Assistant app it has the app's version, and Home Assistant looks after
updates: its Supervisor tells both, to any app that asks about itself.
"""
import json
import logging
import os
import time
import urllib.request
from datetime import datetime

from . import __version__

LOG = logging.getLogger("emkay-home")
COMMIT = os.environ.get("EMKAY_HOME_COMMIT", "")
LATEST = "https://api.github.com/repos/emkay-voice/emkay-home/commits/main"
#: how long an answer from GitHub is kept, and how long a new commit's images take to build
KEEP, BUILDING = 6 * 3600, 1800
_latest = {"t": 0.0, "sha": "", "made": 0.0}
#: only there in a Home Assistant app
SUPERVISOR_TOKEN = os.environ.get("SUPERVISOR_TOKEN", "")
SUPERVISOR = "http://supervisor/addons/self/info"
_app = {"t": 0.0, "version": "", "newer": False}


def app() -> dict:
    """This house as Home Assistant's app: {"version", "newer"}; no version when it isn't one."""
    if SUPERVISOR_TOKEN and time.time() - _app["t"] > 300:
        _app["t"] = time.time()
        try:
            req = urllib.request.Request(SUPERVISOR, headers={"Authorization": f"Bearer {SUPERVISOR_TOKEN}"})
            with urllib.request.urlopen(req, timeout=5) as r:
                d = json.loads(r.read())["data"]
            _app.update(version=str(d.get("version") or ""), newer=bool(d.get("update_available")))
        except (OSError, ValueError, KeyError) as e:
            LOG.info("Home Assistant did not say which version this app is: %s", e)
    return _app


def version() -> str:
    if app()["version"]:
        return app()["version"]
    return f"{__version__} · {COMMIT[:7]}" if COMMIT else __version__


def newer() -> bool:
    """Whether main has moved on from this image. False when that can't be told."""
    if not COMMIT:
        return False
    if time.time() - _latest["t"] > KEEP:
        _latest["t"] = time.time()
        try:
            with urllib.request.urlopen(LATEST, timeout=5) as r:
                d = json.loads(r.read())
            made = datetime.fromisoformat(d["commit"]["committer"]["date"].replace("Z", "+00:00")).timestamp()
            _latest.update(sha=d["sha"], made=made)
        except (OSError, ValueError, KeyError) as e:
            LOG.info("the newest Emkay Home could not be looked up: %s", e)
    return bool(_latest["sha"]) and _latest["sha"] != COMMIT and time.time() - _latest["made"] > BUILDING
