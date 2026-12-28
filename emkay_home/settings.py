"""Where things are, from the environment (set in compose/docker-compose.yml)."""
import os
from pathlib import Path


def _int(name, default):
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


#: Emkay Home's own state: the house password and the chosen language.
DATA = Path(os.environ.get("EMKAY_HOME_DATA", "/data"))
#: The OVOS user config (~/.config/mycroft of the ovos_core container).
OVOS_CONFIG = Path(os.environ.get("EMKAY_HOME_OVOS_CONFIG", "/ovos-config"))
#: The same folder, as the house's OVOS (ovos_core) sees it – for paths written into skills.list
OVOS_CONFIG_IN_OVOS = os.environ.get("EMKAY_HOME_OVOS_CONFIG_IN_OVOS", "/home/ovos/.config/mycroft")
#: What the skills remember, and OVOS' plans and reminders (~/.local/share/mycroft and ~/.local/state/mycroft
#: of ovos_core): only read here, when the house moves (move.py)
OVOS_SHARE = Path(os.environ.get("EMKAY_HOME_OVOS_SHARE", "/ovos-share"))
OVOS_DATA = Path(os.environ.get("EMKAY_HOME_OVOS_DATA", "/ovos-data"))
OVOS_STATE = Path(os.environ.get("EMKAY_HOME_OVOS_STATE", "/ovos-state"))
#: Where emkay_home leaves requests for the restarter (compose: emkay_home_restarter),
#: e.g. "restart-ovos_core" after the language changed.
REQUESTS = Path(os.environ.get("EMKAY_HOME_REQUESTS", "/requests"))

#: The speech containers' own config (emkay_home_speech volume): speech.py
#: writes it, emkay_home_stt / emkay_home_tts read it.
SPEECH_CONFIG = Path(os.environ.get("EMKAY_HOME_SPEECH", "/speech"))
#: Where they listen (localhost; Caddy serves them at /speech/stt/, /speech/tts/).
STT_PORT = _int("STT_PORT", 8590)
TTS_PORT = _int("TTS_PORT", 8591)

#: The house is a Home Assistant app: Home Assistant shows the house page itself too, in its
#: side menu (ingress; Caddy, ha-addon/emkay_home/rootfs/etc/caddy/ingress.caddy)
SUPERVISOR_TOKEN = os.environ.get("SUPERVISOR_TOKEN", "")
#: Home Assistant's own Whisper and Piper (speech.py): its apps reach each other
#: by name, so they are looked for when the house is one of them. host:port, or "".
_APP = bool(SUPERVISOR_TOKEN)
HA_WHISPER = os.environ.get("EMKAY_HOME_HA_WHISPER", "core-whisper:10300" if _APP else "")
HA_PIPER = os.environ.get("EMKAY_HOME_HA_PIPER", "core-piper:10200" if _APP else "")

#: The house's personas (~/.config/ovos_persona of ovos_core, the ovos_persona
#: volume): assistant.py writes the house's assistant there when it is turned on.
PERSONA_DIR = Path(os.environ.get("EMKAY_HOME_PERSONAS", "/ovos-persona"))
#: Where an Ollama in the house listens (compose/assistant.yml: localhost only).
OLLAMA_URL = os.environ.get("EMKAY_HOME_OLLAMA", "http://127.0.0.1:11434").rstrip("/")

#: Where the house stands: at home, or on a rented server on the internet
#: (cloud/README.md). There, anyone can knock: the first start wants the key
#: the house was made with, and the house doesn't look around on a network
#: that belongs to others.
CLOUD = os.environ.get("EMKAY_HOME_WHERE", "home").strip().lower() == "cloud"
#: Its address there: a public IP address, or a name.
ADDRESS = os.environ.get("EMKAY_HOME_ADDRESS", "").strip().lower()
#: SHA-256 of the key for the first start (hex). The key itself is only in the link its owner has.
KEY_SHA256 = os.environ.get("EMKAY_HOME_KEY_SHA256", "").strip().lower()
#: The shortest password: anyone on the internet may guess at one in the cloud.
PASSWORD_MIN = 10 if CLOUD else 6

