// Emkay Home – the house page, as ovos-gui-web's settings shell with no face (emkay-home#92).
//
// The house's pages are pages of its control panel (emkay_home/controlpanel*.json, answered over the bus by
// panelpage.py), so this page only configures the shell, as Emkay does on its screen (app.js panelOnScreen):
//
//   the front (⚙)    Add an Emkay and the house's own page ("The house": how it is, Open Emkay, a new skill), then
//                    the pinned pages (webui.pages.pinned in panel/system.conf) and "All settings" last
//   All settings     the panel's whole menu; a page with no description opens the panel itself in a page
//                    (frame_pages "one", ?bare=1)
//   the sign-in      the shell's lock: the house's one password (Caddy's forward_auth lets the panel through)
//   the first start  the password, then the panel's setup guide (webui.setup: language and place, the Emkays)
//   Emkay Code       VS Code asking for the house (#/code): one page with Allow, once signed in
//
// The panel's API is at /panel/ on this address (Caddy, behind the same sign-in); its own pages, for a frame, are
// on their own port.
import { t, setLang, lang, matchLang, when } from "./i18n.js";

const lib = await import("./gui-web/ovos-gui-web.js");

// where the house is on this address: "" – or, in Home Assistant's side menu, a folder of Home Assistant's own
const base = new URL("..", import.meta.url).pathname.replace(/\/$/, "");
const at = (path) => base + path;

