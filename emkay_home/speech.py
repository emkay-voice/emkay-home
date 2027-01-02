"""Speech: on the devices (the default) – each Emkay itself, be it a phone,
a tablet, a PC browser or a TV – or in the house.

Every Emkay can do speech itself, in the browser. On a strong machine the
house can do it for all of them instead – better and faster than a phone –
with OpenVoiceOS' own servers (the emkay_home_stt and emkay_home_tts
containers, image speech/). OpenVoiceOS' ovos-stt-plugin-onnx-asr hears,
with a model of its own for each language; OpenVoiceOS' phoonnx speaks, with
the same voices as Emkay: Emkay (Miro), Emkayla (Dii) or a free voice. Caddy serves them
at /speech/stt/ and /speech/tts/, for the paired Emkays only (SpeechAuth in
app.py: their HiveMind key).

Which model hears which language is the plugin's choice (its per-language
registry), except where the house knows better (LANG2MODEL, from
docs/danish-speech.md). The choice on the house page is one line: on the
devices or in the house; the house suggests which from the machine. Written
to the speech containers' own config (the emkay_home_speech volume, their
~/.config/mycroft), and they are restarted to pick it up – the house's OVOS
config is left alone.

As a Home Assistant app the house may find Home Assistant's own Whisper and
Piper beside it. They can hear and speak for it instead, each by itself
(ovos-stt-plugin-wyoming and ovos-tts-plugin-wyoming, in the same servers), when someone says so: the house's
own is what is suggested where it has been measured to hear better.
"""
import json
import logging
import os
import threading
import time
import urllib.request
from pathlib import Path

from . import house, settings

LOG = logging.getLogger("emkay-home")

#: The STT plugin of the house: OpenVoiceOS' onnx-asr (no torch, a model per
#: language, each loaded the first time it is needed).
STT_PLUGIN = "ovos-stt-plugin-onnx-asr"

#: Where the house knows a better model than the plugin's own default, and
#: what it is called on the house page. Measured in docs/danish-speech.md:
#: for Danish the plugin's default (Parakeet v3) gets 30 % of the words
#: wrong, NVIDIA's Danish Parakeet 11 %, and is faster.
LANG2MODEL = {
    "da": "OpenVoiceOS/nvidia-parakeet-rnnt-110m-da-dk-onnx",
}
MODEL_NAMES = {
    "OpenVoiceOS/nvidia-parakeet-rnnt-110m-da-dk-onnx": "NVIDIA Parakeet, Danish",
}

#: How many words of a hundred are heard wrong, on real speech (docs/danish-speech.md):
#: the house's own, and Whisper's models
WRONG = {"da": {"own": 11, "small": 34, "medium": 20, "large-v3-turbo": 13, "turbo": 13}}

