"""The house: Emkay Home's own state, the OVOS profile, addresses and the CA."""
import datetime
import hashlib
import ipaddress
import json
import logging
import secrets
import shutil
import socket
import urllib.request
from pathlib import Path

from . import settings

LOG = logging.getLogger("emkay-home")
PROFILE = Path(__file__).parent / "profile"


# --- Emkay Home's own state -------------------------------------------------

def _state_path():
    return settings.DATA / "emkay-home.json"


def load_state():
    try:
        return json.loads(_state_path().read_text())
    except (OSError, ValueError):
        return {}


def save_state(state):
    p = _state_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2))
    tmp.chmod(0o600)
    tmp.replace(p)


def set_password(state, password):
    salt = secrets.token_bytes(16)
    state["password"] = {"salt": salt.hex(), "iterations": 300_000,
                         "hash": hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 300_000).hex()}


def key_fits(key):
    """In the cloud: whether this is the key the house was made with. Without a
    key set, nothing fits: the house stays closed rather than open to anyone."""
    want = settings.KEY_SHA256
    return bool(want) and secrets.compare_digest(hashlib.sha256(str(key).encode()).hexdigest(), want)


def check_password(state, password):
    p = state.get("password")
    if not p:
        return False
    h = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(p["salt"]), p["iterations"]).hex()
    return secrets.compare_digest(h, p["hash"])


# --- OVOS ---------------------------------------------------------------------

def seed_ovos_profile():
    """Emkay's OVOS profile (mycroft.conf, skills.list) into the OVOS config,
    the first time only – after that they are the house's to change.

    And the skills' settings that differ in a house (profile/skills/<id>/
    settings.json), also only where there are none yet: the intercom doesn't
    take messages here, since the house has no speaker – otherwise it would
    show up under "say it on all devices" and count as delivered without
    anyone hearing it (#81). It still sends, and delivers to satellites;
    "Take messages" on its control panel page turns it on for a house that
    has a speaker.

    True if the list of skills was put there now; a house that had one is
    brought along by defaults.py."""
    settings.OVOS_CONFIG.mkdir(parents=True, exist_ok=True)
    first = not (settings.OVOS_CONFIG / "skills.list").exists()
    for name in ("mycroft.conf", "skills.list"):
        dst = settings.OVOS_CONFIG / name
        if not dst.exists() and (PROFILE / name).exists():
            shutil.copy(PROFILE / name, dst)
            LOG.info("seeded %s", dst)
    for src in sorted((PROFILE / "skills").glob("*/settings.json")):
        dst = settings.OVOS_CONFIG / "skills" / src.parent.name / "settings.json"
        if not dst.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(src, dst)
            LOG.info("seeded %s", dst)
    return first


def need(*packages, why="") -> bool:
    """Packages a part of the house needs in its OVOS, on skills.list – also in a house from before that part was
    there. By name: "ovos-skill-home>=0.1.0" is ovos-skill-home. True if one was missing."""
    from . import kept
    lst = settings.OVOS_CONFIG / "skills.list"
    lines = lst.read_text().splitlines() if lst.exists() else []
    there = {kept.name_of(ln) for ln in lines}
    missing = [p for p in packages if kept.name_of(p) not in there]
    if missing:
        lst.write_text("\n".join([*lines, *(p + (f"  # {why}" if why else "") for p in missing)]) + "\n")
    return bool(missing)


def request_restart(container):
    """Ask for one of the house's containers to be restarted. The restarter
    container does it: it alone has Docker, and it restarts only the few
    containers it knows (compose: emkay_home_restarter)."""
    try:
        settings.REQUESTS.mkdir(parents=True, exist_ok=True)
        (settings.REQUESTS / f"restart-{container}").touch()
        LOG.info("asked for %s to be restarted", container)
    except OSError as e:
        LOG.warning("could not ask for %s to be restarted: %s", container, e)


def restart_ovos():
    """ovos_core loads a new language's skills only when it starts."""
    from . import waking
    waking.asleep()
    request_restart("ovos_core")


def set_ovos_lang(lang):
    """The house's language, in the OVOS user config (mycroft.conf)."""
    path = settings.OVOS_CONFIG / "mycroft.conf"
    try:
        conf = json.loads(path.read_text())
    except (OSError, ValueError):
        conf = {}
    changed = conf.get("lang") != lang
    conf["lang"] = lang
    path.write_text(json.dumps(conf, indent=2))
    if changed:
        restart_ovos()


# --- where the house is: its time zone -----------------------------------------
# OVOS says the time in its location's time zone, and without one it is
# Lawrence, Kansas. The machine running the house often knows no better (an
# LXC or a VM on UTC), but the browser that opens the house page does: the
# page sends its time zone once, and the house writes OVOS' location from it
# (with the main city, for the zones of Emkay's languages).

