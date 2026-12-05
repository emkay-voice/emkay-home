"""The house's assistant: a model the house runs, for the Emkays to ask when
they don't know – off until it is turned on on the house page.

A tablet or a phone can't run a large model; the house can (Ollama on a GPU,
or any OpenAI-compatible server on the LAN). Each Emkay keeps thinking for
itself: only when nothing on it matched does its own ovos-persona ask the
house (ovos-peer-persona-plugin), and only if that Emkay has it turned on ("Where should Emkay
think?"). The house lends its ovos-persona for that with peers – the
`ovos.persona` offer (peers' docs/LENDING.md part 4).

Off, the house is as it always was: no persona, nothing lent, no model.
Turning it on:

- writes the house's persona (ovos-chat-openai-plugin against the server)
  into ovos_core's personas (settings.PERSONA_DIR),
- makes sure ovos_core installs that plugin (skills.list) and loads no
  personas from plugins (ovos-openai-plugin brings a demo persona that
  points at a server on the internet: the Emkays must never be handed that),
- lends `ovos.persona` with peers, and restarts ovos_core to load it.

The persona is not the house's default and doesn't catch what the house's own
pipeline doesn't know (ovos-persona's handle_fallback stays off): it answers
the Emkays' questions, and anyone who asks for it by name.

Ollama in the house is optional (compose/assistant.yml, listening on
localhost only); found by itself when it runs, and a model chosen that it
doesn't have yet is downloaded by it.
"""
import json
import logging
import threading
import urllib.error
import urllib.request

from . import house, settings, speech

LOG = logging.getLogger("emkay-home")

#: the plugin the persona asks with (ovos-openai-plugin: OpenAI-compatible
#: chat, Ollama included) and the package that brings it
SOLVER = "ovos-chat-openai-plugin"
PACKAGE = "ovos-openai-plugin"
#: the persona's file and name in ovos_core
PERSONA_FILE = "emkay-home.json"
PERSONA_NAME = "Emkay Home"

#: what the answers are for: spoken by an Emkay, in the language asked
PROMPT = ("You are the assistant of a home, answering through a voice assistant called Emkay. "
          "Your answer is read aloud: answer briefly, in a few plain sentences, without lists, "
          "markdown, links or emoji. Answer in the language you are asked in.")

_pull = {"model": None, "error": None}
_pull_lock = threading.Lock()


# --- the state ------------------------------------------------------------------

def _state() -> dict:
    return house.load_state().get("assistant") or {}


def on() -> bool:
    a = _state()
    return a.get("where") == "server" and bool(a.get("url") and a.get("model"))


# --- the server -----------------------------------------------------------------

def _get(url, timeout=3):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.loads(r.read().decode() or "{}")


def _base(url: str) -> str:
    """The server's address without /v1: what is typed may have it or not."""
    url = (url or "").strip().rstrip("/")
    return url[:-3] if url.endswith("/v1") else url


def models(url: str):
    """The models a server has (OpenAI-compatible /v1/models), or None when
    it doesn't answer."""
    try:
        data = _get(f"{_base(url)}/v1/models")
    except (OSError, ValueError):
        return None
    return sorted(m.get("id") for m in data.get("data") or [] if m.get("id"))


def ollama_here() -> bool:
    """An Ollama in the house (compose/assistant.yml)?"""
    try:
        _get(f"{settings.OLLAMA_URL}/api/version", timeout=1.5)
        return True
    except (OSError, ValueError):
        return False


def suggest(hw) -> str:
    """A model for this machine, when Ollama is in the house. Small without a
    GPU (it then thinks on the CPU, slowly); bigger with one."""
    mem = hw.get("mem_gb") or 0
    if hw.get("gpu"):
        return "gemma3:12b" if mem >= 16 else "gemma3:4b"
    return "gemma3:4b" if mem >= 8 and hw.get("cores", 1) >= 4 else "gemma3:1b"


