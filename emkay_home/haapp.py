"""What is only there when the house is a Home Assistant app: its settings in Home Assistant.

The house's own settings are on its page. In Home Assistant are only those that
are needed before it runs (the ports, its names: rootfs/etc/cont-init.d) and a
way in when the password is forgotten: a new one is written in the app's
settings, taken when the app starts, and taken out of the settings again.
"""
import json
import logging
import urllib.request
from pathlib import Path

from . import house, settings

LOG = logging.getLogger("emkay-home")
OPTIONS = Path("/data/options.json")
SUPERVISOR = "http://supervisor/addons/self/options"


def new_password() -> None:
    """The password from the app's settings, if there is one."""
    if not settings.SUPERVISOR_TOKEN:
        return
    try:
        options = json.loads(OPTIONS.read_text())
    except (OSError, ValueError):
        return
    pw = str(options.get("new_password") or "")
    if not pw:
        return
    st = house.load_state()
    if len(pw) < 6:
        LOG.warning("the new password in Home Assistant is too short: at least 6 characters")
    elif not st.get("password"):
        LOG.warning("the house isn't set up yet: its password is chosen on the house page")
    elif not house.check_password(st, pw):
        house.set_password(st, pw)
        house.save_state(st)
        LOG.info("the house has the new password from Home Assistant")
    # not left lying there, and not set again at the next start
    body = json.dumps({"options": {k: v for k, v in options.items() if k != "new_password"}}).encode()
    try:
        urllib.request.urlopen(urllib.request.Request(SUPERVISOR, data=body, headers={
            "Authorization": f"Bearer {settings.SUPERVISOR_TOKEN}", "Content-Type": "application/json"}), timeout=10).close()
    except OSError as e:
        LOG.warning("the new password is still in the app's settings in Home Assistant; take it out there: %s", e)