CITIES = {
    "Europe/Copenhagen": ("Copenhagen", "København", "DK", "Danmark", 55.6761, 12.5683),
    "Europe/Berlin": ("Berlin", "Berlin", "DE", "Deutschland", 52.52, 13.405),
    "Europe/Vienna": ("Vienna", "Wien", "AT", "Österreich", 48.2082, 16.3738),
    "Europe/Zurich": ("Zurich", "Zürich", "CH", "Schweiz", 47.3769, 8.5417),
    "Europe/Amsterdam": ("Amsterdam", "Amsterdam", "NL", "Nederland", 52.3676, 4.9041),
    "Europe/Brussels": ("Brussels", "Bruxelles", "BE", "Belgique", 50.8503, 4.3517),
    "Europe/Paris": ("Paris", "Paris", "FR", "France", 48.8566, 2.3522),
    "Europe/Madrid": ("Madrid", "Madrid", "ES", "España", 40.4168, -3.7038),
    "Europe/Rome": ("Rome", "Roma", "IT", "Italia", 41.9028, 12.4964),
    "Europe/Lisbon": ("Lisbon", "Lisboa", "PT", "Portugal", 38.7223, -9.1393),
    "America/Sao_Paulo": ("Sao Paulo", "São Paulo", "BR", "Brasil", -23.5505, -46.6333),
    "Europe/London": ("London", "London", "GB", "United Kingdom", 51.5072, -0.1276),
    "Europe/Stockholm": ("Stockholm", "Stockholm", "SE", "Sverige", 59.3293, 18.0686),
    "Europe/Oslo": ("Oslo", "Oslo", "NO", "Norge", 59.9139, 10.7522),
    "America/New_York": ("New York", "New York", "US", "United States", 40.7128, -74.006),
}


def location_tz():
    """The time zone in the house's OVOS config, or None when it has none of its own."""
    try:
        conf = json.loads((settings.OVOS_CONFIG / "mycroft.conf").read_text())
    except (OSError, ValueError):
        return None
    return (conf.get("location") or {}).get("timezone", {}).get("code")


def set_location(tz):
    """OVOS' location from a time zone (and its main city, when known)."""
    from zoneinfo import ZoneInfo, available_timezones
    if tz not in available_timezones():
        raise ValueError(tz)
    now = datetime.datetime.now(ZoneInfo(tz))
    offset = int(now.utcoffset().total_seconds() * 1000)
    dst = int((now.dst() or datetime.timedelta()).total_seconds() * 1000)
    loc = {"timezone": {"code": tz, "name": tz, "offset": offset - dst, "dstOffset": dst}}
    if tz in CITIES:
        code, name, cc, country, lat, lon = CITIES[tz]
        loc["city"] = {"code": code, "name": name,
                       "state": {"code": "", "name": "", "country": {"code": cc, "name": country}}}
        loc["coordinate"] = {"latitude": lat, "longitude": lon}
    path = settings.OVOS_CONFIG / "mycroft.conf"
    try:
        conf = json.loads(path.read_text())
    except (OSError, ValueError):
        conf = {}
    conf["location"] = loc
    path.write_text(json.dumps(conf, indent=2))
    restart_ovos()


# --- addresses ----------------------------------------------------------------

def address():
    """Where the Emkays reach the house: its address in the cloud, or on the LAN."""
    return settings.ADDRESS if settings.CLOUD and settings.ADDRESS else lan_ip()


def lan_ip():
    """This machine's address on the LAN (nothing is sent)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 9))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def is_loopback(host):
    if host in ("localhost", "localhost.localdomain"):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def reached_by(host):
    """The house's own address, for a device on the network: the name it was opened by. Not a loopback name;
    and Home Assistant may be opened from outside, by a name that isn't the house's."""
    if is_loopback(host) or (settings.SUPERVISOR_TOKEN and not may_have_certificate(host)):
        return address()
    return host


def is_ours(host):
    """Is this a name or address the house has a certificate for?"""
    return bool(host) and not is_loopback(host) and (may_have_certificate(host) or host == address())


def may_have_certificate(name):
    """Whether Caddy may make a certificate for this name (its on-demand "ask"):
    the house's own addresses and names, never a public one."""
    name = (name or "").strip().lower().rstrip(".")
    if not name:
        return False
    try:
        ip = ipaddress.ip_address(name.strip("[]"))
        return ip.is_private or ip.is_loopback or ip.is_link_local
    except ValueError:
        pass
    if name in settings.EXTRA_NAMES:
        return True
    if "." not in name:
        return True
    return name.endswith((".local", ".lan", ".home.arpa", ".internal", ".home"))


# --- the house's certificate authority ----------------------------------------

_ca_cache = None


def ca_pem():
    """The house's root certificate, as Caddy serves it at /ca.crt. emkay-home
    never sees Caddy's storage (where the CA's key is)."""
    global _ca_cache
    if settings.CLOUD:      # its certificate is one everybody trusts already
        return None
    if _ca_cache is None:
        try:
            with urllib.request.urlopen(settings.CA_URL, timeout=3) as r:
                pem = r.read()
            if pem.startswith(b"-----BEGIN CERTIFICATE-----"):
                _ca_cache = pem
        except OSError:
            pass
    return _ca_cache


def ca_fingerprint(pem):
    """SHA-256 fingerprint as phones show it (AA:BB:…), to compare by eye."""
    import base64
    body = b"".join(l for l in pem.splitlines() if l and not l.startswith(b"-----"))
    der = base64.b64decode(body)
    return ":".join(f"{b:02X}" for b in hashlib.sha256(der).digest())
