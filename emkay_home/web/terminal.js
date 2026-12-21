// Emkay Terminal for the house (#111): the window. The terminal itself runs where the
// house's OpenVoiceOS does (emkay_home/terminal.py); this shows it with xterm.js, in
// the look it has in an Emkay (emkay's web/terminal.js), and sends the keys.
//
// Opened from About Emkay Home, once Emkay Dev is on. Not signed in: the house page
// first, and back here.
import { t, setLang, lang, apply } from "./i18n.js";
import { Terminal } from "./xterm/xterm.mjs";
import { FitAddon } from "./xterm/addon-fit.mjs";
import { WebLinksAddon } from "./xterm/addon-web-links.mjs";

const info = await fetch("/api/info").then((r) => r.json());
setLang(info.lang);
apply();
if (!info.logged_in) location.replace("/?next=terminal");

const again = document.querySelector(".terminal-again");
const xterm = new Terminal({
  cursorBlink: true, fontSize: 14, scrollback: 5000, allowProposedApi: false,
  fontFamily: "ui-monospace, 'DejaVu Sans Mono', Menlo, Consolas, monospace",
  theme: { background: "#000000", foreground: "#e6e6e6", cursor: "#22a7f0" },
});
const fit = new FitAddon();
xterm.loadAddon(fit);
xterm.loadAddon(new WebLinksAddon((e, uri) => window.open(uri, "_blank", "noopener")));
xterm.open(document.querySelector(".terminal-screen"));
new ResizeObserver(() => fit.fit()).observe(document.querySelector(".terminal-screen"));

// `clip` in the terminal: OSC 52, the clipboard of the device you sit at (written, never read)
xterm.parser.registerOscHandler(52, (data) => {
  const b64 = data.slice(data.indexOf(";") + 1);
  if (b64 && b64 !== "?") {
    try {
      const text = new TextDecoder().decode(Uint8Array.from(atob(b64), (c) => c.charCodeAt(0)));
      navigator.clipboard?.writeText(text).catch(() => {});
    } catch { /* not base64: nothing to copy */ }
  }
  return true;
});

let ws = null;
const send = (m) => { if (ws?.readyState === WebSocket.OPEN) ws.send(JSON.stringify(m)); };
xterm.onData((data) => send({ data }));
xterm.onResize(({ cols, rows }) => send({ size: [cols, rows] }));

const note = (text, colour = 33) => xterm.write(`\r\n\x1b[${colour}m${text}\x1b[0m\r\n`);

/** Why the house closed it (app.py, TerminalSocket): a text of its own, or just that it is closed. */
const WHY = { 4001: "terminal.off", 4003: "terminal.failed" };

async function open() {
  again.hidden = true;
  xterm.reset();
  fit.fit();
  const dev = await fetch("/api/terminal").then((r) => (r.ok ? r.json() : null)).catch(() => null);
  if (!dev?.on) {
    note(t(dev ? "terminal.off" : "terminal.failed"));
    again.hidden = false;
    return;
  }
  xterm.write(`\x1b[2m${t("terminal.starting")}\x1b[0m`);
  let first = true;
  ws = new WebSocket(`wss://${location.host}/api/terminal/ws`);
  ws.onopen = () => send({ open: { cols: xterm.cols, rows: xterm.rows, lang: lang() } });
  ws.onmessage = (e) => {
    if (first) xterm.reset();
    first = false;
    xterm.write(JSON.parse(e.data).data);
  };
  ws.onclose = (e) => {
    if (e.code === 4002) return void location.replace("/?next=terminal");   // signed out
    note(t(WHY[e.code] || "terminal.closed"));
    again.hidden = false;
    again.focus();
  };
  xterm.focus();
}

again.addEventListener("click", () => void open());
if (info.logged_in) void open();