def _pull_model(model: str) -> None:
    """Have the Ollama in the house download a model (it can take a while)."""
    def run():
        with _pull_lock:
            _pull.update(model=model, error=None)
            try:
                req = urllib.request.Request(f"{settings.OLLAMA_URL}/api/pull", method="POST",
                                             data=json.dumps({"model": model, "stream": False}).encode(),
                                             headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(req, timeout=6 * 3600) as r:
                    r.read()
                LOG.info("the house's assistant: %s downloaded", model)
            except (OSError, ValueError) as e:
                _pull["error"] = str(e)
                LOG.warning("the house's assistant: could not download %s: %s", model, e)
            finally:
                _pull["model"] = None
    threading.Thread(target=run, name="assistant-pull", daemon=True).start()


# --- for the house page ---------------------------------------------------------

def current(url: str = "") -> dict:
    """For the house page; url: the server typed there, to list its models."""
    a = _state()
    hw = speech.hardware()
    here = ollama_here()
    url = _base(url) or a.get("url") or (settings.OLLAMA_URL if here else "")
    return {"where": a.get("where", "off"), "url": url, "model": a.get("model", ""),
            "ollama_here": here, "ollama_url": settings.OLLAMA_URL,
            "models": (models(url) or []) if url else [],
            "suggested": suggest(hw) if here else "", "hardware": hw}


def status() -> dict:
    """off / downloading (Ollama fetches the model) / ready / unreachable."""
    a = _state()
    if not on():
        return {"state": "off"}
    if _pull["model"]:
        return {"state": "downloading", "model": _pull["model"]}
    if _pull["error"]:
        return {"state": "error", "error": _pull["error"]}
    have = models(a["url"])
    if have is None:
        return {"state": "unreachable"}
    if a["model"] not in have and f"{a['model']}:latest" not in have:
        return {"state": "missing"}
    return {"state": "ready"}


def choose(where: str, url: str = "", model: str = "") -> None:
    """where: off, or server (url: the server, model: one of its models –
    one Ollama in the house doesn't have yet is downloaded)."""
    if where not in ("off", "server"):
        raise ValueError("where: off or server")
    st = house.load_state()
    if where == "off":
        st["assistant"] = {"where": "off"}
        house.save_state(st)
        return apply()
    url, model = _base(url), (model or "").strip()
    if not url.startswith(("http://", "https://")) or not model:
        raise ValueError("a server and a model")
    have = models(url)
    if have is None:
        raise ValueError("the server doesn't answer")
    local = url == settings.OLLAMA_URL
    if model not in have and f"{model}:latest" not in have:
        if not local:
            raise ValueError("the server doesn't have that model")
        _pull_model(model)
    st["assistant"] = {"where": "server", "url": url, "model": model}
    house.save_state(st)
    apply()


# --- into the house's OVOS ------------------------------------------------------

def persona() -> dict:
    a = _state()
    return {"name": PERSONA_NAME, "solvers": [SOLVER],
            SOLVER: {"api_url": f"{a['url']}/v1", "key": "emkay-home",   # Ollama wants none
                     "model": a["model"], "system_prompt": PROMPT}}


def _ensure_plugin() -> bool:
    """ovos_core installs the persona's plugin (skills.list) and loads no
    personas from plugins (mycroft.conf). True when something changed."""
    changed = False
    path = settings.OVOS_CONFIG / "skills.list"
    try:
        lines = path.read_text().splitlines()
    except OSError:
        lines = []
    if PACKAGE not in [l.split("#", 1)[0].strip() for l in lines]:
        lines.append(f"{PACKAGE}  # the house's assistant (assistant.py)")
        path.write_text("\n".join(lines) + "\n")
        changed = True
    path = settings.OVOS_CONFIG / "mycroft.conf"
    try:
        conf = json.loads(path.read_text())
    except (OSError, ValueError):
        conf = {}
    p = conf.setdefault("intents", {}).setdefault("persona", {})
    if p.get("ignore_plugin_personas") is not True:
        p["ignore_plugin_personas"] = True
        path.write_text(json.dumps(conf, indent=2))
        changed = True
    return changed


def apply() -> None:
    """The choice into the house's OVOS and what peers lends – and restart
    ovos_core only when its personas or plugins changed."""
    from . import peers
    target = settings.PERSONA_DIR / PERSONA_FILE
    changed = False
    try:
        if on():
            text = json.dumps(persona(), indent=2)
            if not target.exists() or target.read_text() != text:
                settings.PERSONA_DIR.mkdir(parents=True, exist_ok=True)
                target.write_text(text)
                changed = True
            changed = _ensure_plugin() or changed
        elif target.exists():
            target.unlink()
            changed = True
    except OSError as e:
        LOG.warning("the house's assistant: %s", e)
        return
    peers.lend_again()
    if changed:
        house.restart_ovos()
    LOG.info("the house's assistant: %s", f"{_state()['model']} at {_state()['url']}" if on() else "off")
