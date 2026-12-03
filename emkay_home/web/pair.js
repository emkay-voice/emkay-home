// Pairing, over https: first "where should Emkay think?" – here on the
// device (it borrows the home from the house, ovos-PHAL-plugin-peers) or in
// the house (a satellite, HiveMind) – then trade the one-time code for that,
// and open Emkay with it (#house=… or #hivemind=…). The code and the link
// only ever live in fragments, which browsers don't send.
import { apply, setLang, t } from "./i18n.js";

const $ = (id) => document.getElementById(id);
const msg = $("msg");
const code = (location.hash.match(/[#&]t=([\w-]+)/) || [])[1];
history.replaceState(null, "", location.pathname);   // the code is single-use; don't keep it around

try {
  const info = await (await fetch("/api/info", { cache: "no-store" })).json();
  setLang(info.lang);
} catch {}
apply();

async function pair(think) {
  $("where").classList.add("hidden");
  $("msg-card").classList.remove("hidden");
  msg.textContent = t("pair.connecting");
  try {
    const r = await fetch("/api/redeem", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ code, think }),
    });
    if (r.status === 410) msg.textContent = t("pair.expired");
    else if (!r.ok) msg.textContent = t("pair.failed", { error: r.status });
    else location.replace((await r.json()).url);
  } catch (e) {
    msg.textContent = t("pair.failed", { error: e.message });
  }
}

if (!code) {
  msg.textContent = t("pair.no_code");
} else {
  $("msg-card").classList.add("hidden");
  $("where").classList.remove("hidden");
  $("think-here").onclick = () => pair("here");
  $("think-house").onclick = () => pair("house");
  $("think-here").focus();
}
