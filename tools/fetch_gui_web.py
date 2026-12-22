#!/usr/bin/env python3
"""Fetch ovos-gui-web's library build into emkay_home/web/gui-web/.

ovos-gui-web (emkay-voice/ovos-gui-web, Apache-2.0) draws the house page: its
settings shell with no face (mountPages, createSettings) shows the house's
pages of its control panel, as an Emkay's ⚙ does (emkay-home#92). The house
takes a pinned release, checks its sha256 and serves it itself, as Emkay does
(tools/fetch_gui_web.py there). The images run this when they are built.

Usage: python tools/fetch_gui_web.py [dest]
"""
import hashlib
import io
import pathlib
import shutil
import sys
import tarfile
import urllib.request

RELEASE = "v0.2.0a77"
SHA256 = "27e70af2f755b1c25f655f4b9f9df1479542c41143204020d0be3e2771526a50"
URL = f"https://github.com/emkay-voice/ovos-gui-web/releases/download/{RELEASE}/ovos-gui-web.tar.gz"
REPO = pathlib.Path(__file__).resolve().parent.parent


def main():
    dest = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else REPO / "emkay_home/web/gui-web"
    stamp = dest / ".release"
    if stamp.exists() and stamp.read_text().strip() == RELEASE:
        print(f"gui-web: {RELEASE} already in {dest}")
        return
    with urllib.request.urlopen(URL) as answer:
        blob = answer.read()
    got = hashlib.sha256(blob).hexdigest()
    if got != SHA256:
        sys.exit(f"gui-web: {URL} has sha256 {got}, expected {SHA256}")
    shutil.rmtree(dest, ignore_errors=True)
    dest.mkdir(parents=True)
    with tarfile.open(fileobj=io.BytesIO(blob)) as tar:
        # the library only: the page needs its .js and .css (and their licence), not its Python package
        members = [m for m in tar.getmembers() if not m.name.lstrip("./").startswith("python")]
        tar.extractall(dest, members=members, filter="data")
    stamp.write_text(RELEASE + "\n")
    size = sum(p.stat().st_size for p in dest.rglob("*") if p.is_file())
    print(f"gui-web: {RELEASE} -> {dest} ({size / 1e3:.0f} KB)")


if __name__ == "__main__":
    main()