async function api(path, body) {
  const r = await fetch(at(path), body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  if (!r.ok) throw new Error(r.statusText || String(r.status));
  return r.status === 204 ? {} : r.json();
}

let info = await api("/api/info");
setLang(info.lang);

// a house in the cloud: the first start wants the key it was made with, from the link its owner has (#k=…). The
// browser never sends it, and it doesn't stay in the address
const key = (location.hash.match(/[#&]k=([\w-]+)/) || [])[1] || "";
if (key) history.replaceState(null, "", location.pathname + location.search);

/** The first start: the browser's language, among the house's. */
function guessLang() {
  const codes = Object.keys(info.langs || {});
  for (const want of navigator.languages || [navigator.language]) {
    const found = matchLang(want, codes);
    if (found) return found;
  }
  return codes.includes("en-us") ? "en-us" : codes[0];
}

/** The house's time zone: the browser's, the first time (OVOS says the time by it). */
async function setTimeZone() {
  const tz = Intl.DateTimeFormat().resolvedOptions().timeZone;
  if (info.logged_in && !info.timezone && tz) await api("/api/location", { timezone: tz }).catch(() => {});
}

/** The house's own name on the network: this page's – but not in Home Assistant, which may be opened from outside. */
const houseHost = () => info.host || location.hostname;
const panelBase = () => `https://${houseHost()}:${info.panel_port}`;
const panel = lib.httpPanel(at("/panel/"));
let busy = false;
let settings;

const host = lib.mountPages(document.getElementById("house"), {
  // ⚙, the sign-in and the first password: nothing is under them to go back to
  front: ["settings", "unlock", "code"],
  loading: t("shell.loading"),
  // a page closed and none left: the front again – or the sign-in, if the house signed out
  onEmpty: () => { if (!busy) void start(); },
});

const lock = {
  locked: () => !info.logged_in,
  ready: async () => { info = await api("/api/info"); },
  tryCode: async (password) => {
    try {
      await api("/api/login", { password });
    } catch {
      return false;
    }
    info = await api("/api/info");
    setLang(info.lang);
    return true;
  },
  setCode: async (password) => {
    if (password.length < (info.password_min || 6)) return t(info.password_min > 6 ? "shell.short.cloud" : "shell.short");
    try {
      await api("/api/setup", { password, lang: lang(), ...(info.needs_key ? { key } : {}) });
    } catch (e) {
      if (info.needs_key) return t("key.wrong");
      throw e;
    }
    info = await api("/api/info");
    setLang(info.lang);
    return true;
  },
  codeWords: () => ({
    title: t("login.go"), hint: t("login.lead"), unlock: t("login.go"), wrong: `${t("login.wrong")} ${t("login.wait")}`, keep: "",
    newTitle: t("login.password"), newHint: t("shell.new_hint"), repeat: t("shell.repeat"),
    differ: t("shell.differ"), set: t("setup.start"),
  }),
};

// --- the front ------------------------------------------------------------------
// One kind of thing: a tile is always a place to go, and says itself how it is there (/api/front). What the house
// needs an answer to – an Emkay that wants in, a skill one asks for – is above them, and only then.
let words = {};      // the panel's own words, with the house's pages' among them
let how = null;      // the last answer of /api/front

const el = (tag, className, textContent) => Object.assign(document.createElement(tag), { className, ...(textContent === undefined ? {} : { textContent }) });
const w = (key, vars = {}) => String(words[key] ?? "").replace(/\{(\w+)\}/g, (m, k) => (k in vars ? String(vars[k]) : m));
const first = (s) => s.charAt(0).toUpperCase() + s.slice(1);

/** A line for each tile, by its page. */
function lines() {
  if (!how) return {};
  const h = how.house;
  return {
    "emkay-home": h.emkays ? w(`emkay-home.house.emkays.${h.emkays}`, { n: h.n }) : "",
    skills: how.skills == null ? "" : how.new ? t("front.skills.new", { n: how.skills, new: how.new }) : t("front.skills.n", { n: how.skills }),
    home: how.devices ? t("front.home.n", { devices: how.devices, rooms: how.rooms }) : h.ha ? "Home Assistant" : t("front.home.none"),
    "emkay-home-speech": first(w(`emkay-home.house.${h.speech}`)),
    "emkay-home-guardian": how.places ? t("front.private.n", { n: how.places }) : w("emkay-home.house.guardian.quiet"),
    "": t("front.more.hint"),
  };
}

function front() {
  const top = el("div", "house-front");
  const state = el("p", "house-state");
  state.setAttribute("role", "status");
  const asked = el("div", "house-asks");
  top.append(state, asked);
  const paint = () => {
    if (!how) return;
    const h = how.house;
    state.classList.toggle("house-bad", !h.ok);
    state.textContent = h.ok ? w("emkay-home.house.ok") : w(`emkay-home.status.${h.problem}`, { brand: h.brand });
    if (h.left_out) state.textContent += ` · ${w("emkay-home.house.left_out")}: ${h.left_out}`;
    const said = lines();
    for (const tile of document.querySelectorAll("#house .cp-pinned .cp-tile")) {
      const line = said[tile.dataset.page ?? ""];
      if (line === undefined) continue;
      let hint = tile.querySelector(".cp-from");
      if (!hint) tile.append(hint = el("span", "cp-from"));
      hint.textContent = line;
    }
  };
  const stopAsks = showAsks(asked, () => how?.house.n === 0);
  let stopped = false;
  const look = async () => {
    const now = await api("/api/front").catch(() => null);
    if (!now || stopped) return;
    how = now;
    paint();
  };
  setTimeout(paint, 0);      // what was known the last time, at once
  void look();
  const timer = setInterval(() => { if (!document.hidden) void look(); }, 15000);
  const foot = el("div", "house-foot");
  const open = el("button", "", w("emkay-home.house.open"));
  open.addEventListener("click", () => void openFromPanel("house.emkay"));
  const out = el("button", "", t("logout"));
  out.addEventListener("click", async () => {
    await api("/api/logout", {}).catch(() => {});
    info = await api("/api/info");
    host.closePage();
  });
  for (const b of [open, out]) b.type = "button";
  foot.append(open, out);
  return { top: [top], bottom: [foot], closed: () => { stopped = true; stopAsks(); clearInterval(timer); } };
}

/** Emkay, or Blocks with a new skill: the address is the house's to say (panelpage.py), the window is opened in the tap. */
async function openFromPanel(what, more = {}) {
  const tab = window.open("", "_blank");
  const got = await api("/api/open", { what, host: houseHost(), ...more }).catch(() => null);
  if (got?.url && tab) { tab.opener = null; tab.location = got.url; } else tab?.close();
  return got;
}

/** Rows, each with its name and how it is, drawn as the panel's own menu. `again` is where a row's page goes back to. */
async function menu(rows, again) {
  const nav = await panel.nav();
  const byId = new Map(nav.pages.map((p) => [p.id, p]));
  const pages = [];
  const opens = {};
  for (const r of rows) {
    const p = byId.get(r.page ?? r.id);
    if (!p && !r.open) continue;      // that part isn't in this house
    pages.push({ ...p, id: r.id, key: r.label ? undefined : p.key, label: r.label ?? p.label, icon: r.icon ?? p?.icon, from: r.line || undefined, group: r.group ?? "everyday", described: true });
    opens[r.id] = r.open ? () => void r.open(again) : () => void settings.page({ ...p, label: r.label ?? p.label, key: r.label ? undefined : p.key }, again);
  }
  // the groups in the order their first rows come; "everyday" has no heading
  const groups = [...new Set(pages.map((p) => p.group))].map((g) => ({ id: g, label: g }));
  const drawn = lib.menuOf(panel, { groups, pages, pinned: [] }, words, { lang: lang(), favourites: false, onOpen: (p) => opens[p.id]() });
  for (const r of rows) if (r.face) drawn.querySelector(`.cp-row[data-page="${CSS.escape(r.id)}"] .cp-icon`)?.replaceWith(el("span", "house-face", r.face));
  for (const r of rows) if (r.image) drawn.querySelector(`.cp-row[data-page="${CSS.escape(r.id)}"] .cp-icon`)?.replaceWith(picture(r.image));
  return drawn;
}

/** A skill's own picture, from the store. Font Awesome's are drawn in one colour, as the panel's own icons are. */
function picture(url) {
  if (!url.includes("fortawesome")) return Object.assign(document.createElement("img"), { className: "cp-img", alt: "", src: url, loading: "lazy" });
  const icon = el("span", "cp-icon");
  icon.style.setProperty("--icon", `url("${url.replace(/["\\]/g, "")}")`);
  return icon;
}

/** A tile's pages as a list. */
async function list(id, title, make, back = () => void openFront()) {
  const rows = await menu(make(), () => void list(id, title, make, back));
  host.showPage(rows, { id, title, closeLabel: t("shell.close"), backLabel: t("nav.back"), onBack: back });
}

// the hubs the home uses – Home Assistant, openHAB, Homey, Hue and the rest – each alike: its name and how it is
const hubLine = (b) => (b.status === "ok" ? t("front.connected") : b.status === "error" ? t("front.hub.error")
  : b.on ? words["home.brandstatus.starting"] || "…" : t("front.hub.not_paired"));
/** A hub's own page: how it is, and only what that hub needs – a button that finds it, or its address and key.
 * Home Assistant has a page of its own, with its own login. */
async function openHub(b, back) {
  if (b.id === "homeassistant") return settings.page({ id: "emkay-home-ha", path: "/emkay-home-ha", label: b.name }, back);
  // the words are the home's own page's (ovos-PHAL-plugin-home), in all its languages
  const said = (await panel.page("home", lang()).catch(() => null))?.strings ?? {};
  const h = (key) => said[key] ?? words[key] ?? "";
  const page = el("div", "cp-page house-hub");
  const card = el("div", "card");
  const state = el("p", "house-state");
  const msg = el("p", "cp-msg");
  msg.setAttribute("role", "status");
  msg.hidden = true;
  const say = (text, bad) => { msg.textContent = text; msg.className = bad ? "cp-msg bad" : "cp-msg"; msg.hidden = !text; };
  const draw = () => {
    state.classList.toggle("house-bad", b.status === "error");
    state.classList.toggle("house-quiet", b.status !== "ok" && b.status !== "error");
    state.textContent = [hubLine(b), ...b.hosts].join(" · ");
  };
  /** Do it, say how it went, and look at the hub again. */
  const run = async (body, done) => {
    const all = page.querySelectorAll("button, input");
    for (const x of all) x.disabled = true;
    say("…");
    const got = await api("/api/hub", body).catch(() => null);
    for (const x of all) x.disabled = false;
    if (got?.ok) say(done);
    else say(h(got?.error) || words["emkay-home.err.failed"] || t("store.no_answer"), true);
    how = (await api("/api/front").catch(() => null)) ?? how;
    b = how?.hubs.find((x) => x.id === b.id) ?? b;
    draw();
    return !!got?.ok;
  };
  const button = (label, go, cls = "") => {
    const x = Object.assign(el("button", cls, label), { type: "button" });
    x.addEventListener("click", go);
    return x;
  };
  card.append(state);
  if (b.pairs) card.append(button(h("home.brand.pair"), () => void run({ do: "pair", id: b.id }, h("home.brand.paired")), "house-yes"));
  if (b.needs.length) {
    const form = el("form");
    const fields = {};
    for (const n of b.needs) {
      const label = el("label", "", h(`home.connect.${n}`));
      fields[n] = Object.assign(el("input"), { type: n === "key" ? "password" : "text", autocomplete: "off", name: n });
      label.append(fields[n]);
      form.append(label);
      const hint = h(`home.connect.${n}.hint`);
      if (hint) form.append(el("p", "hint", hint));
    }
    const send = Object.assign(el("button", b.pairs ? "" : "house-yes", h("home.connect.button")), { type: "submit" });
    form.append(send);
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (await run({ do: "connect", brand: b.id, ...Object.fromEntries(Object.entries(fields).map(([n, x]) => [n, x.value.trim()])) }, t("front.connected"))) {
        for (const x of Object.values(fields)) x.value = "";
      }
    });
    card.append(form);
  }
  card.append(msg);
  page.append(card);
  if (b.on) {
    let sure = false;
    const forget = button(h("home.brand.unpair"), async () => {
      if (!sure) { sure = true; forget.textContent = h("home.brand.unpair.sure"); return; }
      if (await run({ do: "forget", id: b.id }, "")) back();
    });
    page.append(forget);
  }
  draw();
  // pairing waits for a button on the hub: the page follows how it is
  const timer = setInterval(async () => {
    if (document.hidden) return;
    how = (await api("/api/front").catch(() => null)) ?? how;
    b = how?.hubs.find((x) => x.id === b.id) ?? b;
    draw();
  }, 4000);
  host.showPage(page, { id: `hub:${b.id}`, title: b.name, closeLabel: t("shell.close"), backLabel: t("nav.back"), onBack: back, onClose: () => clearInterval(timer) });
}
const hubRow = (b, group) => ({ id: `hub-${b.id}`, page: b.id === "homeassistant" ? "emkay-home-ha" : "home", label: b.name, line: hubLine(b), group, open: (back) => openHub(b, back) });

// the Emkays in the house (emkays.py), by the room each stands in: what asks to come in first, then how to add one
const emkayHere = (e) => (e.here ? t("emkays.here") : e.seen ? t("emkays.seen", { when: when(e.seen) }) : e.how === "self" ? t("emkays.away") : t("emkays.never"));
const emkayHow = (e) => (e.how === "house" ? t("emkays.house") : e.how === "self" ? t("emkays.self") : "Visual Studio Code");
async function openEmkays() {
  const again = () => void openEmkays();
  let now = await api("/api/emkays").catch(() => null);
  let drawn = JSON.stringify(now);
  const page = el("div", "house-skills");
  const asked = el("div", "house-asks");
  let rows = el("div");
  const make = () => {
    const all = now?.emkays ?? [];
    const row = (e, group) => ({ id: `emkay-${e.id}`, page: "emkay-home-add", label: e.name, group, here: e.here,
      line: [emkayHere(e), emkayHow(e)].join(" · "), open: (back) => openEmkay(e, now, back) });
    const mine = all.filter((e) => e.how !== "code");
    const placed = now?.rooms.filter((r) => mine.some((e) => e.room === r.id)) ?? [];
    return [
      { id: "add", page: "emkay-home-add", label: t("add.title"), icon: "/static/nav/more.svg", line: t("emkays.add.hint"), open: (back) => settings.page({ id: "emkay-home-add", path: "/emkay-home-add", label: t("add.title") }, back) },
      { id: "people", label: t("people.title"), icon: PEOPLE, line: t("people.hint"), open: () => void openPeople() },
      ...placed.flatMap((r) => mine.filter((e) => e.room === r.id).map((e) => row(e, r.name))),
      ...mine.filter((e) => !placed.some((r) => r.id === e.room)).map((e) => row(e, placed.length ? t("emkays.room.none") : "Emkays")),
      ...all.filter((e) => e.how === "code").map((e) => row(e, "Emkay Code")),
    ];
  };
  const fill = async () => {
    const all = make();
    const next = await menu(all, again);
    for (const r of all) next.querySelector(`.cp-row[data-page="${CSS.escape(r.id)}"]`)?.classList.toggle("house-here", !!r.here);
    rows.replaceWith(next);
    rows = next;
  };
  page.append(asked, rows);
  await fill();
  if (!now) page.append(el("p", "house-wait", t("store.no_answer")));
  const stopAsks = showAsks(asked, () => false, false);
  const timer = setInterval(async () => {
    if (document.hidden) return;
    const next = await api("/api/emkays").catch(() => null);
    if (!page.isConnected || !next || JSON.stringify(next) === drawn) return;
    now = next;
    drawn = JSON.stringify(now);
    await fill();
  }, 5000);
  host.showPage(page, { id: "house-emkays", title: "Emkays", closeLabel: t("shell.close"), backLabel: t("nav.back"),
    onBack: () => void openFront(), onClose: () => { stopAsks(); clearInterval(timer); } });
}

/** An Emkay's own page: how it is, its name and room, what it may do, and taking it out of the house. */
function openEmkay(e, house, back) {
  const page = el("div", "cp-page house-hub house-emkay");
  const title = () => page.closest(".page, section, dialog")?.querySelector("h1, h2");
  const msg = el("p", "cp-msg");
  msg.setAttribute("role", "status");
  msg.hidden = true;
  const run = async (body) => {
    msg.hidden = true;
    const got = await api("/api/emkays", { id: e.id, ...body }).catch(() => null);
    if (!got?.ok) {
      msg.hidden = false;
      msg.className = "cp-msg bad";
      msg.textContent = w("emkay-home.err.failed") || t("store.no_answer");
    }
    const next = await api("/api/emkays").catch(() => null);
    if (next) {
      house = next;
      e = next.emkays.find((x) => x.id === e.id) ?? e;
      draw();
    }
    return !!got?.ok;
  };
  const button = (label, go) => {
    const x = Object.assign(el("button", "", label), { type: "button" });
    x.addEventListener("click", go);
    return x;
  };
  const card = el("div", "card");
  const state = el("p", "house-state");
  const hint = el("p", "hint", e.how === "code" ? "" : t(e.how === "self" ? "emkays.self.hint" : "emkays.house.hint"));
  const say = button(t("emkays.say"), () => void run({ do: "say", text: t("emkays.say.words", { name: e.name }) }));
  card.append(state, hint, say, msg);
  const about = el("div", "card");
  let name = null;
  if (e.how !== "self") {
    const label = el("label", "", t("emkays.name"));
    name = Object.assign(el("input"), { type: "text", maxLength: 40, autocomplete: "off", value: e.name });
    name.addEventListener("change", async () => {
      const wanted = name.value.trim();
      if (!wanted || wanted === e.name) { name.value = e.name; return; }
      if (await run({ do: "rename", name: wanted }) && title()) title().textContent = e.name;
    });
    label.append(name);
    about.append(label);
  }
  let room = null;
  let other = null;      // a new room's name, while it is being written
  if (house.home && e.how !== "code") {
    const label = el("label", "", t("emkays.room"));
    room = el("select");
    label.append(room);
    other = Object.assign(el("input"), { type: "text", maxLength: 40, autocomplete: "off", hidden: true, placeholder: t("emkays.room.name"), ariaLabel: t("emkays.room.name") });
    room.addEventListener("change", () => {
      other.hidden = room.value !== "+";
      if (room.value === "+") other.focus();
      else void run({ do: "room", room: room.value });
    });
    other.addEventListener("change", async () => {
      const wanted = other.value.trim();
      if (!wanted) return;
      other.value = "";
      other.hidden = true;
      await run({ do: "room", name: wanted });
    });
    about.append(label, other, el("p", "hint", t("emkays.room.hint")));
  }
  let control = null;
  if (e.how === "self") {
    const label = el("label", "house-tick");
    control = Object.assign(el("input"), { type: "checkbox" });
    control.addEventListener("change", () => void run({ do: "control", on: control.checked }));
    label.append(control, el("span", "", t("emkays.control")));
    about.append(label, el("p", "hint", t("emkays.control.hint")));
  }
  let reminders = null;
  if (e.how !== "code") {
    const label = el("label", "house-tick");
    reminders = Object.assign(el("input"), { type: "checkbox" });
    reminders.addEventListener("change", () => void run({ do: "reminders", on: reminders.checked }));
    label.append(reminders, el("span", "", t("emkays.reminders")));
    about.append(label, el("p", "hint", t("emkays.reminders.hint")));
  }
  let sure = false;
  const away = button(w("emkay-home.list.remove"), async () => {
    if (!sure) { sure = true; away.textContent = t("skill.remove.sure"); return; }
    if (await run({ do: "remove" })) back();
  });
  const draw = () => {
    state.classList.toggle("house-quiet", !e.here);
    state.textContent = [emkayHere(e), emkayHow(e)].join(" · ");
    say.hidden = !e.say;
    if (name && document.activeElement !== name) name.value = e.name;
    if (control) control.checked = !!e.control;
    if (reminders) reminders.checked = e.reminders !== false;
    if (room && other.hidden) {
      room.replaceChildren(new Option(t("emkays.room.none"), ""), ...house.rooms.map((r) => new Option(r.name, r.id)), new Option(t("emkays.room.new"), "+"));
      room.value = e.room || "";
    }
  };
  draw();
  const who = e.how !== "code" ? whoCard(e.id) : null;
  page.append(card, ...(about.children.length ? [about] : []), ...(who ? [who.card] : []), away);
  const timer = setInterval(async () => {
    if (document.hidden) return;
    const next = await api("/api/emkays").catch(() => null);
    const it = next?.emkays.find((x) => x.id === e.id);
    if (it && page.isConnected) { house = next; e = it; draw(); void who?.look(); }
  }, 5000);
  host.showPage(page, { id: `emkay:${e.id}`, title: e.name, closeLabel: t("shell.close"), backLabel: t("nav.back"), onBack: back, onClose: () => clearInterval(timer) });
}

// the people of the house (people.py): who uses the Emkays, whose each is, and who is at it now. What needs an answer is
// first: somebody the home knows, and a lesson nobody could say whose was
const FACES = { cat: "🐱", dog: "🐶", fox: "🦊", bear: "🐻", rabbit: "🐰", owl: "🦉", fish: "🐟", frog: "🐸",
  flower: "🌼", tree: "🌳", sun: "☀️", moon: "🌙", star: "⭐", boat: "⛵", ball: "⚽", book: "📖" };
const PEOPLE = `data:image/svg+xml;base64,${btoa("<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='#fff' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'><circle cx='9' cy='8' r='4'/><path d='M2 21v-1a6 6 0 0 1 6-6h2a6 6 0 0 1 6 6v1'/><path d='M16 4.3a4 4 0 0 1 0 7.4M18 14.4a6 6 0 0 1 4 5.6v1'/></svg>")}`;      // the panel has none
const peopleNow = () => api("/api/people").catch(() => null);
const doPeople = (body) => api("/api/people", body).then((r) => !!r.ok).catch(() => false);
/** How old somebody is, and whether they added themselves ("Hi, I'm Peter"). */
const personAbout = (p) => [p.age != null ? t("people.age", { age: p.age }) : "", p.added === "self" ? t("people.self") : ""];
/** The line under a person: looks after the place, how old, and the Emkays that are theirs. */
const personLine = (p, house) => [p.manages ? t("people.manages") : "", ...personAbout(p), ...house.emkays.filter((e) => e.whose === p.id).map((e) => e.name)].filter(Boolean).join(" · ");

async function openPeople() {
  const back = () => void openEmkays();
  const again = () => void openPeople();
  let now = await peopleNow();
  let drawn = JSON.stringify(now);
  const page = el("div", "house-skills");
  const asked = el("div", "house-asks");
  const lead = el("p", "house-wait");
  let rows = el("div");
  const act = (body) => async () => {
    if (await doPeople(body)) return look(true);
    lead.textContent = w("emkay-home.err.failed") || t("store.no_answer");
  };
  const asks = () => [
    ...(now?.people ?? []).filter((p) => p.waiting).map((p) => askCard({
      title: t("people.waiting", { name: p.name }),
      text: personAbout(p).filter(Boolean).join(" · "),
      buttons: [[t("people.waiting.yes"), act({ do: "approve", person: p.id })], [t("people.waiting.no"), act({ do: "remove", person: p.id })]],
    })),
    ...(now?.known ?? []).map((k) => knownCard(k, now, act)),
    ...(now?.aside ?? []).map((a) => askCard({
      title: t("people.aside", { name: a.name }),
      text: [first(a.subject), a.total ? t("people.aside.right", { right: a.right, total: a.total }) : ""].filter(Boolean).join(" · "),
      small: [a.where, when(a.at)].filter(Boolean).join(" · "),
      buttons: [[t("people.aside.yes"), act({ do: "settle", teacher: a.teacher, lesson: a.id, counts: true })],
        [t("people.aside.no"), act({ do: "settle", teacher: a.teacher, lesson: a.id, counts: false })]],
    })),
  ];
  const fill = async () => {
    lead.textContent = !now ? t("store.no_answer") : !now.running ? t("people.starting") : [t("people.lead"), now.cloud ? t("people.cloud") : ""].filter(Boolean).join(" ");
    const all = !now?.running ? [] : [
      { id: "person-new", label: t("people.add"), icon: "/static/nav/more.svg", open: (b) => openPerson(null, now, b) },
      ...now.people.filter((p) => !p.waiting).map((p) => ({ id: `person-${p.id}`, label: p.name, face: FACES[p.picture] || p.name.charAt(0).toUpperCase(), line: personLine(p, now), group: t(`people.group.${now.kind}`), open: (b) => openPerson(p, now, b) })),
      { id: "people-place", label: t("people.kind"), icon: "/static/nav/home.svg", line: t(`people.kind.${now.kind}`), group: t("people.place"), open: (b) => openPlace(now, b) },
    ];
    asked.replaceChildren(...asks());
    const next = await menu(all, again);
    rows.replaceWith(next);
    rows = next;
  };
  const look = async (must) => {
    const next = await peopleNow();
    if (!next || (!must && JSON.stringify(next) === drawn)) return;
    now = next;
    drawn = JSON.stringify(now);
    await fill();
  };
  page.append(lead, asked, rows);
  await fill();
  const timer = setInterval(() => { if (!document.hidden && page.isConnected) void look(); }, 6000);
  host.showPage(page, { id: "house-people", title: t("people.title"), closeLabel: t("shell.close"), backLabel: t("nav.back"), onBack: back, onClose: () => clearInterval(timer) });
}

/** Somebody the home or the network scanner knows, and nobody here is linked to: who is it? The one the plugin suggests
 * is chosen, and still needs a yes; never put together by the name alone. A phone is only ever somebody on the list. */
function knownCard(k, now, act) {
  const phone = k.kind === "phone";
  const list = now.people.filter((p) => !p.waiting);
  const who = el("label", "house-who", t("people.known.who"));
  const pick = el("select");
  pick.replaceChildren(new Option(t("people.known.choose"), ""), ...list.map((p) => new Option(p.name, p.id)));
  pick.value = list.some((p) => p.id === k.same) ? k.same : "";
  who.append(pick);
  const link = async () => {
    if (!pick.value) return pick.focus();
    await act({ do: "link", sources: k.sources, person: pick.value })();
  };
  const buttons = [
    ...(list.length ? [[t("people.known.link"), link]] : []),
    ...(phone ? [] : [[list.length ? t("people.known.other", { name: k.name }) : t("people.add.go"), act({ do: "add", sources: k.sources })]]),
    [t(phone ? "people.known.never" : "people.known.no"), act({ do: "no", sources: k.sources })],
  ];
  const card = askCard({ title: phone ? t("people.phone", { name: k.name }) : t("people.known", { hub: k.hub, name: k.name }), buttons });
  if (list.length) {
    card.querySelector(".house-ask-text").append(who);
    const yes = card.querySelector(".house-row button");
    const ready = () => { yes.setAttribute("aria-disabled", String(!pick.value)); };
    pick.addEventListener("change", ready);
    ready();
  }
  return card;
}

/** What somebody is linked to: a hub's person, a phone. It says whether they are home, never who is at an Emkay. */
function linksCard(p, run) {
  const card = el("div", "card");
  card.append(el("h2", "", t("people.links")));
  for (const l of p.links) {
    const row = el("div", "house-row house-link");
    const away = Object.assign(el("button", "", t("people.unlink")), { type: "button" });
    let sure = false;
    away.addEventListener("click", async () => {
      if (!sure) { sure = true; away.textContent = t("people.unlink.sure"); return; }
      if (await run({ do: "unlink", source: l.source })) row.remove();
      if (!card.querySelector(".house-link")) card.remove();
    });
    row.append(el("span", "", `${l.kind === "phone" ? t("people.links.phone") : l.hub} · ${l.name}`), away);
    card.append(row);
  }
  card.append(el("p", "hint", t("people.links.hint", { name: p.name })));
  return card;
}

/** Somebody's own page, or somebody new: a name, a picture, and whether they look after the place. */
function openPerson(p, house, back) {
  const page = el("div", "cp-page house-hub house-emkay");
  const msg = el("p", "cp-msg");
  msg.setAttribute("role", "status");
  msg.hidden = true;
  const run = async (body) => {
    msg.hidden = true;
    const ok = await doPeople({ person: p?.id, ...body });
    if (!ok) { msg.hidden = false; msg.className = "cp-msg bad"; msg.textContent = w("emkay-home.err.failed") || t("store.no_answer"); }
    return ok;
  };
  const mine = { name: p?.name ?? "", picture: p?.picture ?? "", manages: !!p?.manages };
  /** Somebody there already is changed at once; somebody new when they are added. */
  const set = (what) => { Object.assign(mine, what); return p ? run({ do: "put", ...what }) : true; };
  const form = el("form", "card");
  const label = el("label", "", t("emkays.name"));
  const name = Object.assign(el("input"), { type: "text", maxLength: 40, autocomplete: "off", value: mine.name, required: true });
  name.addEventListener("change", async () => {
    const wanted = name.value.trim();
    if (p && !wanted) { name.value = mine.name; return; }
    if (wanted !== mine.name && await set({ name: wanted }) && p) {
      const title = page.closest(".page, section, dialog")?.querySelector("h1, h2");
      if (title) title.textContent = wanted;
    }
  });
  label.append(name);
  // the year of birth, so the age is still right next year; empty is not known
  mine.born = p?.age != null ? house.year - p.age : "";
  const bornLabel = el("label", "", t("people.born"));
  const born = Object.assign(el("input"), { type: "number", min: house.year - house.oldest, max: house.year, step: 1, inputMode: "numeric", placeholder: t("people.born.none"), value: mine.born });
  const old = el("p", "hint");
  const age = () => { old.textContent = mine.born === "" ? t("people.born.hint") : t("people.age", { age: house.year - mine.born }); };
  born.addEventListener("change", async () => {
    const year = born.value.trim() === "" ? "" : Number(born.value);
    // a year once given can be changed, not taken away
    if ((year === "" && p && mine.born !== "") || (year !== "" && !(Number.isInteger(year) && year >= house.year - house.oldest && year <= house.year))) { born.value = mine.born; return; }
    if (year !== mine.born && await set({ born: year })) age();
    else born.value = mine.born;
  });
  bornLabel.append(born);
  age();
  const pictures = el("div", "house-faces");
  pictures.setAttribute("role", "group");
  pictures.setAttribute("aria-label", t("people.picture"));
  const draw = () => { for (const b of pictures.children) b.setAttribute("aria-pressed", String(b.dataset.face === mine.picture)); };
  for (const id of house.pictures) {
    const b = Object.assign(el("button", "", FACES[id] || id), { type: "button" });
    b.dataset.face = id;
    b.addEventListener("click", async () => { await set({ picture: mine.picture === id ? "" : id }); draw(); });
    pictures.append(b);
  }
  draw();
  const tick = el("label", "house-tick");
  const manages = Object.assign(el("input"), { type: "checkbox", checked: mine.manages });
  manages.addEventListener("change", () => void set({ manages: manages.checked }));
  tick.append(manages, el("span", "", t("people.manages")));
  if (p?.added === "self") form.append(el("p", "hint", t(p.waiting ? "people.self.waiting" : "people.self.hint")));
  form.append(label, bornLabel, old, el("span", "", t("people.picture")), pictures, tick, el("p", "hint", t("people.manages.hint")));
  if (!p) form.append(Object.assign(el("button", "house-yes", t("people.add.go")), { type: "submit" }));
  form.append(msg);
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (p) return name.blur();
    mine.name = name.value.trim();
    if (mine.name && await run({ do: "put", ...mine })) back();
  });
  page.append(form);
  if (p) {
    if (p.links?.length) page.append(linksCard(p, run));
    page.append(threePictures(p, house, run));
    // what the teachers keep is known by the name: with two of the same name it is the other's too
    const plain = (s) => s.toLowerCase().split(/\s+/).filter(Boolean).join(" ");
    const shared = house.people.some((q) => q.id !== p.id && plain(q.name) === plain(p.name));
    const learned = Object.assign(el("input"), { type: "checkbox" });
    const too = el("label", "house-tick");
    too.append(learned, el("span", "", t("people.remove.learned")));
    let sure = false;
    const away = Object.assign(el("button", "", t("people.remove")), { type: "button" });
    away.addEventListener("click", async () => {
      if (!sure) { sure = true; away.textContent = t("people.remove.sure", { name: mine.name }); return; }
      if (await run({ do: "remove", learned: learned.checked })) back();
    });
    const hint = el("p", "hint", t(shared ? "people.remove.shared" : "people.remove.hint"));
    learned.addEventListener("change", () => { hint.textContent = t(learned.checked ? "people.remove.gone" : "people.remove.hint"); sure = false; away.textContent = t("people.remove"); });
    page.append(...(shared ? [] : [too]), hint, away);
  }
  host.showPage(page, { id: `person:${p?.id ?? "new"}`, title: p?.name ?? t("people.add"), closeLabel: t("shell.close"), backLabel: t("nav.back"), onBack: back });
}

