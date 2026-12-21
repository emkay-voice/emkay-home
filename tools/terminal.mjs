// Emkay Terminal for the house, as its page opens it (emkay-home#111): turn Emkay Dev on,
// open a terminal, run a line in the house's OpenVoiceOS, and turn Emkay Dev off again.
//
//   node tools/terminal.mjs 192.168.1.10 [--https 443] [--password emkay-smoke] ["emkay status"] ["ovos-core "]
//
// The last two: the line to run, and what its answer must hold. Run it with
// NODE_EXTRA_CA_CERTS=<the house's certificate> so Node trusts the house.
// Emkay Dev is turned on and off by the house's own switch, over the panel's API,
// as the buttons on About Emkay Home do. Exits 0 when the terminal answered.
import { parseArgs } from "node:util";

const { values: o, positionals } = parseArgs({
  allowPositionals: true,
  options: { https: { type: "string", default: "443" }, password: { type: "string", default: "emkay-smoke" } },
});
const [house, line = "emkay status", want = "ovos-core "] = positionals;
const at = `${house}${o.https === "443" ? "" : `:${o.https}`}`;
const base = `https://${at}`;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const fail = (why) => { console.error(`✗ ${why}`); process.exit(1); };

const login = await fetch(`${base}/api/login`, {
  method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ password: o.password }),
});
if (!login.ok) fail(`could not sign in: ${login.status}`);
const headers = { Cookie: login.headers.getSetCookie().map((c) => c.split(";")[0]).join("; ") };

const page = await (await fetch(`${base}/panel/api/cp/emkay-home-about/page?lang=en`, { headers })).json();
const actions = page.page.blocks.flatMap((b) => b.actions || []);
const press = async (name) => {
  // the panel names each button of the page by a ref; what it sends is the panel's to know
  const ref = actions.find((x) => x.label?.key === `emkay-home.dev.${name}` || x.label === `emkay-home.dev.${name}`)?.ref;
  if (!ref) fail(`no “${name}” button on About Emkay Home: ${JSON.stringify(actions)}`);
  const r = await fetch(`${base}/panel/api/cp/emkay-home-about/act`, {
    method: "POST", headers: { ...headers, "Content-Type": "application/json" }, body: JSON.stringify({ ref }),
  });
  if (!r.ok) fail(`Emkay Dev ${name}: ${r.status} ${await r.text()}`);
};
const isOn = async () => (await (await fetch(`${base}/api/terminal`, { headers })).json()).on;

await press("on");
if (!(await isOn())) fail("Emkay Dev did not turn on");
console.log("Emkay Dev is on");

const t0 = performance.now();
let screen = "", closed = null;
const ws = new WebSocket(`wss://${at}/api/terminal/ws`, { headers });
ws.onopen = () => ws.send(JSON.stringify({ open: { cols: 120, rows: 40, lang: "en-us" } }));
ws.onmessage = (e) => { screen += JSON.parse(e.data).data; };
ws.onclose = (e) => { closed = e.code; };
const until = async (fn, seconds) => {
  for (let i = 0; i < seconds * 10; i++) {
    if (fn()) return true;
    if (closed) return false;
    await sleep(100);
  }
  return false;
};
if (!(await until(() => screen.includes("emkay@home"), 240))) fail(`no prompt (closed: ${closed})\n${screen}`);
console.log(`a prompt in ${((performance.now() - t0) / 1000).toFixed(1)} s`);
screen = "";
ws.send(JSON.stringify({ data: `${line}\r` }));
// the line typed is on the screen too: what it answers is what comes after it
const answer = () => screen.slice(screen.indexOf("\n") + 1);
if (!(await until(() => screen.includes("\n") && answer().includes(want), 60))) fail(`“${line}” didn't answer “${want}”:\n${screen}`);
console.log(answer().replace(/\x1b\[[0-9;?]*[A-Za-z]/g, "").trim());

await press("off");
if (await isOn()) fail("Emkay Dev did not turn off");
if (!(await until(() => closed !== null, 20)) && closed === null) fail("the terminal stayed open with Emkay Dev off");
console.log("Emkay Dev is off, and the terminal closed");
process.exit(0);
