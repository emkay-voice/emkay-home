#!/usr/bin/env python3
"""Make emkay_home/profile/skills.list from Emkay's own requirements.

The house runs the same skills as Emkay in the browser (app.emkay.ai), so
the two stay alike: this reads Emkay's requirements/browser.txt (from a
checkout, or from GitHub at a ref) and keeps the skills, media providers
and pipeline plugins. What ovos_core already has (ovos-core[plugins]), the
browser's own parts (GUI, audio, speech servers) and the skills that only
make sense in a browser are left out.

    python tools/sync_profile.py                    # emkay-voice/emkay, main
    python tools/sync_profile.py --ref v0.3.0
    python tools/sync_profile.py --dir ../emkay/requirements
"""
import argparse
import re
import sys
import urllib.request
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "emkay_home" / "profile" / "skills.list"
RAW = "https://raw.githubusercontent.com/emkay-voice/emkay/{ref}/requirements/{name}"
#: Emkay's lists: browser.txt, and the skills installed without their
#: dependencies in the browser (Wikipedia, spelling, naptime …) – the house
#: installs those normally
LISTS = ("browser.txt", "browser-nodeps.txt")

#: what the house keeps from Emkay's list
KEEP = re.compile(r"^(ovos-core\[skills|ovos-skill-|ovos-media-provider-|ovos-adventure-plugin-|ovos-teacher-core"
                  r"|ovos-common-[a-z-]+-pipeline-plugin)")
#: browser-only: the page does what these ask for (full screen) – a house
#: has no page of its own; and what belongs to the Emkay itself, not the
#: house: My Emkay (the house is nobody's), listening to the room, the games
#: and the screensaver (played and shown at the Emkay's screen), and the
#: media providers that borrow from the house or ask through the page's own
#: link to Home Assistant (the house lends its music itself)
BROWSER_ONLY = {
    "ovos-skill-kiosk",
    "ovos-skill-homescreen",
    "ovos-skill-my-devices",
    "ovos-skill-autovolume",
    "ovos-skill-inside-voice",
    "ovos-skill-ludo",
    "ovos-skill-yatzy",
    "ovos-skill-drawing",
    "ovos-skill-hygge",
    "ovos-media-provider-ha-music",
}
#: what the house adds: Emkay's network log for an ordinary OVOS, so
#: ovos-skill-guardian can say what the house's OVOS reached on the internet
#: (in the browser, the page keeps that log itself); the intercom, which a
#: browser can't run but a real OVOS can; and the MIDI instrument karaoke and
#: the jam band play on (KEEP doesn't take PHAL plugins); and the home's
#: buttons (ovos-skill-home-panel), since the house always has a home – an
#: Emkay only gets them once it borrows the house's (emkay's house_home.py).
#: ovos-skill-home is in Emkay's own list now, so it is no longer added here.
#: And how fast the house's connection is, which a browser can't measure; and
#: plans for later, which a closed tab can't keep (deliver.py says them on an Emkay); and
#: Build Buddy with LEGO's and IKEA's instructions, which a browser can't read –
#: the Emkays borrow them (peers.py) – with Bricks, which hands over to it
HOUSE_ONLY = ["ovos-network-log", "ovos-skill-intercom", "ovos-phal-plugin-midi", "ovos-skill-home-panel",
              "ovos-skill-speedtest", "ovos-skill-bricks", "ovos-skill-build-buddy[pages]>=0.1.0a2",
              "ovos-build-buddy-plugin-lego", "ovos-build-buddy-plugin-ikea>=0.1.0a2",
              "ovos-skill-when>=0.1.0a10"]

#: the first version that does here what the house needs of it: ovos-skill-store asks the house, and installs nothing
AT_LEAST = {"ovos-skill-store": "0.2.0", "ovos-media-provider-peer": "0.3.0"}

#: the first version that does here what the house needs of it: ovos-skill-store asks the house, and installs nothing
AT_LEAST = {"ovos-skill-store": "0.2.0", "ovos-media-provider-peer": "0.3.0"}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--ref", default="main")
    p.add_argument("--dir", help="a checkout's requirements/ folder")
    a = p.parse_args()
    texts = []
    for name in LISTS:
        if a.dir:
            texts.append(Path(a.dir, name).read_text())
        else:
            texts.append(urllib.request.urlopen(RAW.format(ref=a.ref, name=name), timeout=30).read().decode())
    source = a.dir or f"emkay-voice/emkay/{a.ref}/requirements"
    text = "\n".join(texts)

    keep = []
    for line in text.splitlines():
        req = line.split("#", 1)[0].strip()
        name = re.split(r"[<>=!~\[ ;]", req, maxsplit=1)[0]
        if req and KEEP.match(req) and name not in BROWSER_ONLY:
            keep.append(f"{name}>={AT_LEAST[name]}" if name in AT_LEAST else req)
    here = {re.split(r"[<>=!~\[ ;]", req, maxsplit=1)[0] for req in keep}
    keep += [req for req in HOUSE_ONLY if re.split(r"[<>=!~\[ ;]", req, maxsplit=1)[0] not in here]

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(
        "# Emkay's skills, for the house (ovos_core installs these at start).\n"
        f"# Made by tools/sync_profile.py from {source} ({', '.join(LISTS)})\n"
        "# – edit Emkay's list, not this one. Left out here: "
        + ", ".join(sorted(BROWSER_ONLY)) + " (browser-only). Added: "
        + ", ".join(HOUSE_ONLY) + ".\n"
        + "\n".join(keep) + "\n")
    print(f"{OUT}: {len(keep)} lines", file=sys.stderr)


if __name__ == "__main__":
    main()