/** The three pictures somebody shows that it is them with, on a screen they share. Chosen here, in order; never shown again. */
function threePictures(p, house, run) {
  const card = el("div", "card");
  const lead = el("p", "hint", t("people.three.hint"));
  const chosen = el("p", "house-three");
  chosen.setAttribute("role", "status");
  const faces = el("div", "house-faces");
  faces.setAttribute("role", "group");
  faces.setAttribute("aria-label", t("people.three"));
  const go = Object.assign(el("button", ""), { type: "button" });
  const none = Object.assign(el("button", "", t("people.three.none")), { type: "button" });
  let picked = null;        // while they are being chosen
  const draw = (done) => {
    faces.hidden = !picked || picked.length === 3;
    chosen.hidden = !picked && !done;
    chosen.className = done ? "" : "house-three";
    chosen.textContent = done || [0, 1, 2].map((i) => FACES[picked?.[i]] || "○").join(" ");
    go.textContent = !picked ? t(p.pictures ? "people.three.change" : "people.three.choose") : t(picked.length === 3 ? "people.three.save" : "people.three.again");
    go.className = picked?.length === 3 ? "house-yes" : "";
    none.hidden = !p.pictures || !!picked;
  };
  for (const id of house.pictures) {
    const b = Object.assign(el("button", "", FACES[id] || id), { type: "button" });
    b.addEventListener("click", () => { if (picked?.length < 3) { picked.push(id); draw(); } });
    faces.append(b);
  }
  go.addEventListener("click", async () => {
    if (picked?.length !== 3) { picked = []; return draw(); }
    if (!await run({ do: "pictures", pictures: picked })) return;
    p.pictures = true; picked = null; draw(t("people.three.done"));
  });
  none.addEventListener("click", async () => { if (await run({ do: "pictures", pictures: [] })) { p.pictures = false; draw(); } });
  draw();
  card.append(el("h2", "", t("people.three")), lead, chosen, faces, go, none);
  return card;
}