#: The house's voice, when speech is in the house: who speaks, chosen on the
#: house page for the whole house - Emkay, Emkayla or a free voice - as in
#: Emkay itself (emkay-voice/emkay, py/emkay_mobile/phoonnx_voices.py; keep
#: the two the same). Emkay is Miro and Emkayla is Dii, OpenVoiceOS' own man
#: and woman, CC BY-NC-ND 4.0: free to use, but a business has to ask
#: TigreGotico. Where one of them has no voice, the free voice speaks.
TTS_PLUGIN = "ovos-tts-plugin-phoonnx"
WHO = {
    "emkay": {
        "da": "OpenVoiceOS/phoonnx_da-DK_miro_espeak", "en": "OpenVoiceOS/pipertts_en-GB_miro",
        "en-us": "OpenVoiceOS/pipertts_en-US_miro", "de": "OpenVoiceOS/pipertts_de-DE_miro",
        "es": "OpenVoiceOS/pipertts_es-ES_miro", "fr": "OpenVoiceOS/pipertts_fr-FR_miro",
        "it": "OpenVoiceOS/pipertts_it-IT_miro", "nl": "OpenVoiceOS/pipertts_nl-NL_miro",
        "pt": "OpenVoiceOS/pipertts_pt-PT_miro", "pt-br": "OpenVoiceOS/pipertts_pt-BR_miro",
        "ca": "OpenVoiceOS/phoonnx_ca_miro_espeak", "eu": "OpenVoiceOS/phoonnx_eu-ES_miro_espeak",
        "gl": "OpenVoiceOS/phoonnx_gl-ES_miro_unicode", "sv": "OpenVoiceOS/phoonnx_sv-SE_miro_espeak",
    },
    "emkayla": {
        "en": "OpenVoiceOS/pipertts_en-GB_dii", "en-us": "OpenVoiceOS/pipertts_en-GB_dii",
        "de": "OpenVoiceOS/pipertts_de-DE_dii", "es": "OpenVoiceOS/phoonnx_es-ES_dii_espeak",
        "it": "OpenVoiceOS/pipertts_it-IT_dii", "nl": "OpenVoiceOS/pipertts_nl-NL_dii",
        "pt": "OpenVoiceOS/pipertts_pt-PT_dii", "pt-br": "OpenVoiceOS/pipertts_pt-BR_dii",
        "eu": "OpenVoiceOS/phoonnx_eu-ES_dii_espeak",
    },
}
#: the free voices, with their licences (the voices' own model cards)
FREE = {
    "da": ("piper/da_DK-talesyntese-medium", "CC0"), "en": ("piper/en_US-joe-medium-v2", "CC0"),
    "de": ("piper/de_DE-thorsten-medium-v2", "CC0"), "es": ("piper/es_ES-davefx-medium-v2", "CC0"),
    "fr": ("piper/fr_FR-upmc-medium", "CC BY-SA 4.0"), "it": ("piper_community/kirys79/it-IT_Giorgio", "CC BY 4.0"),
    "nl": ("piper/nl_NL-pim-medium-v2", "CC0"), "pt": ("piper/pt_PT-tugão-medium-v2", "CC0"),
    "pt-br": ("piper/pt_BR-faber-medium-v2", "CC0"), "ca": ("hitz/ca_pau-vits", "Apache-2.0"),
    "eu": ("piper_community/itzune/eu-antton-medium-v2", "CC BY 4.0"), "gl": ("proxectonos/brais", "MIT"),
    "sv": ("piper/sv_SE-nst-medium", "CC0"), "no": ("piper/no_NO-talesyntese-medium-v2", "CC0"),
    "nb": ("piper/no_NO-talesyntese-medium-v2", "CC0"),
}
#: who speaks, in a voice with more than one
SPEAKERS = {"piper/fr_FR-upmc-medium": "pierre"}
#: Danish Miro talks too fast: each sound 1.3 times as long, as in Emkay
PACE = {"OpenVoiceOS/phoonnx_da-DK_miro_espeak": 1.3}
NAMES = {"emkay": "Emkay: Miro", "emkayla": "Emkayla: Dii"}
NC_ND = "CC BY-NC-ND 4.0"

#: Home Assistant's Piper (Wyoming) has Piper's own voices, not phoonnx': the
#: one for the house's language when it speaks for the house
HA_VOICES = {
    "en-us": "en_US-joe-medium", "en-gb": "en_US-joe-medium", "da-dk": "da_DK-talesyntese-medium",
    "de-de": "de_DE-thorsten-medium", "es-es": "es_ES-davefx-medium", "fr-fr": "fr_FR-siwis-medium",
    "it-it": "it_IT-paola-medium", "nl-nl": "nl_NL-pim-medium", "pt-pt": "pt_PT-tugão-medium",
    "pt-br": "pt_BR-faber-medium", "ca-es": "ca_ES-upc_ona-medium", "eu-es": "eu_ES-antton-medium",
    "sv-se": "sv_SE-nst-medium", "nb-no": "no_NO-talesyntese-medium",
}


def _lookup(table, lang):
    lang = (lang or "en-us").lower().replace("_", "-")
    return table.get(lang) or table.get(lang.split("-")[0])


def voices_of(who):
    """{language: voice} for who speaks: Emkay speaks where Emkayla has no voice, the free voice where neither has."""
    free = {k: v for k, (v, _) in FREE.items()}
    return free if who == "free" else {**free, **WHO["emkay"], **WHO.get(who, {})}


