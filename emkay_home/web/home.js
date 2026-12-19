// The house page (https): first start and log in; then the house at a glance
// (its state, what it sent out today, the three things you do, the Emkays,
// the home) and settings a step further down, the control panel among them. The
// control panel can do everything; this page does what you need, simply.
//
// Views are picked by the address's #/…: "" the front, add, guardian,
// settings, settings/<topic>.
import { apply, setLang, t, when } from "./i18n.js";

const $ = (id) => document.getElementById(id);
const show = (id, on = true) => $(id).classList.toggle("hidden", !on);

async function api(path, body) {
  const r = await fetch(path, body === undefined ? { cache: "no-store" } : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  if (!r.ok) throw Object.assign(new Error(String(r.status)), { status: r.status });
  return r.json();
}

function fillLangs(select, langs, current) {
  select.replaceChildren(...Object.entries(langs).map(([code, name]) => {
    const o = new Option(name, code);
    o.selected = code === current;
    return o;
  }));
}

// --- views ------------------------------------------------------------------

//: where the home and Home Assistant were before they moved to the front page
const MOVED = { "settings/home": "home", "settings/ha": "home/ha" };

function route() {
  const view = location.hash.replace(/^#\/?/, "").split("?")[0];
  if (MOVED[view]) { location.replace("#/" + MOVED[view]); return; }
  let found = false;
  for (const el of document.querySelectorAll("[data-view]")) {
    const on = el.dataset.view === view;
    el.classList.toggle("hidden", !on);
    found ||= on;
  }
  if (!found) document.querySelector('[data-view=""]').classList.remove("hidden");
  document.body.classList.toggle("sub", found && view !== "");
  if (view === "guardian") guardian();
  if (view === "home") { homeSummary(); homeAssistant(); }
  if (view === "home/ha") homeAssistant();
  if (view === "skills") houseSkills();
  if (view === "settings/assistant") assistant();
  if (view === "code") codeAccess();
  scrollTo(0, 0);
}
addEventListener("hashchange", route);

// --- Emkay Code: Connect to your Emkay Home ------------------------------------
// VS Code opens #/code?cb=<where to go back>; after "Allow" the house makes a
// one-time code for an "Emkay Code" client (listed with the Emkays) and goes
// back to VS Code with it – Code trades it for a key over https itself, so
// the key never passes through anyone's address bar. Only back to VS Code:
// its own URI schemes, or vscode.dev / github.dev's callback.

/** The way back to VS Code, if it is one. */
function codeBack() {
  const cb = new URLSearchParams(location.hash.split("?")[1] || "").get("cb") || "";
  let u;
  try { u = new URL(cb); } catch { return null; }
  if (["vscode:", "vscode-insiders:", "vscodium:", "code-oss:"].includes(u.protocol)) {
    return u.hostname === "emkay-voice.emkay-code" ? u : null;
  }
  const web = /^(vscode\.dev|insiders\.vscode\.dev|[a-z0-9-]+\.github\.dev|[a-z0-9-]+\.app\.github\.dev)$/;
  return u.protocol === "https:" && web.test(u.hostname) ? u : null;
}

function codeAccess() {
  const back = codeBack();
  show("code-bad", !back);
  show("code-row", !!back);
  show("code-done", false);
  $("code-allow").disabled = false;
  $("code-allow").onclick = async () => {
    $("code-allow").disabled = true;
    try {
      const [inv, info] = await Promise.all([api("/api/invite", { name: "Emkay Code", kind: "code" }), api("/api/info")]);
      const port = info.https_port === 443 ? "" : `:${info.https_port}`;
      const add = { code: inv.code, house: `https://${location.hostname}${port}`, ca: info.ca?.sha256 || "" };
      // vscode.dev's callback carries the query for the extension in vscode-query
      if (back.protocol === "https:") {
        const q = new URLSearchParams(back.searchParams.get("vscode-query"));
        for (const [k, v] of Object.entries(add)) q.set(k, v);
        back.searchParams.set("vscode-query", q.toString());
      } else {
        for (const [k, v] of Object.entries(add)) back.searchParams.set(k, v);
      }
      show("code-row", false);
      show("code-done", true);
      location.href = back.toString();
    } catch {
      $("code-allow").disabled = false;
      show("code-bad", true);
    }
  };
}

// what the status card says, gathered from the parts below
const state = { clients: null, speech: null, assistant: null, ha: null, guardian: null, home: null, emkay: null };

function status() {
  const problems = [];
  if (state.speech?.status?.state === "error") problems.push(t("status.speech_error"));
  if (["unreachable", "missing", "error"].includes(state.assistant?.status?.state)) problems.push(t("status.assistant_error"));
  if (state.ha?.connected && state.ha.state !== "ready") problems.push(t("status.ha_waiting"));
  for (const b of state.home?.brands || []) if (b.status === "error") problems.push(t("status.brand_error", { brand: b.display_name }));
  if (state.emkay?.state === "error" || state.emkay?.blocks?.state === "error") problems.push(t("status.emkay_error"));
  $("status-main").textContent = problems[0] || t("status.ok");
  $("status-dot").className = "dot " + (problems.length ? "warn" : "ok");
  const more = [];
  if (state.clients) {
    const n = state.clients.length;
    more.push(n === 0 ? t("status.no_emkays") : n === 1 ? t("status.one_emkay") : t("status.emkays", { n }));
  }
  if (state.speech) more.push(t(state.speech.where === "house" ? "status.speech_house" : "status.speech_devices"));
  if (state.ha?.connected) more.push(t("status.ha"));
  $("status-more").textContent = [...problems.slice(1), ...more].join(" · ");
  const g = state.guardian;
  let line = "";
  if (g) {
    if (g.new.length) line = t("guardian.new", { hosts: g.new.slice(0, 3).join(", ") });
    else if (g.requests) line = t("guardian.line", { n: g.requests, hosts: g.hosts.length });
    else line = t("guardian.quiet");
  }
  $("guardian-line").textContent = line;
  $("guardian-line").parentElement.classList.toggle("new", !!g?.new.length);
}

// --- first start and log in -----------------------------------------------

function guessLang(langs) {
  const nav = (navigator.language || "en-US").toLowerCase();
  return langs[nav] ? nav : Object.keys(langs).find((c) => c.startsWith(nav.slice(0, 2))) || "en-us";
}

$("setup-lang").onchange = (e) => { setLang(e.target.value); apply(); };

$("setup").onsubmit = async (e) => {
  e.preventDefault();
  const f = new FormData(e.target);
  try {
    await api("/api/setup", { lang: f.get("lang"), password: f.get("password") });
    start();
  } catch (err) {
    $("setup-error").textContent = t("error", { error: err.message });
    show("setup-error");
  }
};

$("login").onsubmit = async (e) => {
  e.preventDefault();
  try {
    await api("/api/login", { password: $("login-pw").value });
    start();
  } catch {
    show("login-error");
  }
};

$("logout").onclick = async () => { await api("/api/logout", {}); location.reload(); };

// --- the paired Emkays ------------------------------------------------------

async function refresh() {
  // one list: the Emkays that think in the house (satellites, HiveMind) and
  // the ones that think for themselves and borrow the home (peers)
  const [{ clients }, shared] = await Promise.all([
    api("/api/clients"),
    api("/api/peers").catch(() => ({ emkays: [] })),
  ]);
  const borrowers = shared.emkays || [];
  state.clients = [...clients, ...borrowers];
  status();
  show("empty", state.clients.length === 0);
  const row = (name, line, buttons) => {
    const li = document.createElement("li");
    const who = document.createElement("span");
    who.textContent = name;
    const seen = document.createElement("span");
    seen.className = "seen";
    seen.textContent = line;
    who.append(seen, ...buttons.filter((b) => b.classList.contains("may")));
    li.append(who, ...buttons.filter((b) => !b.classList.contains("may")));
    return li;
  };
  const remove = (name, go) => {
    const rm = document.createElement("button");
    rm.className = "danger";
    rm.textContent = t("list.remove");
    rm.onclick = async () => {
      if (!confirm(t("list.confirm", { name }))) return;
      await go();
      refresh();
    };
    return rm;
  };
  $("emkays").replaceChildren(
    ...borrowers.map((e) => {
      const may = document.createElement("button");
      may.className = "ghost may";
      may.textContent = `${e.control ? "●" : "○"} ${t(e.control ? "list.may_control" : "list.may_ask")}`;
      may.setAttribute("role", "switch");
      may.setAttribute("aria-checked", String(e.control));
      may.onclick = async () => {
        await api("/api/peers", { id: e.id, control: !e.control });
        refresh();
      };
      return row(e.name, `${t("list.thinks_here")} · ${t(e.online ? "list.here_now" : "list.not_here")}`,
                 [may, remove(e.name, () => api("/api/peers", { id: e.id, remove: true }))]);
    }),
    ...clients.map((c) => row(c.name,
      `${t("list.thinks_house")} · ${c.last_seen ? t("list.seen", { when: when(c.last_seen) }) : t("list.never")}`,
      [remove(c.name, () => api("/api/clients/remove", { id: c.id }))])),
  );
}

// --- an Emkay on the network asking to join --------------------------------
// A Mark II or a Raspberry Pi with Emkay's image asks from its own page
// ("Where Emkay thinks"); it said a code aloud first, so it was someone in
// the room. Here the house's people let it in, or not.

async function joins() {
  let list = [];
  try { ({ joins: list } = await api("/api/joins")); } catch { return; }
  show("joins-card", list.length > 0);
  $("joins").replaceChildren(...list.map((j) => {
    const li = document.createElement("li");
    const who = document.createElement("span");
    who.textContent = j.name;
    const from = document.createElement("span");
    from.className = "seen";
    from.textContent = [j.model, j.ip].filter(Boolean).join(" · ");
    who.append(from);
    const decide = (allow) => async () => {
      await api("/api/joins", { ref: j.ref, allow });
      joins();
      if (allow) refresh();
    };
    const yes = document.createElement("button");
    yes.textContent = t("join.allow");
    yes.onclick = decide(true);
    const no = document.createElement("button");
    no.className = "ghost";
    no.textContent = t("join.refuse");
    no.onclick = decide(false);
    const buttons = document.createElement("span");
    buttons.className = "row";
    buttons.append(yes, no);
    li.append(who, buttons);
    return li;
  }));
}

let joinsTimer = null;
function watchJoins() {
  clearInterval(joinsTimer);
  joins();
  joinsTimer = setInterval(() => { if (!document.hidden) joins(); }, 4000);
}

// --- add an Emkay -----------------------------------------------------------

let timer = null;

function closeQr() {
  clearInterval(timer);
  show("qr", false);
  show("add");
  $("add-name").value = "";
}

async function newCode(name) {
  clearInterval(timer);
  const inv = await api("/api/invite", { name });
  $("qr-code").innerHTML = inv.qr;   // an SVG made by the house (segno)
  // no camera at hand (a PC): the same link, opened here or copied to another browser
  $("qr-link").href = inv.url;
  $("qr-copy").onclick = async () => {
    try { await navigator.clipboard.writeText(inv.url); $("qr-copy").textContent = t("add.copied"); }
    catch { prompt(t("add.copy"), inv.url); }
  };
  $("qr-copy").textContent = t("add.copy");
  show("qr-here");
  show("qr-code"); show("qr-count"); show("qr-done", false); show("qr-again", false);
  show("add", false);
  show("qr");
  const ends = Date.now() + inv.seconds * 1000;
  let tick = 0;
  const step = async () => {
    const left = Math.max(0, Math.round((ends - Date.now()) / 1000));
    $("qr-count").textContent = left ? t("add.count", { m: Math.floor(left / 60), s: String(left % 60).padStart(2, "0") }) : t("add.expired");
    if (!left) { clearInterval(timer); show("qr-code", false); show("qr-here", false); show("qr-again"); return; }
    if (++tick % 2) return;   // ask the house every other second
    try {
      const st = await api(`/api/invite?code=${encodeURIComponent(inv.code)}`);
      if (st.paired) {
        clearInterval(timer);
        show("qr-code", false); show("qr-count", false); show("qr-here", false);
        $("qr-done").textContent = t("add.paired", { name: name || "Emkay" });
        show("qr-done");
        refresh();
      }
    } catch {}
  };
  step();
  timer = setInterval(step, 1000);
}

$("add").onsubmit = (e) => {
  e.preventDefault();
  newCode($("add-name").value.trim() || $("add-name").placeholder).catch((err) => alert(t("error", { error: err.message })));
};
$("qr-again").onclick = () => newCode($("add-name").value.trim() || $("add-name").placeholder);
$("qr-close").onclick = () => { closeQr(); location.hash = "#/"; };

// --- Emkay and Blocks, served from the house ---------------------------------------------

let emkayTimer = null;

async function emkay() {
  clearTimeout(emkayTimer);
  let s;
  try { s = await api("/api/emkay"); } catch { return; }
  const b = s.installed;
  const busy = ["checking", "downloading", "unpacking"].includes(s.state);
  let text;
  if (s.mode === "url") text = t("emkay.url", { url: s.url });
  else if (s.state === "downloading") text = t("emkay.downloading", { pct: s.progress == null ? "…" : `${Math.round(s.progress * 100)} %` });
  else if (s.state === "unpacking") text = t("emkay.unpacking");
  else if (s.state === "checking") text = t("emkay.checking");
  else if (b) text = t("emkay.serving", { version: b.version, build: b.build, commit: b.commit });
  else text = t("emkay.none");
  if (s.state === "error") text += " " + t("emkay.error", { error: s.error });
  $("emkay-state").textContent = text;
  $("emkay-summary").textContent = b ? t("emkay.summary", { build: b.build }) : text;
  state.emkay = s;
  status();
  $("emkay-open").href = s.serving ? s.house_url : s.url;
  show("emkay-open", s.mode === "url" || !!b);
  // Emkay Blocks, beside it: makes skills for the house, with its rooms and devices
  const bl = s.blocks, blBusy = bl && ["checking", "downloading", "unpacking"].includes(bl.state);
  let btext = "";
  if (bl?.state === "downloading") btext = t("blocks.downloading", { pct: bl.progress == null ? "…" : `${Math.round(bl.progress * 100)} %` });
  else if (bl?.installed) btext = t("blocks.serving", { build: bl.installed.build, commit: String(bl.installed.commit || "").slice(0, 7) });
  if (bl?.state === "error") btext = t("blocks.error", { error: bl.error });
  $("blocks-state").textContent = btext;
  show("blocks-state", !!btext);
  show("blocks-open", !!bl?.installed);
  show("emkay-update", s.mode === "house" && !busy && !blBusy);
  if (busy || blBusy) emkayTimer = setTimeout(emkay, 1500);
}

$("emkay-update").onclick = async () => {
  await api("/api/emkay", {});
  setTimeout(emkay, 300);
};

// --- speech: on the devices, or in the house -----------------------------------

let speechTimer = null;

async function speech(fill = true) {
  clearTimeout(speechTimer);
  let s;
  try { s = await api("/api/speech"); } catch { return; }
  const hw = s.hardware;
  state.speech = { where: s.where, status: s.status };
  status();
  $("speech-summary").textContent = t(s.where === "house" ? "speech.house" : "speech.phones");
  if (fill) {
    for (const r of $("speech").elements.where) r.checked = r.value === s.where;
    $("speech-voice").replaceChildren(...s.voices.map((v) => {
      const o = new Option(v.name, v.id);
      o.selected = v.id === s.voice;
      return o;
    }));
    show("speech-voice-box", s.voices.length > 0);   // a language without Piper voices
  }
  $("speech-hears").textContent = t("speech.hears", { model: s.hears });
  const where = t(s.suggested.where === "house" ? "speech.house" : "speech.phones").toLowerCase();
  $("speech-machine").textContent = t("speech.machine", { cores: hw.cores, mem: hw.mem_gb ?? "?", gpu: hw.gpu ? t("speech.gpu") : "" })
    + " " + t("speech.suggest", { where });
  $("speech-state").textContent = t(`speech.${s.status.state}`);
  $("speech-state").classList.toggle("ok", s.status.state === "ready");
  if (s.status.state === "starting") speechTimer = setTimeout(() => speech(false), 3000);
}

$("speech").onsubmit = async (e) => {
  e.preventDefault();
  const f = new FormData(e.target);
  await api("/api/speech", { where: f.get("where"), voice: f.get("voice") });
  show("speech-saved");
  setTimeout(() => show("speech-saved", false), 2000);
  setTimeout(() => speech(false), 500);
};

// --- the house's assistant: off, or a model server -----------------------------
// Off by default. On, the house lends its model to the Emkays (peers), and each
// Emkay turns asking it on itself; the text of the question then goes to the house.

let assistantTimer = null;

async function assistant(fill = true, url = "") {
  clearTimeout(assistantTimer);
  let a;
  try { a = await api("/api/assistant" + (url ? `?url=${encodeURIComponent(url)}` : "")); } catch { return; }
  const st = a.status.state;
  state.assistant = { where: a.where, status: a.status };
  status();
  $("assistant-summary").textContent = a.where === "server" ? `${t("assistant.on")} · ${a.model}` : t("assistant.off");
  const f = $("assistant");
  if (fill) {
    for (const r of f.elements.where) r.checked = r.value === (a.where === "server" ? "server" : "off");
    $("assistant-url").value = a.url || "";
    $("assistant-model").value = a.model || a.suggested || "";
  }
  $("assistant-models").replaceChildren(...a.models.map((m) => new Option(m, m)));
  $("assistant-found").textContent = t(a.ollama_here ? "assistant.found" : "assistant.none");
  const hw = a.hardware;
  $("assistant-machine").textContent = t("speech.machine", { cores: hw.cores, mem: hw.mem_gb ?? "?", gpu: hw.gpu ? t("speech.gpu") : "" })
    + (a.suggested ? " " + t("assistant.suggest", { model: a.suggested }) : "");
  showServer();
  $("assistant-state").textContent = st === "off" ? "" : t(`assistant.${st}`, { model: a.status.model || a.model });
  $("assistant-state").classList.toggle("ok", st === "ready");
  if (st === "downloading") assistantTimer = setTimeout(() => assistant(false), 5000);
}

function showServer() {
  show("assistant-server-box", $("assistant").elements.where.value === "server");
}

$("assistant").onchange = (e) => {
  showServer();
  if (e.target.id === "assistant-url") assistant(false, e.target.value);   // its models
};

$("assistant").onsubmit = async (e) => {
  e.preventDefault();
  const f = new FormData(e.target);
  show("assistant-error", false);
  try {
    await api("/api/assistant", { where: f.get("where"), url: f.get("url"), model: f.get("model") });
  } catch {
    $("assistant-error").textContent = t("assistant.error");
    show("assistant-error");
    return;
  }
  show("assistant-saved");
  setTimeout(() => show("assistant-saved", false), 2000);
  setTimeout(() => assistant(false), 500);
};

// --- Home Assistant: the house and its Emkays as devices there ----------------

let haTimer = null;

async function homeAssistant() {
  clearTimeout(haTimer);
  let s;
  try { s = await api("/api/ha"); } catch { return; }
  state.ha = s;
  status();
  sources();
  show("ha-connect", !s.connected);
  show("ha-linked", s.connected);
  if (!s.connected) return;
  const key = { ready: "ha.connected", pending: "ha.pending" }[s.state] || "ha.connecting";
  $("ha-state").textContent = t(key, { url: s.url });
  $("ha-state").classList.toggle("ok", s.state === "ready");
  if (s.state !== "ready") haTimer = setTimeout(homeAssistant, 4000);
}

$("ha-connect").onsubmit = async (e) => {
  e.preventDefault();
  show("ha-error", false);
  const url = new FormData(e.target).get("url");
  try {
    const { go } = await api("/api/ha", { url });
    location.href = go;           // Home Assistant's own login; back at /ha-auth
  } catch {
    $("ha-error").textContent = t("ha.err.unreachable", { url });
    show("ha-error");
  }
};

$("ha-disconnect").onclick = async () => {
  await api("/api/ha/disconnect", {});
  homeAssistant();
};

function haReturned() {
  const result = new URLSearchParams(location.search).get("ha");
  if (!result) return;
  history.replaceState(null, "", "/");
  if (result === "failed") {
    $("ha-error").textContent = t("ha.failed");
    show("ha-error");
  }
  location.hash = "#/home/ha";
}

// --- the home: its brands, and how much it has ------------------------------------

let homeTimer = null;

async function homeSummary() {
  clearTimeout(homeTimer);
  let h;
  let shared = null;
  try { ({ home: h, shared } = await api("/api/home/summary")); } catch { return; }
  state.home = h;
  status();
  let text;
  if (!h) text = t("home.starting");
  else {
    const paired = h.brands.filter((b) => b.status === "ok").map((b) => b.display_name);
    text = h.devices ? t("home.summary", { brands: paired.join(" · "), devices: h.devices, rooms: h.rooms }) : t("home.none");
    if (h.devices && shared?.emkays) text += ` · ${t("home.shared", { n: shared.emkays })}`;
  }
  $("home-summary").textContent = text;
  show("home-starting", !h);
  sources();
  if (!h || h.brands.some((b) => b.status === "starting")) homeTimer = setTimeout(homeSummary, 4000);
}

// Where the home's lights come from, one row each: the brands (paired in the
// control panel) and Home Assistant (its own page here).
function sources() {
  const row = (name, status, label, href, own) => {
    const li = document.createElement("li");
    const a = document.createElement("a");
    a.href = href || "#/home";
    if (!own) { a.target = "_blank"; a.rel = "noopener"; }
    const b = document.createElement("b");
    b.textContent = name;
    const st = document.createElement("span");
    st.className = `brand-state ${status}`;
    st.textContent = label;
    const chev = document.createElement("span");
    chev.className = "chev";
    chev.textContent = own ? "›" : "↗";
    a.append(b, st, chev);
    li.append(a);
    return li;
  };
  const panel = $("home-panel").href;
  // Home Assistant is one row: the home's own brand when it has one, opening
  // the house's Home Assistant page (where it is connected, both ways)
  const isHa = (b) => /home\s*assistant/i.test(b.display_name || "");
  const ha = state.ha;
  const haState = ha?.connected ? (ha.state === "ready" ? "ok" : "starting") : "not_paired";
  const haText = ha ? (ha.connected ? t(ha.state === "ready" ? "home.brand.ok" : "status.ha_waiting") : t("ha.not_connected")) : "";
  // what the house is connected to first, then the rest to choose from
  const rank = { ok: 0, error: 1, starting: 2 };
  const brands = [...(state.home?.brands || [])].sort((a, b) =>
    (rank[a.status] ?? 3) - (rank[b.status] ?? 3) || (a.display_name || "").localeCompare(b.display_name || ""));
  const rows = brands.map((b) => isHa(b)
    ? row(b.display_name, ha ? haState : b.status, ha ? haText : t(`home.brand.${b.status}`), "#/home/ha", true)
    : row(b.display_name, b.status, t(`home.brand.${b.status}`), panel, false));
  if (!brands.some(isHa)) rows.push(row("Home Assistant", haState, haText, "#/home/ha", true));
  $("brands").replaceChildren(...rows);
}

// --- the house's own skills, made in Emkay Blocks ---------------------------------

async function houseSkills() {
  let list;
  try { ({ skills: list } = await api("/api/skills")); } catch { return; }
  show("skills-empty", list.length === 0);
  $("skills").replaceChildren(...list.map((sk) => {
    const li = document.createElement("li");
    const who = document.createElement("span");
    const name = document.createElement("b");
    name.textContent = sk.title;
    const more = document.createElement("small");
    more.textContent = [sk.description, t("skills.saved", { when: when(sk.saved) })].filter(Boolean).join(" · ");
    who.append(name, more);
    const edit = document.createElement("a");
    edit.className = "button ghost small";
    // from GitHub: Blocks opens it from there, as the store's "Open in Emkay Blocks"
    edit.href = sk.github ? `/blocks/?open=${encodeURIComponent(sk.github)}` : `/blocks/?house=${encodeURIComponent(sk.name)}`;
    edit.target = "emkay-blocks";   // Blocks' own window, as Blocks names it
    edit.textContent = t("skills.edit");
    const rm = document.createElement("button");
    rm.className = "danger";
    rm.textContent = t("list.remove");
    rm.onclick = async () => {
      if (!confirm(t("skills.confirm", { name: sk.title }))) return;
      await api(`/api/skills/${encodeURIComponent(sk.name)}`, {});
      houseSkills();
    };
    const acts = document.createElement("span");
    acts.className = "acts";
    acts.append(edit, rm);
    li.append(who, acts);
    return li;
  }));
}

// a skill as a zip, or a link to it on GitHub: installed like one from Blocks
function skillsMsg(text, bad = false) {
  $("skills-msg").textContent = text;
  $("skills-msg").classList.toggle("error", bad);
  show("skills-msg", !!text);
}

async function addSkill(body, headers, query = "") {
  skillsMsg(t("skills.adding"));
  try {
    const r = await fetch(`/api/skills/add${query}`, { method: "POST", headers, body });
    if (!r.ok) throw new Error(r.statusText || String(r.status));
    const sk = await r.json();
    skillsMsg(t("skills.added", { name: sk.title }));
    show("skills-gh-form", false);
    houseSkills();
  } catch (e) {
    skillsMsg(t("skills.add_failed", { error: e.message }), true);
  }
}

$("skills-upload").onclick = () => $("skills-file").click();
$("skills-file").onchange = async () => {
  const f = $("skills-file").files[0];
  $("skills-file").value = "";
  if (f) addSkill(await f.arrayBuffer(), { "Content-Type": "application/zip" }, `?filename=${encodeURIComponent(f.name)}`);
};
$("skills-gh").onclick = () => { show("skills-gh-form"); $("skills-gh-url").focus(); };
$("skills-gh-form").onsubmit = (e) => {
  e.preventDefault();
  addSkill(JSON.stringify({ github: $("skills-gh-url").value.trim() }), { "Content-Type": "application/json" });
};

// --- Guardian: what the house sent out today ----------------------------------------

function size(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} kB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

async function guardian() {
  let g;
  try { g = await api("/api/guardian"); } catch { return; }
  state.guardian = g;
  status();
  show("guardian-off", !g.logging);
  $("guardian-hosts").replaceChildren(...g.hosts.map((h) => {
    const li = document.createElement("li");
    const top = document.createElement("div");
    const host = document.createElement("b");
    host.textContent = h.host;
    top.append(host);
    if (h.new) {
      const n = document.createElement("span");
      n.className = "badge";
      n.textContent = t("guardian.badge");
      top.append(n);
    }
    const what = document.createElement("small");
    what.textContent = [h.service || h.who.join(", "), t("guardian.times", { n: h.count, size: size(h.bytes) }),
                        h.failed ? t("guardian.failed", { n: h.failed }) : "", t("guardian.last", { when: when(h.last / 1000) })]
      .filter(Boolean).join(" · ");
    li.append(top, what);
    return li;
  }));
}

// --- language -----------------------------------------------------------------

$("lang").onchange = async (e) => {
  await api("/api/lang", { lang: e.target.value });
  setLang(e.target.value);
  apply();
  $("lang-summary").textContent = e.target.selectedOptions[0]?.textContent || "";
  refresh();
  speech(false);
  assistant(false);
  homeAssistant();
  homeSummary();
  guardian();
  show("lang-saved");
  setTimeout(() => show("lang-saved", false), 2000);
};

// --- start --------------------------------------------------------------------

async function start() {
  const info = await api("/api/info");
  setLang(info.lang);
  for (const id of ["setup", "login", "house"]) show(id, false);
  if (!info.setup_done) {
    const guess = guessLang(info.langs);
    fillLangs($("setup-lang"), info.langs, guess);
    setLang(guess);
    show("setup");
  } else if (!info.logged_in) {
    show("login");
  } else {
    fillLangs($("lang"), info.langs, info.lang);
    // the house's time zone: the browser's, the first time (OVOS says the time by it)
    const tz = Intl.DateTimeFormat().resolvedOptions().timeZone;
    if (!info.timezone && tz) api("/api/location", { timezone: tz }).catch(() => {});
    $("lang-summary").textContent = [info.langs[info.lang] || info.lang, info.timezone || tz].filter(Boolean).join(" · ");
    $("ca-fp").textContent = info.ca ? `SHA-256 ${info.ca.sha256}` : "";
    $("panel-open").href = `https://${location.hostname}:${info.panel_port}/`;
    $("home-panel").href = `https://${location.hostname}:${info.panel_port}/home`;
    // signed in on the way to the control panel: on to it
    const q = new URLSearchParams(location.search);
    if (q.get("next") === "panel") {
      history.replaceState(null, "", "/");
      // back to where on the panel the browser was going (a path there only)
      const uri = q.get("uri") || "/";
      location.href = $("panel-open").href.replace(/\/$/, "") + (/^\/(?!\/)/.test(uri) ? uri : "/");
      return;
    }
    show("house");
    watchJoins();
    route();
    refresh();
    emkay();
    speech();
    assistant();
    homeAssistant();
    homeSummary();
    guardian();
  }
  apply();
  if (info.logged_in) haReturned();
}

start();