/** What kind of place it is, and whether its Emkays may know who is on the list. */
function openPlace(house, back) {
  const page = el("div", "cp-page house-hub house-emkay");
  const card = el("div", "card");
  const msg = el("p", "cp-msg");
  msg.setAttribute("role", "status");
  msg.hidden = true;
  const label = el("label", "", t("people.kind"));
  const kind = el("select");
  kind.append(...house.kinds.map((k) => new Option(t(`people.kind.${k}`), k)));
  const tick = el("label", "house-tick");
  const show = Object.assign(el("input"), { type: "checkbox" });
  // somebody new, who says "Hi, I'm Peter"
  const newLabel = el("label", "", t("people.new"));
  const fresh = el("select");
  fresh.append(...house.news.map((n) => new Option(t(`people.new.${n}`), n)));
  const freshHint = el("p", "hint");
  const ageTick = el("label", "house-tick");
  const age = Object.assign(el("input"), { type: "checkbox" });
  const all = [kind, show, fresh, age];
  const draw = () => {
    kind.value = house.kind; show.checked = house.show; fresh.value = house.new; age.checked = house.age;
    freshHint.textContent = t(`people.new.${house.new}.hint`);
    ageTick.hidden = house.new === "off";
  };
  const run = async (body) => {
    const was = [house.show, house.new, house.age].join();
    for (const x of all) x.disabled = true;
    const ok = await doPeople({ do: "place", ...body });
    house = (await peopleNow()) ?? house;
    for (const x of all) x.disabled = false;
    msg.className = ok ? "cp-msg" : "cp-msg bad";
    msg.textContent = !ok ? w("emkay-home.err.failed") || t("store.no_answer") : [house.show, house.new, house.age].join() !== was ? t("people.wait") : "";
    msg.hidden = !msg.textContent;
    draw();
  };
  kind.addEventListener("change", () => void run({ kind: kind.value }));
  show.addEventListener("change", () => void run({ show: show.checked }));
  fresh.addEventListener("change", () => void run({ new: fresh.value }));
  age.addEventListener("change", () => void run({ age: age.checked }));
  label.append(kind);
  tick.append(show, el("span", "", t("people.show")));
  newLabel.append(fresh);
  ageTick.append(age, el("span", "", t("people.new.age")));
  draw();
  card.append(label, tick, el("p", "hint", t("people.show.hint")), newLabel, freshHint, ageTick, msg);
  page.append(card);
  host.showPage(page, { id: "house-place", title: t("people.place"), closeLabel: t("shell.close"), backLabel: t("nav.back"), onBack: back });
}

