"""Which Emkay Home this is, and whether there is a newer one (About Emkay Home).

The image is built with the commit it is made from (EMKAY_HOME_COMMIT,
image.yml); built on the machine itself or as the Home Assistant add-on
it has none, and only the version is told – Home Assistant looks after updates there.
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


def version() -> str:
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
