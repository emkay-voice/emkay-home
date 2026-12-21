"""The house's control panel: ovos-control-panel as it is, with one thing let through.

    python -m emkay_home.panelrun

Its store is the house's own (webui.stores in panel/system.conf): the Emkay store
with only what fits this house (app.py, Store). That is on this machine, over
http, and the panel takes only https for a store. An address on the machine
itself never crosses the network, so it is let through here.
"""
import re


def main():
    from ovos_webui import stores
    stores._URL = re.compile(r"^(?:https://[^\s/]+|http://127\.0\.0\.1:\d+/)\S*$")
    from ovos_webui.service import main as panel
    return panel()


if __name__ == "__main__":
    main()