/** On an Emkay's page: whose it is, and who is at it now. Nothing before there is somebody on the list. */
function whoCard(cid) {
  const card = el("div", "card");
  card.hidden = true;
  const field = (text) => {
    const label = el("label", "", text);
    const pick = el("select");
    label.append(pick);
    return [label, pick];
  };
  const [whoseLabel, whose] = field(t("people.whose"));
  const [atLabel, who] = field(t("people.now"));
  const state = el("p", "");
  const yes = Object.assign(el("button", "house-yes"), { type: "button" });
  const msg = el("p", "cp-msg bad");
  msg.setAttribute("role", "status");
  msg.hidden = true;
  let it = null;
  const run = async (body) => {
    const ok = await doPeople({ emkay: cid, ...body });
    msg.textContent = ok ? "" : w("emkay-home.err.failed") || t("store.no_answer");
    msg.hidden = ok;
    await look();
  };
  whose.addEventListener("change", () => void run({ do: "give", person: whose.value }));
  who.addEventListener("change", () => void run({ do: "now", person: who.value }));
  yes.addEventListener("click", () => void run({ do: "now", person: it.now }));
  const look = async () => {
    const house = await peopleNow();
    if (!house) return;
    it = house.emkays.find((e) => e.id === cid);
    card.hidden = !it || !house.people.length;
    if (card.hidden) return;
    const names = house.people.map((p) => new Option(p.name, p.id));
    if (document.activeElement !== whose) {
      whose.replaceChildren(new Option(t("people.everybody"), ""), ...names);
      whose.value = it.whose;
    }
    if (document.activeElement !== who) {
      who.replaceChildren(new Option(t("people.nobody"), ""), ...names.map((o) => o.cloneNode(true)));
      who.value = it.now;
    }
    const name = house.people.find((p) => p.id === it.now)?.name;
    const only = !!name && it.level < 3;      // they said so, and nobody has confirmed it
    state.hidden = yes.hidden = !only;
    state.textContent = only ? t("people.now.said", { name }) : "";
    yes.textContent = only ? t("people.now.yes", { name }) : "";
  };
  card.append(whoseLabel, el("p", "hint", t("people.whose.hint")), atLabel, state, yes, el("p", "hint", t("people.now.hint")), msg);
  void look();
  return { card, look };
}

// the skills in the house (shelf.py): first how to get more, then what was fetched or made here, then what came with
// the house – there only those with a page of their own, and the rest a tap further in
/** Every skill with its name, words and picture in this language, and the pages it has. */
async function skillsNow() {
  const got = await api("/api/shelf").catch(() => null);
  if (!got) return null;
  const nav = await panel.nav();
  const tail = (p) => pipName(p).replace(/^ovos-(skill|phal-plugin)-/, "");
  return Promise.all(got.skills.map(async (s) => {
    const { entry, texts } = await storeEntry(s.package);
    return { ...s, name: s.title || texts.name || first(tail(s.package).replaceAll("-", " ")), text: texts.description || s.summary,
      image: entry?.icon || "", say: texts.examples ?? [],
      // its settings, and the page of the plugin it is the voice of (the calendar, the home)
      pages: nav.pages.filter((p) => !p.builtin && p.package && tail(p.package) === tail(s.package)) };
  })).then((all) => all.sort((a, b) => a.name.localeCompare(b.name, lang())));
}
const skillFrom = (s) => (s.from === "house" ? t("skill.house") : s.from === "hand" ? t("skill.hand") : s.from === "own" ? t("skill.own") : t("skill.github"));
const skillState = (s) => (s.state === "on" ? t("skill.on") : s.state === "off" ? t("front.off") : s.state === "idle" ? t("skill.idle")
  : s.state === "coming" ? t("skill.coming") : s.state === "failed" ? w("emkay-home.kept.failed") : "");
