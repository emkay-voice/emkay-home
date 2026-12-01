"""Emkay itself, served from the house (emkay-voice/emkay#30) – and Emkay
Blocks beside it (emkay-voice/blocks#51).

Emkay is a static site. Every deploy of app.emkay.ai is also published as
one download, the release "site" of emkay-voice/emkay: emkay-site.tar.gz,
its .sha256, and emkay-site.json (the site's build.json). The house fetches
it on the first start and then once a day if there is a newer build, and
Caddy serves it at https://<house>/emkay/ – so a phone paired with the house
loads Emkay from the house too, not from the internet.

Emkay Blocks is published the same way (the release "site" of
emkay-voice/blocks: blocks-site.*) and served at https://<house>/blocks/.
From there, Blocks and the Emkay it runs are on the house's own address,
next to the Emkay you paired – so they share its pairing, and Blocks can
show the house's rooms, devices and scenes (/api/home). From
blocks.emkay.ai a browser keeps them apart.

On disk (the emkay_site volume, read-only for Caddy):

    /emkay-site/current -> 3f2a9c1-412             what Caddy serves at /emkay/
    /emkay-site/3f2a9c1-412/index.html …           one build (commit-build)
    /emkay-site/blocks/current -> 8d0e2b7-96       … and at /blocks/
    /emkay-site/blocks/8d0e2b7-96/index.html …

A new build is unpacked next to the old one and `current` is switched in one
step, so Caddy never serves half a site.
"""
import asyncio
import hashlib
import json
import logging
import os
import shutil
import tarfile
import time
import urllib.request

from . import settings

LOG = logging.getLogger("emkay-home")


class Site:
    """One static site the house fetches and serves: its newest build, kept up to date."""

    def __init__(self, name, asset, url, root, keep=()):
        self.name, self.asset, self.url, self.root, self.keep = name, asset, url, root, set(keep)
        self.status = {"state": "idle", "progress": None, "error": None, "checked": None}
        self._lock = asyncio.Lock()

    def installed(self):
        """The build.json of the build the house serves, or None."""
        try:
            return json.loads((self.root / "current" / "build.json").read_text())
        except (OSError, ValueError):
            return None

    def _update_blocking(self, force=False):
        base = self.url.rstrip("/") + "/"
        with _get(base + f"{self.asset}.json") as r:
            remote = json.loads(r.read())
        self.status["checked"] = time.time()
        local = self.installed()
        if local and not force and _name(local) == _name(remote):
            LOG.info("%s %s is the newest", self.name, _name(local))
            return False

        with _get(base + f"{self.asset}.tar.gz.sha256") as r:
            want = r.read().decode().split()[0].lower()

        root = self.root
        root.mkdir(parents=True, exist_ok=True)
        tmp = root / ".download.tar.gz"
        LOG.info("downloading %s %s", self.name, _name(remote))
        self.status.update(state="downloading", progress=0)
        h = hashlib.sha256()
        with _get(base + f"{self.asset}.tar.gz", timeout=60) as r, open(tmp, "wb") as f:
            total = int(r.headers.get("Content-Length") or 0)
            done = 0
            while chunk := r.read(1 << 20):
                f.write(chunk)
                h.update(chunk)
                done += len(chunk)
                self.status["progress"] = round(done / total, 3) if total else None
        if h.hexdigest() != want:
            tmp.unlink(missing_ok=True)
            raise RuntimeError("the download doesn't match its checksum")

        self.status.update(state="unpacking", progress=None)
        name = _name(remote)
        work = root / f".{name}.tmp"
        shutil.rmtree(work, ignore_errors=True)
        with tarfile.open(tmp) as t:
            t.extractall(work, filter="data")
        tmp.unlink(missing_ok=True)
        if not (work / "index.html").exists():
            shutil.rmtree(work, ignore_errors=True)
            raise RuntimeError("the download has no index.html")
        dest = root / name
        shutil.rmtree(dest, ignore_errors=True)
        work.rename(dest)

        # switch in one step, then tidy up the old builds (not another site's folder)
        link = root / ".current.tmp"
        link.unlink(missing_ok=True)
        link.symlink_to(name)
        os.replace(link, root / "current")
        for old in root.iterdir():
            if (old.is_dir() and not old.is_symlink() and old.name != name
                    and old.name not in self.keep and not old.name.startswith(".")):
                shutil.rmtree(old, ignore_errors=True)
        LOG.info("%s %s is served from the house", self.name, name)
        return True

    async def update(self, force=False):
        """Fetch the newest build if it is newer than the one the house has."""
        if self._lock.locked():
            return
        async with self._lock:
            self.status.update(state="checking", progress=None, error=None)
            try:
                await asyncio.to_thread(self._update_blocking, force)
                self.status.update(state="idle", progress=None)
            except Exception as e:   # the house works without it (app.emkay.ai, blocks.emkay.ai)
                LOG.warning("could not update %s: %s", self.name, e)
                self.status.update(state="error", progress=None, error=str(e))

    def state(self):
        b = self.installed()
        return {"installed": {k: b.get(k) for k in ("version", "build", "commit", "built")} if b else None,
                **self.status}


EMKAY = Site("Emkay", "emkay-site", settings.SITE_URL, settings.SITE_DIR, keep=("blocks",))
BLOCKS = Site("Emkay Blocks", "blocks-site", settings.BLOCKS_SITE_URL, settings.SITE_DIR / "blocks")


def installed():
    """The build.json of the Emkay the house serves, or None."""
    return EMKAY.installed()


def serving_from_house():
    return settings.EMKAY_URL in ("", "house") and installed() is not None


def emkay_url(host):
    """Where a paired phone opens Emkay."""
    if serving_from_house():
        port = "" if settings.HTTPS_PORT == 443 else f":{settings.HTTPS_PORT}"
        return f"https://{host}{port}/emkay/"
    return settings.EMKAY_URL if settings.EMKAY_URL not in ("", "house") else "https://app.emkay.ai/"


def _get(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": "emkay-home"})
    return urllib.request.urlopen(req, timeout=timeout)


def _name(build):
    return f"{str(build.get('commit', 'unknown'))[:12]}-{build.get('build', 'local')}"


async def update(force=False):
    """Fetch the newest Emkay and Emkay Blocks, if they are newer than the house's."""
    await EMKAY.update(force)
    await BLOCKS.update(force)


async def keep_updated():
    """On the first start, then once a day. Blocks only with Emkay from the
    house: it needs the pairing of an Emkay on the same address."""
    if settings.EMKAY_URL not in ("", "house"):
        return
    while True:
        await update()
        await asyncio.sleep(settings.SITE_CHECK_HOURS * 3600)


def status():
    return {
        "mode": "house" if settings.EMKAY_URL in ("", "house") else "url",
        "serving": serving_from_house(),
        **EMKAY.state(),
        "blocks": BLOCKS.state() if settings.EMKAY_URL in ("", "house") else None,
    }