def licence(voice):
    if voice.startswith("OpenVoiceOS/"):
        return NC_ND
    return next((lic for v, lic in FREE.values() if v == voice), "")


def who():
    """Who speaks for the house: "emkay", "emkayla" or "free"."""
    chosen = (house.load_state().get("speech") or {}).get("who")
    return chosen if chosen in ("emkay", "emkayla", "free") else "emkay"


def voices(lang):
    """Who can speak the house's language, for the house page: [{"id", "name"}], who speaks now first.
    The name carries the voice and its licence."""
    out = []
    for name in ("emkay", "emkayla", "free"):
        if name == "emkayla" and not _lookup(WHO["emkayla"], lang):
            continue
        voice = _lookup(voices_of(name), lang)
        if not voice:
            continue
        short = voice.split("/")[-1]
        label = f"{NAMES[name]} ({licence(voice)})" if name in NAMES and voice.startswith("OpenVoiceOS/") \
            else f"{short} ({licence(voice)})"
        out.append({"id": name, "name": label})
    now = who()
    out.sort(key=lambda v: v["id"] != now)
    return out


def voice_for(lang):
    """The house's voice for a language: who was chosen on the house page, in that language."""
    return _lookup(voices_of(who()), lang)


def tts_config(lang):
    """phoonnx' settings for the speech container: the voice of every language for who speaks
    (an Emkay may ask in another language than the house's), and Danish Miro a little slower.
    No "voice": it would speak every language with that one. phoonnx has one length_scale for
    all voices, so a Danish house slows the odd sentence in another language too."""
    voices = voices_of(who())
    conf = {"lang2voice": voices}
    if voice_for(lang) in PACE:
        conf["length_scale"] = PACE[voice_for(lang)]
    speaker = SPEAKERS.get(voice_for(lang))
    if speaker:
        conf["speaker"] = speaker
    return conf


# --- the machine ----------------------------------------------------------------

def _cgroup_mem_gb():
    try:
        v = Path("/sys/fs/cgroup/memory.max").read_text().strip()
        return None if v == "max" else int(v) / 2**30
    except (OSError, ValueError):
        return None


def hardware():
    """What the house runs on, as far as this container can see: cores (an
    LXC's limit included), memory, and an NVIDIA GPU."""
    try:
        cores = len(os.sched_getaffinity(0))
    except AttributeError:
        cores = os.cpu_count() or 1
    mem = None
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemTotal:"):
                mem = int(line.split()[1]) / 2**20
                break
    except (OSError, ValueError):
        pass
    limit = _cgroup_mem_gb()
    if limit and (mem is None or limit < mem):
        mem = limit
    return {"cores": cores, "mem_gb": round(mem, 1) if mem else None,
            "gpu": Path("/dev/nvidia0").exists()}


def preset(hw):
    """Where the house suggests speech should be on this machine. The house's
    models need little (NVIDIA's Danish Parakeet: 0.7 GB, a fifth of a
    second a command on four cores), so a machine with a few cores and
    memory to spare does better than a phone."""
    cores, mem = hw["cores"], hw["mem_gb"] or 0
    return {"where": "house" if cores >= 2 and mem >= 4 else "phones"}


# --- Home Assistant's Whisper and Piper ------------------------------------------

STT_WYOMING, TTS_WYOMING = "ovos-stt-plugin-wyoming", "ovos-tts-plugin-wyoming"
#: what was found the last time: "hears" and "speaks" -> what the server says it has
_ha = {"hears": None, "speaks": None}


def _at(address):
    host, _, port = address.rpartition(":")
    return host, int(port)


def look_for_ha():
    """Look for them now and then, beside everything else: a name that isn't there can take a while."""
    from ovos_stt_plugin_wyoming.client import describe
    places = {k: a for k, a in (("hears", settings.HA_WHISPER), ("speaks", settings.HA_PIPER)) if a}

    def run():
        while True:
            for what, address in places.items():
                try:
                    info = describe(*_at(address))
                except Exception:  # noqa: BLE001 - whatever is wrong with it now, look again: it may be starting
                    info = None
                if bool(info) != bool(_ha[what]):
                    LOG.info("Home Assistant's own at %s: %s", address, "found" if info else "not there")
                _ha[what] = info
            time.sleep(30)
    if places:
        threading.Thread(target=run, name="ha-speech", daemon=True).start()