const skillRow = (s, group) => ({ id: `skill-${pipName(s.package)}`, label: s.name, group, image: s.image, icon: at("/static/nav/page-skill.svg"),
  line: [["on", ""].includes(s.state) ? "" : skillState(s), s.from === "house" ? s.text : skillFrom(s)].filter(Boolean).join(" · "),
  open: (back) => openSkill(s, back) });

/** A page of rows that follows how the skills are, while it is shown. `make` gives its rows. */
async function skillList(id, title, make, back, search) {
  const again = () => void skillList(id, title, make, back, search);
  let all = await skillsNow();
  let drawn = JSON.stringify(all);
  const page = el("div", "house-skills");
  let rows = el("div");
  const fill = async () => {
    const now = await menu(all ? make(all) : make([]), again);
    rows.replaceWith(now);
    rows = now;
    find();
  };
  const field = Object.assign(el("input"), { type: "search", placeholder: t("skill.find"), ariaLabel: t("skill.find") });
  const find = () => {
    const q = field.value.trim().toLowerCase();
    for (const r of rows.querySelectorAll(".cp-row")) r.hidden = !!q && !r.textContent.toLowerCase().includes(q);
  };
  field.addEventListener("input", find);
  if (search) page.append(field);
  page.append(rows);
  await fill();
  if (!all) page.append(el("p", "house-wait", t("store.no_answer")));
  const timer = setInterval(async () => {
    if (document.hidden) return;
    const now = await skillsNow();
    if (!page.isConnected || !now || JSON.stringify(now) === drawn) return;
    all = now;
    drawn = JSON.stringify(all);
    await fill();
  }, 6000);
  host.showPage(page, { id, title, closeLabel: t("shell.close"), backLabel: t("nav.back"), onBack: back, onClose: () => clearInterval(timer) });
}

const openSkills = () => skillList("house-skills", w("nav.skills") || "Skills", (all) => {
  const came = all.filter((s) => s.from === "house");
  const paged = came.filter((s) => s.pages.length && !s.new);
  return [
    { id: "store", label: t("front.get"), icon: at("/static/nav/library.svg"), line: how?.fits ? t("front.fits", { n: how.fits }) : "", open: () => void openStore() },
    { id: "blocks", label: t("front.make"), icon: at("/static/nav/page-skill.svg"), line: "Emkay Blocks", open: () => void openFromPanel("house.blocks") },
    // what an update brought, once: gone back from the page, it is one of the others
    ...came.filter((s) => s.new).map((s) => skillRow(s, t("skill.new"))),
    ...all.filter((s) => s.from !== "house").map((s) => skillRow(s, t("skill.mine"))),
    ...paged.map((s) => skillRow(s, t("skill.house"))),
    ...(came.length ? [{ id: "all-skills", label: t("skill.all", { n: came.length }), icon: at("/static/nav/more.svg"), group: t("skill.house"),
      open: (back) => skillList("house-skills-all", t("skill.house"), (now) => now.filter((s) => s.from === "house").map((s) => skillRow(s)), back, true) }] : []),
    { id: "emkay-home-skills", label: t("skill.other"), group: t("skill.more") },
  ];
}, async () => {
  if (how?.new && await api("/api/shelf", { do: "seen" }).catch(() => null)) how.new = 0;
  void openFront();
});

/** A skill's own page: what it does, what to say to it, its settings, and turning it off or away. */
function openSkill(s, back) {
  const again = () => openSkill(s, back);
  const page = el("div", "cp-page house-hub house-skill");
  const card = el("div", "card");
  const head = el("div", "house-skill-head");
  if (s.image) head.append(picture(s.image));
  const said = el("div");
  const state = el("p", "house-state");
  said.append(state);
  if (s.text) said.append(el("p", "", s.text));
  head.append(said);
  const msg = el("p", "cp-msg");
  msg.setAttribute("role", "status");
  msg.hidden = true;
  card.append(head);
  if (s.say.length) {
    card.append(el("p", "house-wait", t("store.install.say")));
    const list = el("ul", "house-say");
    for (const x of s.say.slice(0, 4)) list.append(el("li", "", x));
    card.append(list);
  }
  const row = el("div", "house-row");
  const draw = () => {
    state.classList.toggle("house-bad", s.state === "failed");
    state.classList.toggle("house-quiet", s.state !== "on" && s.state !== "failed");
    state.textContent = [skillState(s), skillFrom(s), s.version].filter(Boolean).join(" · ");
    row.replaceChildren(...buttons());
  };
  /** Do it, and look at the skill again. */
  const run = async (what) => {
    for (const x of row.children) x.disabled = true;
    msg.hidden = false;
    msg.className = "cp-msg";
    msg.textContent = "…";
    const got = await api("/api/shelf", { do: what, package: s.package }).catch(() => null);
    msg.hidden = !!got?.ok;
    msg.className = "cp-msg bad";
    msg.textContent = w("emkay-home.err.failed") || t("store.no_answer");
    if (got?.ok && what === "remove") {
      justInstalled.delete(pipName(s.package));
      return back();
    }
    s = (await skillsNow())?.find((x) => x.package === s.package) ?? s;
    draw();
  };
  const button = (label, go) => {
    const x = Object.assign(el("button", "", label), { type: "button" });
    x.addEventListener("click", go);
    return x;
  };
  const buttons = () => {
    const all = [];
    if (s.edit) all.push(button(w("emkay-home.skills.edit"), () => void openFromPanel("skill", { name: s.package })));
    if (["on", "idle", "off"].includes(s.state)) all.push(button(t(s.state === "off" ? "skill.turn_on" : "skill.turn_off"), () => void run(s.state === "off" ? "on" : "off")));
    if (s.from !== "house") {
      let sure = false;
      const away = button(w("emkay-home.list.remove"), () => {
        if (sure) return void run("remove");
        sure = true;
        away.textContent = t("skill.remove.sure");
      });
      all.push(away);
    }
    return all;
  };
  card.append(row, msg);
  page.append(card);
  draw();
  const timer = setInterval(async () => {      // one on its way in: until it is there
    if (document.hidden || !["coming", ""].includes(s.state)) return;
    const now = (await skillsNow())?.find((x) => x.package === s.package);
    if (now && page.isConnected && now.state !== s.state) { s = now; draw(); }
  }, 6000);
  host.showPage(page, { id: `skill:${s.package}`, title: s.name, closeLabel: t("shell.close"), backLabel: t("nav.back"), onBack: back, onClose: () => clearInterval(timer) });
  if (s.pages.length) {
    // its pages: one is simply its settings; where it has more, each by its own name
    void menu(s.pages.map((p) => ({ id: p.id, ...(s.pages.length === 1 ? { label: t("skill.settings") } : {}) })), again).then((m) => card.after(m));
  }
}

const hubs = {
  emkays: () => openEmkays(),
  skills: () => openSkills(),
  home: async () => {
    const nav = await panel.nav();
    const rest = nav.pages.filter((p) => p.group === "home" && p.id !== "home").map((p) => ({ id: p.id }));
    return list("house-home", (await pageName("home")), () => [
      { id: "home", label: t("front.devices"), line: how?.devices ? t("front.home.n", { devices: how.devices, rooms: how.rooms }) : "" },
      ...rest,
      ...((how?.hubs ?? []).filter((b) => b.on).map((b) => hubRow(b, "Hubs"))),
      { id: "add-hub", page: "home", label: t("front.hub.add"), icon: at("/static/nav/more.svg"), group: "Hubs",
        line: (how?.hubs ?? []).filter((b) => !b.on).map((b) => b.name).join(", "),
        open: (back) => list("house-hubs", t("front.hub.add"), () => (how?.hubs ?? []).filter((b) => !b.on).map((b) => hubRow(b)), back) },
    ]);
  },
  "emkay-home-speech": () => list("house-talk", t("front.talk"), () => [
    { id: "emkay-home-speech", line: how ? first(w(`emkay-home.house.${how.house.speech}`)) : "" },
    { id: "emkay-home-assistant", line: how ? how.assistant || t("front.off") : "" },
  ]),
};
async function pageName(id) {
  const p = (await panel.nav()).pages.find((x) => x.id === id);
  return (p?.key && words[p.key]) || p?.label || id;
}

/** The pages under the tiles. */
const PLACED = new Set(["emkay-home", "emkay-home-add", "emkay-home-house", "skills", "emkay-home-skills", "emkay-home-speech", "emkay-home-assistant", "emkay-home-guardian", "emkay-home-ha"]);

/** How a pinned page is shown on the front. The three that have their place inside another tile are left out. */
const TILES = {
  "emkay-home": () => ({ label: "Emkays", open: () => void hubs.emkays() }),
  skills: () => ({ open: () => void hubs.skills() }),
  home: () => ({ open: () => void hubs.home() }),
  "emkay-home-speech": () => ({ label: t("front.talk"), open: () => void hubs["emkay-home-speech"]() }),
  "emkay-home-guardian": () => ({ label: t("front.private") }),
  "emkay-home-assistant": () => ({ hidden: true }),
  "emkay-home-ha": () => ({ hidden: true }),
  "emkay-home-lang": () => ({ hidden: true }),
};

