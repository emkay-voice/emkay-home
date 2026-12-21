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
import { t, setLang, lang, matchLang } from "./i18n.js";

const lib = await import("./gui-web/ovos-gui-web.js");

async function api(path, body) {
  const r = await fetch(path, body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  if (!r.ok) throw new Error(r.statusText || String(r.status));
  return r.status === 204 ? {} : r.json();
}

let info = await api("/api/info");
setLang(info.lang);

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

const panelBase = () => `https://${location.hostname}:${info.panel_port}`;
const panel = lib.httpPanel("/panel/");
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
    if (password.length < 6) return t("shell.short");
    await api("/api/setup", { password, lang: lang() });
    info = await api("/api/info");
    setLang(info.lang);
    return true;
  },
  codeWords: () => ({
    title: t("login.go"), hint: t("login.lead"), unlock: t("login.go"), wrong: t("login.wrong"), keep: "",
    newTitle: t("login.password"), newHint: t("shell.new_hint"), repeat: t("shell.repeat"),
    differ: t("shell.differ"), set: t("setup.start"),
  }),
};

// the house's own page on the front: drawn once each time the front is shown, stopped when it goes
let housePage = null;
function front() {
  housePage?.stop();
  housePage = null;
  const top = document.createElement("div");
  top.className = "house-front";
  const add = Object.assign(document.createElement("button"), { type: "button", className: "house-add", textContent: `＋ ${t("add.title")}` });
  add.addEventListener("click", () => void settings.page({ id: "emkay-home", path: "/emkay-home", label: t("add.title") }, () => void start()));
  top.append(add);
  void lib.openPanelPage(panel, "emkay-home-house", { lang: lang() }).then((d) => {
    if (!d) return;
    d.el.querySelector("h1")?.remove();   // its title would say "The house" under "Emkay Home"
    housePage = d;
    top.append(d.el);
  });
  const foot = document.createElement("div");
  foot.className = "house-foot";
  const out = Object.assign(document.createElement("button"), { type: "button", textContent: t("logout") });
  out.addEventListener("click", async () => {
    await api("/api/logout", {}).catch(() => {});
    info = await api("/api/info");
    host.closePage();
  });
  const about = Object.assign(document.createElement("button"), { type: "button", textContent: t("about.title") });
  about.addEventListener("click", () => void settings.page({ id: "emkay-home-about", path: "/emkay-home-about", label: t("about.title") }, () => void start()));
  foot.append(about, out);
  return { top: [top], bottom: [foot], closed: () => { housePage?.stop(); housePage = null; } };
}

settings = lib.createSettings(host, {
  panel,
  lang: () => lang(),
  lock,
  words: () => ({
    settings: "Emkay Home", all: t("shell.all"), close: t("shell.close"), back: t("nav.back"),
    setup: t("shell.setup"), panel: t("shell.panel"),
  }),
  around: front,
  // the panel's own pages, in a page of this one's look, from the panel's own port (its pages want its root)
  frameInPage: true,
  frameUrl: (path) => `${panelBase()}/${String(path).replace(/^\//, "")}`,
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
  history.replaceState(null, "", "/");   // closed or cancelled, the front – not this page again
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
      const add = { code: inv.code, house: `https://${location.hostname}${port}`, ca: house.ca?.sha256 || "" };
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

async function start() {
  busy = true;
  try {
    info = await api("/api/info");
    setLang(info.lang);
    if (!info.setup_done) {
      // the first start: a password, in the browser's language; the panel's guide does the rest
      setLang(guessLang());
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
    const q = new URLSearchParams(location.search);
    if (q.get("next") === "panel") {
      // signed in on the way to the control panel: on to where it was going (a path there only)
      const uri = q.get("uri") || "/";
      location.href = panelBase() + (/^\/(?!\/)/.test(uri) ? uri : "/");
      return;
    }
    if (q.get("next") === "terminal") {
      location.href = "/terminal";     // signed in on the way to Emkay Terminal (terminal.js)
      return;
    }
    if (q.get("ha")) {
      // back from Home Assistant's own login
      history.replaceState(null, "", "/");
      await settings.page({ id: "emkay-home-ha", path: "/emkay-home-ha", label: "Home Assistant" }, () => void start());
      return;
    }
    await openFront();
  } finally {
    busy = false;
  }
}

async function openFront() {
  if (!(await settings.open())) noPanel();
}

void start();