def by_ha(what):
    """Whether Home Assistant's is chosen: what is "hears" or "speaks"."""
    address = settings.HA_WHISPER if what == "hears" else settings.HA_PIPER
    return bool(address) and (house.load_state().get("speech") or {}).get(what) == "ha"


def ha_gone():
    """One that is chosen isn't there."""
    return any(by_ha(w) and not _ha[w] for w in _ha)


def ha_model():
    """The model Home Assistant's Whisper has, as it calls it."""
    from ovos_stt_plugin_wyoming.client import models
    found = models(_ha["hears"] or {})
    return found[0]["name"] if found else ""


def measured(lang):
    """(the house's own, Home Assistant's model): wrong words of a hundred; None when it isn't measured."""
    table = WRONG.get((lang or "").split("-")[0].lower())
    # small-int8 is small, in fewer bits
    theirs = (table or {}).get(ha_model().removesuffix("-int8"))
    return (table["own"], theirs) if theirs else None


# --- the choice -----------------------------------------------------------------

def hears(lang):
    """What hears this language in the house, for the house page."""
    base = (lang or "en-us").split("-")[0].lower()
    model = LANG2MODEL.get(base)
    return MODEL_NAMES.get(model, model) if model else "OpenVoiceOS onnx-asr"


def current():
    st = house.load_state()
    sp = st.get("speech") or {}
    hw = hardware()
    lang = st.get("lang") or "en-us"
    return {"where": sp.get("where", "phones"), "suggested": preset(hw), "hardware": hw,
            "hears": f"Whisper {ha_model()}".strip() if by_ha("hears") else hears(lang),
            "voice": who(), "speaks_with": voice_for(lang), "voices": voices(lang),
            "ha": {w: bool(_ha[w]) for w in _ha}, "by_ha": {w: by_ha(w) for w in _ha}}


def choose(where, model=None, voice=None):
    """where: phones (on the devices) or house; voice: who speaks for the
    house, "emkay", "emkayla" or "free" (voices()). model: no longer chosen
    here (the plugin picks one per language); taken and ignored, for older pages."""
    if where not in ("phones", "house"):
        raise ValueError("where: phones or house")
    st = house.load_state()
    lang = st.get("lang") or "en-us"
    if voice and voice not in [v["id"] for v in voices(lang)]:
        raise ValueError("not a voice for the house's language")
    sp = st.get("speech") or {}
    sp["where"] = where
    sp.pop("model", None)
    sp.pop("voices", None)          # Piper voices, chosen per language before phoonnx
    if voice:
        sp["who"] = voice
    st["speech"] = sp
    house.save_state(st)
    apply()


def choose_by(what, who):
    """Who hears, or who speaks, in the house: "own" or "ha" (Home Assistant's)."""
    if what not in _ha or who not in ("own", "ha") or (who == "ha" and not _ha[what]):
        raise ValueError("who: own, or ha when Home Assistant's is there")
    st = house.load_state()
    st["speech"] = {**(st.get("speech") or {}), what: who}
    house.save_state(st)
    apply()


def in_house():
    return (house.load_state().get("speech") or {}).get("where") == "house"