settings = lib.createSettings(host, {
  panel,
  lang: () => lang(),
  lock,
  words: () => ({
    settings: "Emkay Home", all: t("front.more"), close: t("shell.close"), back: t("nav.back"),
    setup: t("shell.setup"), panel: t("shell.panel"),
  }),
  around: front,
  tile: (p) => TILES[p.id]?.() ?? null,
  // "Everything else" is what isn't under a tile already; the whole panel, its last row, has it all
  leaveOut: (p) => p.group === "home" || PLACED.has(p.id),
  // the panel's own pages, in a page of this one's look, from the panel's own port (its pages want its root)
  // (in Home Assistant they are opened beside it: that address has a certificate and a sign-in of its own)
  frameInPage: !info.ingress,
  ...(info.ingress ? { openFrame: (path) => void window.open(`${panelBase()}/${String(path).replace(/^\//, "")}`, "_blank", "noopener") } : {}),
  frameUrl: (path) => `${panelBase()}/${String(path).replace(/^\//, "")}`,
});

// --- the skill store -----------------------------------------------------------
// store.emkay.ai in a frame, as in an Emkay (its app.js openStore): the store asks what is around it, and the house
// says what is installed and what fits (kept.py), so only that is shown. Get posts the package here, and one page
// (ovos-gui-web installPackage) says what it is and installs it with the house's control panel.
const STORE = "https://store.emkay.ai";
const PACKAGE = /^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$/;
const pipName = (p) => String(p || "").toLowerCase().replace(/[-_.]+/g, "-");
let storeFrame = null;
let storeCatalog = null;
const justInstalled = new Set();   // from here: the house's own look at it (kept.py) comes a little later

/** What the store says about a package: its texts in this language, its picture. */
async function storeEntry(pkg) {
  storeCatalog ??= fetch(`${STORE}/data/skills.json`, { cache: "no-cache" }).then((r) => (r.ok ? r.json() : [])).catch(() => []);
  const entry = (await storeCatalog).find((s) => pipName(s.package) === pipName(pkg));
  const all = entry?.texts || {};
  return { entry, texts: all[matchLang(lang(), Object.keys(all)) || "en-us"] || all["en-us"] || {} };
}

/** A card with a question: a picture, what it is about, and its buttons. `done` is called after an answer. */
function askCard({ icon, title, text, small, note, bad, buttons = [] }, done = () => {}) {
  const c = el("div", "house-ask");
  if (icon) c.append(Object.assign(document.createElement("img"), { alt: "", src: icon }));
  const said = el("div", "house-ask-text");
  said.append(el("strong", "", title));
  if (text) said.append(el("p", "", text));
  if (small) said.append(el("small", "", small));
  if (note) said.append(el("p", bad ? "house-bad" : "house-wait", note));
  c.append(said);
  const row = el("div", "house-row");
  buttons.forEach(([label, go], n) => {
    const b = Object.assign(el("button", n ? "" : "house-yes", label), { type: "button" });
    b.addEventListener("click", async () => {
      for (const x of row.children) x.disabled = true;
      await go();
      for (const x of row.children) x.disabled = false;
      done();
    });
    row.append(b);
  });
  if (buttons.length) c.append(row);
  return c;
}

/** What the house needs an answer to, on the front while it is shown: an Emkay that wants to be one of the house's
 * (app.py Joins), and a skill an Emkay asks for (asks.py). With no Emkay in the house yet: adding one. On the page
 * *Emkays* only the first (`withSkills`). */
function showAsks(box, noEmkays, withSkills = true) {
  let stopped = false;
  let drawn = "";
  const card = (what) => askCard(what, () => { drawn = ""; if (!stopped) void look(); });
  const joinCard = (j) => card({
    title: `${w("emkay-home.join.title")}: ${j.name}`, small: [j.model, j.ip].filter(Boolean).join(" · "),
    buttons: [[w("emkay-home.join.allow"), () => api("/api/joins", { ref: j.ref, allow: true }).catch(() => {})],
      [w("emkay-home.join.refuse"), () => api("/api/joins", { ref: j.ref, allow: false }).catch(() => {})]],
  });
  const skillCard = async (a) => {
    const { entry, texts } = await storeEntry(a.package);
    const name = texts.name || a.package;
    const say = (allow) => () => api("/api/skill-asks", { ref: a.ref, allow }).catch(() => {});
    return card({
      icon: entry?.icon, title: t("ask.title", { who: a.who, name }), text: texts.description, small: name !== a.package ? a.package : "",
      note: a.state === "failed" ? t("store.install.failed", { name }) : a.state === "running" ? t("store.install.running", { name }) : "",
      bad: a.state === "failed",
      buttons: a.state === "running" ? [] : [[t(a.state === "failed" ? "store.install.again" : "ask.yes"), say(true)], [t("ask.no"), say(false)]],
    });
  };
  const look = async () => {
    const [joins, skills] = await Promise.all([api("/api/joins").catch(() => null), withSkills ? api("/api/skill-asks").catch(() => null) : null]);
    if (stopped || (!joins && !skills)) return;
    const none = noEmkays() && !joins?.joins.length;
    const now = JSON.stringify([joins?.joins, skills?.asks, none]);
    if (now === drawn) return;
    drawn = now;
    const cards = [...(joins?.joins ?? []).map(joinCard), ...(await Promise.all((skills?.asks ?? []).map(skillCard)))];
    if (none) {
      cards.push(card({ title: w("emkay-home.house.emkays.none"), buttons: [[`＋ ${t("add.title")}`,
        async () => settings.page({ id: "emkay-home-add", path: "/emkay-home-add", label: t("add.title") }, () => void openFront())]] }));
    }
    if (!stopped) box.replaceChildren(...cards);
  };
  void look();
  const timer = setInterval(() => { if (!document.hidden) void look(); }, 4000);
  return () => { stopped = true; clearInterval(timer); };
}

/** Tell the store what the house has. While the house is still looking the store through, nothing fits yet. */
async function tellStore() {
  const has = await api("/api/store/house").catch(() => null);
  storeFrame?.contentWindow?.postMessage(
    { emkayHas: { installed: [...(has?.installed || []), ...justInstalled], fits: has?.fits || [], house: true, here: false } }, STORE);
  return has;
}

async function openStore() {
  const has = await api("/api/store/house").catch(() => null);
  const box = document.createElement("div");
  box.className = "house-store";
  if (!has?.fits) {
    const wait = Object.assign(document.createElement("p"), { className: "house-wait", textContent: t(has ? "store.looking" : "store.no_answer") });
    const again = Object.assign(document.createElement("button"), { type: "button", textContent: t("shell.again") });
    again.addEventListener("click", () => void openStore());
    box.append(wait, again);
  } else {
    storeFrame = Object.assign(document.createElement("iframe"), {
      title: t("menu.store"),
      src: `${STORE}/?in=emkay&bare=1&place=home&lang=${encodeURIComponent(lang())}&app=${encodeURIComponent(location.origin)}`,
    });
    box.append(storeFrame);
  }
  host.showPage(box, { id: "store", title: t("menu.store"), closeLabel: t("shell.close"), backLabel: t("nav.back"), onBack: () => void hubs.skills() });
}

/** Get: the package's own page. Closed, it is the store again, which then says Installed. */
async function installFromStore(pkg) {
  const { entry, texts } = await storeEntry(pkg);
  const has = await api("/api/store/house").catch(() => null);
  const k = { title: "title", where: "where", install: "install", notNow: "not_now", installed: "installed", checking: "checking",
    downgrades: "downgrades", anyway: "anyway", wouldFail: "would_fail", cancel: "cancel", running: "running", done: "done", say: "say",
    failed: "failed", again: "again", details: "details", busy: "busy", locked: "locked", unknown: "unknown" };
  const words = Object.fromEntries(Object.entries(k).map(([w, key]) => [w, t(`store.install.${key}`, { name: "{name}" })]));
  busy = true;      // closed, it is the store again and not the front (onEmpty)
  try {
    await lib.installPackage(host, {
      info: { package: pkg, title: texts.name, text: texts.description, image: entry?.icon || undefined, examples: texts.examples },
      targets: [{
        id: "house", label: t("store.install.house"),
        // what is installed, and whether it fits, is the house's OpenVoiceOS' to say: the panel is a container of its own
        panel: { ...panel, installer: { ...panel.installer,
          installed: async (p) => (has ? (has.installed || []).map(pipName).includes(pipName(p)) : null),
          check: async () => ({ checked: true, downgrades: [] }) } },
      }],
      words: { ...words, close: t("shell.close") },
      onInstalled: () => justInstalled.add(pipName(pkg)),
    });
    await openStore();
  } finally { busy = false; }
}