#: Where the page listens; only Caddy talks to it.
LISTEN_HOST = os.environ.get("EMKAY_HOME_LISTEN", "127.0.0.1")
LISTEN_PORT = _int("EMKAY_HOME_PORT", 8099)

#: The ports Caddy serves the house on (the QR code and the pairing link use them).
HTTP_PORT = _int("HTTP_PORT", 80)
HTTPS_PORT = _int("HTTPS_PORT", 443)

#: The root of the house's own CA ("tls internal"), as Caddy serves it.
CA_URL = os.environ.get("EMKAY_HOME_CA_URL", f"http://127.0.0.1:{HTTP_PORT}/ca.crt")

#: The OpenVoiceOS control panel, as Caddy serves it (https, its own port).
PANEL_PORT = _int("PANEL_PORT", 8500)

#: The house's OpenVoiceOS message bus, where the control panel's Emkays
#: page is answered (panelpage.py).
BUS_HOST = os.environ.get("EMKAY_HOME_BUS_HOST", "127.0.0.1")
BUS_PORT = _int("EMKAY_HOME_BUS_PORT", 8181)

#: hivemind-core, behind Caddy at /hivemind.
HIVEMIND_PORT = _int("HIVEMIND_PORT", 5678)
HIVEMIND_PATH = "/hivemind"

#: The Emkay a paired phone opens: "house" (the default) serves Emkay from
#: the house at /emkay/ (emkay-voice/emkay#30) – app.emkay.ai until it has
#: been downloaded; or a URL, e.g. https://app.emkay.ai/, to always use that.
EMKAY_URL = os.environ.get("EMKAY_URL", "house").strip()
#: Where Emkay's site is kept (the emkay_site volume; Caddy serves it).
SITE_DIR = Path(os.environ.get("EMKAY_HOME_SITE", "/emkay-site"))
#: Where it comes from: the release "site" of emkay-voice/emkay, the newest
#: build of app.emkay.ai.
SITE_URL = os.environ.get("EMKAY_SITE_URL", "https://github.com/emkay-voice/emkay/releases/download/site/")
#: How often to look for a newer Emkay.
#: Where the house fetches Emkay Blocks from (blocks-site.json / .tar.gz / .sha256), served at /blocks/.
BLOCKS_SITE_URL = os.environ.get("EMKAY_BLOCKS_SITE_URL", "https://github.com/emkay-voice/blocks/releases/download/site/")
SITE_CHECK_HOURS = _int("EMKAY_SITE_CHECK_HOURS", 24)

#: Extra names the house may get a certificate for, besides LAN addresses,
#: *.local, *.lan, *.home.arpa, *.internal and names without a dot.
EXTRA_NAMES = {n.strip().lower() for n in os.environ.get("EMKAY_HOME_NAMES", "").split(",") if n.strip()}

#: How long a QR code works.
INVITE_SECONDS = _int("EMKAY_HOME_INVITE_SECONDS", 600)

#: Emkay's languages (OVOS languages with ≥80 % translation, plus Swedish –
#: emkay-voice/design's languages.json) – the same as Emkay's site, so the
#: house and the devices speak alike. Each has its texts in
#: emkay_home/locale/<lang>/. Norwegian (nb-no) has its texts too, and joins
#: here when Emkay does – once OVOS' skills speak it (emkay-voice/design#3).
LANGS = {
    "en-us": "English", "da-dk": "Dansk", "de-de": "Deutsch",
    "es-es": "Español", "ca-es": "Català", "gl-es": "Galego", "eu-es": "Euskara",
    "fr-fr": "Français", "it-it": "Italiano", "nl-nl": "Nederlands",
    "pt-pt": "Português (Portugal)", "pt-br": "Português (Brasil)",
    "sv-se": "Svenska",
}