def apply(restart=True):
    """The choice into the speech containers' config, and restart them – only
    when something changed."""
    c = current()
    lang = house.load_state().get("lang") or "en-us"
    conf = {
        "lang": lang,
        # cpu_models_only: no 1B-parameter models, and the plugin's own
        # fallback (loaded when it starts) is Whisper base, not Canary 1B
        "stt": {"module": STT_PLUGIN, STT_PLUGIN: {"quantization": "int8", "cpu_models_only": True,
                                                   "lang2model": LANG2MODEL}},
        # the house's voice, for an Emkay that asks for none
        "tts": {"module": TTS_PLUGIN, TTS_PLUGIN: tts_config(lang)},
    }
    # Home Assistant's instead: the same servers, asking it
    if by_ha("hears"):
        host, port = _at(settings.HA_WHISPER)
        conf["stt"] = {"module": STT_WYOMING, STT_WYOMING: {"host": host, "port": port}}
    if by_ha("speaks"):
        host, port = _at(settings.HA_PIPER)
        conf["tts"] = {"module": TTS_WYOMING, TTS_WYOMING: {"host": host, "port": port, "voice": _lookup(HA_VOICES, lang)}}
    d = settings.SPEECH_CONFIG
    text = json.dumps(conf, indent=2)
    flag = d / "in-the-house"
    try:
        same = (d / "mycroft.conf").read_text() == text and flag.exists() == (c["where"] == "house")
    except OSError:
        same = False
    if same:
        # nothing changed: no restart (it would cut off an Emkay mid-sentence)
        if c["where"] == "house" and not _warm.is_set():
            warm_up()
        return
    try:
        d.mkdir(parents=True, exist_ok=True)
        (d / "mycroft.conf").write_text(text)
        if c["where"] == "house":
            flag.write_text("1\n")
        else:
            flag.unlink(missing_ok=True)
    except OSError as e:
        LOG.warning("could not write the speech settings: %s", e)
        return
    _warm.clear()
    if restart:
        for name in ("emkay_home_stt", "emkay_home_tts"):
            house.request_restart(name)
    if c["where"] == "house":
        warm_up()
    LOG.info("speech %s", f"in the house ({c['hears']} for {lang})" if c["where"] == "house" else "on the devices")


def lang_changed():
    """The house's language is its voice's: restart the servers."""
    if in_house():
        apply()


# --- how they are doing ---------------------------------------------------------

def _up(port):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/status", timeout=1.5) as r:
            return r.status == 200
    except OSError:
        return False


# The plugin loads a language's model the first time it hears that language
# (the first time ever, it downloads it). So the house has it hear a second
# of quiet in its own language before it says "ready" – the first Emkay to
# ask then doesn't wait for a download.
_warm = threading.Event()
_warming = threading.Lock()


def warm_up():
    def run():
        if not _warming.acquire(blocking=False):
            return
        try:
            lang = house.load_state().get("lang") or "en-us"
            quiet = bytes(32000)   # one second of 16 kHz 16-bit silence
            url = f"http://127.0.0.1:{settings.STT_PORT}/stt?lang={lang}&sample_rate=16000&sample_width=2"
            deadline = time.time() + 1800
            while in_house() and time.time() < deadline:
                try:
                    urllib.request.urlopen(urllib.request.Request(url, data=quiet, method="POST"), timeout=900).read()
                    _warm.set()
                    LOG.info("the house hears %s", lang)
                    return
                except OSError:
                    time.sleep(5)
        finally:
            _warming.release()
    threading.Thread(target=run, name="speech-warm-up", daemon=True).start()


def status():
    """off (on the devices) / starting (loading or downloading the models –
    the first time a few minutes) / ready / ha_gone (Home Assistant's is
    chosen, and doesn't answer: the Emkays do it themselves meanwhile)."""
    if not in_house():
        return {"state": "off"}
    if ha_gone():
        return {"state": "ha_gone"}
    stt, tts = _up(settings.STT_PORT), _up(settings.TTS_PORT)
    if stt and tts and not _warm.is_set():
        warm_up()   # e.g. after emkay_home itself was restarted
    ready = stt and tts and _warm.is_set()
    return {"state": "ready" if ready else "starting", "stt": stt, "tts": tts}


def for_emkay(host):
    """What a paired Emkay needs to use the house's speech (the pairing link
    carries it, and /api/house-info answers it later), or None."""
    if not in_house() or ha_gone():
        return None
    port = "" if settings.HTTPS_PORT == 443 else f":{settings.HTTPS_PORT}"
    base = f"https://{host}{port}/speech"
    lang = house.load_state().get("lang") or "en-us"
    # voice: the house's voice for its language – the Emkays speak with it,
    # also when they speak themselves because the house can't answer
    return {"stt": f"{base}/stt/stt", "tts": f"{base}/tts", "auth": "hivemind-key",
            "lang": lang, "voice": voice_for(lang)}