addEventListener("message", (e) => {
  if (e.origin !== STORE || e.source !== storeFrame?.contentWindow) return;
  if (e.data?.emkayAsk) void tellStore();
  else if (e.data?.emkayClose) host.closePage();
  else if (typeof e.data?.emkayInstall === "string" && PACKAGE.test(e.data.emkayInstall)) void installFromStore(e.data.emkayInstall);
});

/** Where the panel can't be read (still starting): say so, with a way to try again. */
function noPanel() {
  const box = document.createElement("div");
  box.className = "cp-pages";
  const p = Object.assign(document.createElement("p"), { className: "house-wait", textContent: t("shell.no_panel") });
  const again = Object.assign(document.createElement("button"), { type: "button", textContent: t("shell.again") });
  again.addEventListener("click", () => void start());
  box.append(p, again);
  host.showPage(box, { id: "settings", title: "Emkay Home" });
}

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

/** Emkay Code asking for the house: what it gets, and Allow. Closed, it is the front. */
function codeAccess() {
  const back = codeBack();
  history.replaceState(null, "", at("/"));   // closed or cancelled, the front – not this page again
  const box = document.createElement("div");
  box.className = "cp-pages house-code";
  const say = (key, cls) => Object.assign(document.createElement("p"), { className: cls || "", textContent: t(key) });
  const bad = say("code.bad", "house-bad");
  const done = say("code.done");
  done.hidden = true;
  const allow = Object.assign(document.createElement("button"), { type: "button", textContent: t("code.allow") });
  const cancel = Object.assign(document.createElement("button"), { type: "button", className: "ghost", textContent: t("code.cancel") });
  cancel.addEventListener("click", () => host.closePage());
  const row = document.createElement("div");
  row.className = "house-row";
  row.append(allow, cancel);
  bad.hidden = !!back;
  row.hidden = !back;
  allow.addEventListener("click", async () => {
    allow.disabled = true;
    try {
      const [inv, house] = await Promise.all([api("/api/invite", { name: "Emkay Code", kind: "code" }), api("/api/info")]);
      const port = house.https_port === 443 ? "" : `:${house.https_port}`;
      const add = { code: inv.code, house: `https://${houseHost()}${port}`, ca: house.ca?.sha256 || "" };
      // vscode.dev's callback carries the query for the extension in vscode-query
      if (back.protocol === "https:") {
        const q = new URLSearchParams(back.searchParams.get("vscode-query"));
        for (const [k, v] of Object.entries(add)) q.set(k, v);
        back.searchParams.set("vscode-query", q.toString());
      } else {
        for (const [k, v] of Object.entries(add)) back.searchParams.set(k, v);
      }
      row.hidden = true;
      done.hidden = false;
      location.href = back.toString();
    } catch {
      allow.disabled = false;
      bad.hidden = false;
    }
  });
  box.append(say("code.lead"), say("code.what", "house-wait"), bad, done, row);
  host.showPage(box, { id: "emkay-code", title: t("code.title") });
}

/** A house in the cloud that nobody has moved into, opened without its key. */
function wantsKey() {
  const box = document.createElement("div");
  box.className = "house-page";
  for (const text of [t("key.lead"), t("key.where")]) {
    const p = document.createElement("p");
    p.textContent = text;
    box.append(p);
  }
  host.showPage(box, { id: "code", title: t("key.title") });
}

/** Move the house (#/move, move.py): everything it knows in a sealed file, and another house's file unpacked here. */
async function openMove() {
  const page = el("div", "cp-page house-hub");
  const now = await api("/api/move/out").catch(() => ({ password_min: 10 }));
  const card = (title, lead) => {
    const c = el("form", "card");
    const msg = el("p", "cp-msg");
    msg.setAttribute("role", "status");
    msg.hidden = true;
    const label = el("label", "", t("move.password"));
    const password = Object.assign(el("input"), { type: "password", autocomplete: "off", required: true });
    label.append(password);
    c.append(el("h2", "", title), el("p", "", lead));
    page.append(c);
    const say = (text, bad) => { msg.textContent = text; msg.className = bad ? "cp-msg bad" : "cp-msg"; msg.hidden = !text; };
    return { c, msg, label, password, say };
  };
  const out = card(t("move.out"), t("move.out.lead"));
  const pack = Object.assign(el("button", "house-yes", t("move.out.go")), { type: "submit" });
  out.c.append(out.label, el("p", "hint", t("move.password.hint")), pack, out.msg);
  out.c.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (out.password.value.length < now.password_min) return out.say(t("shell.short.move"), true);
    pack.disabled = true;
    out.say("…");
    try {
      const r = await fetch(at("/api/move/out"), { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ password: out.password.value }) });
      if (!r.ok) throw new Error(String(r.status));
      const a = Object.assign(el("a"), { href: URL.createObjectURL(await r.blob()), download: `${new Date().toISOString().slice(0, 10)}.emkayhome` });
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 60000);
      out.say(t("move.out.done"));
    } catch { out.say(w("emkay-home.err.failed") || t("store.no_answer"), true); }
    pack.disabled = false;
  });
  const into = card(t("move.in"), t("move.in.lead"));
  const pick = el("label", "", t("move.file"));
  const file = Object.assign(el("input"), { type: "file", accept: ".emkayhome", required: true });
  pick.append(file);
  const go = Object.assign(el("button", "", t("move.in.go")), { type: "submit" });
  into.c.append(pick, into.label, go, into.msg);
  let sure = false;
  into.c.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!sure) { sure = true; go.textContent = t("move.in.sure"); return; }
    go.disabled = true;
    into.say("…");
    const password = btoa(String.fromCharCode(...new TextEncoder().encode(into.password.value)));
    const r = await fetch(at("/api/move/in"), { method: "POST", headers: { "X-Password": password, "Content-Type": "application/octet-stream" }, body: file.files[0] }).catch(() => null);
    if (r?.ok) {
      into.say(t("move.wait"));
      // the house goes away for a moment and comes back; signed out, as it starts anew
      const timer = setInterval(async () => {
        const back = await api("/api/info").catch(() => null);
        if (back && !back.logged_in) { clearInterval(timer); location.replace(at("/")); }
      }, 4000);
      return;
    }
    const why = r?.status === 409 ? (await r.json().catch(() => ({}))).why : r?.status === 429 ? "wait" : "";
    into.say(why === "password" ? t("move.bad.password") : why === "wait" ? t("login.wait") : why === "file" || why === "big" ? t("move.bad.file") : w("emkay-home.err.failed") || t("store.no_answer"), true);
    go.disabled = false;
    sure = false;
    go.textContent = t("move.in.go");
  });
  host.showPage(page, { id: "house-move", title: t("move.title"), closeLabel: t("shell.close"), backLabel: t("nav.back"), onBack: () => { history.replaceState(null, "", at("/")); void openFront(); } });
}

async function start() {
  busy = true;
  try {
    info = await api("/api/info");
    setLang(info.lang);
    if (!info.setup_done) {
      // the first start: a password, in the browser's language; the panel's guide does the rest
      setLang(guessLang());
      if (info.needs_key && !key) return wantsKey();
      if (!(await settings.newCode())) return;
      await setTimeZone();
      if (!(await settings.guide(t("shell.setup")))) await openFront();
      return;
    }
    if (!(await settings.unlock("Emkay Home"))) return;
    await setTimeZone();
    if (location.hash.startsWith("#/code")) {
      codeAccess();
      return;
    }
    if (location.hash === "#/move") {
      await openMove();
      return;
    }
    const q = new URLSearchParams(location.search);
    if (q.get("next") === "panel") {
      // signed in on the way to the control panel: on to where it was going (a path there only)
      const uri = q.get("uri") || "/";
      location.href = panelBase() + (/^\/(?!\/)/.test(uri) ? uri : "/");
      return;
    }
    if (q.get("next") === "terminal") {
      location.href = at("/terminal");     // signed in on the way to Emkay Terminal (terminal.js)
      return;
    }
    if (q.get("ha")) {
      // back from Home Assistant's own login
      history.replaceState(null, "", at("/"));
      await settings.page({ id: "emkay-home-ha", path: "/emkay-home-ha", label: "Home Assistant" }, () => void start());
      return;
    }
    await openFront();
  } finally {
    busy = false;
  }
}

async function openFront() {
  words = await panel.strings(lang()).catch(() => words);
  if (!(await settings.open())) noPanel();
}

void start();
