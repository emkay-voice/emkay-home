// Ask the house a question the way a paired Emkay does, and print the answer.
//
//   node tools/ask.mjs pairing.json "what time is it" [seconds] [what the answer should say, a pattern]
//
// pairing.json is what tools/smoke.py prints ({"link": {...}, "ca": ...}).
// Uses Emkay's own HiveMind client (web/brains/hivemind.js, fetched from
// emkay-voice/emkay) over wss://<house>/hivemind. Run it with
// NODE_EXTRA_CA_CERTS=<the house's certificate> so Node trusts the house.
// Waits until the house says that it understands (/api/info). Exits 0 when it
// answers (a "speak") what it should, 1 when it doesn't in time. A wrong answer
// is asked again while there is time: just after a start, padatious may still
// be compiling, and another skill takes the question.
// Says how long the house took – from the question to its answer, which is
// the house's part of a turn (Emkay adds hearing and speaking, or the house
// does with speech in it: tools/speak.py).
import { execSync } from "node:child_process";
import { randomBytes } from "node:crypto";
import { readFileSync, writeFileSync, mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const [file, question = "what time is it", seconds = "90", should = ""] = process.argv.slice(2);
const pairing = JSON.parse(readFileSync(file, "utf8"));
const { link } = pairing;
// the house knows an Emkay by its key from the first time on: kept with the pairing, as an Emkay does
if (!link.noiseKey) {
  link.noiseKey = randomBytes(32).toString("hex");
  writeFileSync(file, JSON.stringify(pairing));
}

const EMKAY = "https://raw.githubusercontent.com/emkay-voice/emkay/main";
// GitHub is busy now and then (503): try again, and never take its error page for the file
async function get(path) {
  for (let i = 1; ; i++) {
    const r = await fetch(`${EMKAY}/${path}`).catch((e) => ({ status: e.message }));
    if (r.ok) return r.text();
    if (i === 6) throw new Error(`${path}: ${r.status}`);
    await new Promise((done) => setTimeout(done, 2000 * i));
  }
}
const src = await get("web/brains/hivemind.js");
const dir = mkdtempSync(join(tmpdir(), "emkay-"));
const mod = join(dir, "hivemind.mjs");
writeFileSync(mod, src);
// In Node the client takes its Noise and HiveMind libraries from node_modules
// (in the browser Emkay serves them): the versions Emkay itself pins.
const pins = JSON.parse(await get("package.json")).devDependencies;
const want = ["hivemind-js", "@noble/ciphers", "@noble/hashes"].filter((p) => pins[p]);
writeFileSync(join(dir, "package.json"), JSON.stringify({ type: "module", dependencies: Object.fromEntries(want.map((p) => [p, pins[p]])) }));
execSync("npm install --silent --no-audit --no-fund", { cwd: dir, stdio: "inherit" });
const { HiveMindClient } = await import(mod);

// just started, it may not understand yet; a house from before it could tell is asked at once
const t = performance.now();
for (;;) {
  const info = await fetch(`https://${link.host}:${link.port}/api/info`).then((r) => r.json()).catch(() => ({}));
  if (info.understands !== false) break;
  if (performance.now() - t > 420e3) { console.log("the house doesn't say that it understands after 420 s"); process.exit(1); }
  await new Promise((done) => setTimeout(done, 1000));
}
if (performance.now() - t > 1000) console.log(`the house understands after ${((performance.now() - t) / 1000).toFixed(0)} s`);

const hm = new HiveMindClient({ ...link, lang: link.lang || "en-us" });
const t0 = performance.now();
await hm.connect();
const secs = (t) => ((performance.now() - t) / 1000).toFixed(2);
console.log(`connected to ${link.host}:${link.port}${link.path} as node ${hm.nodeId} in ${secs(t0)} s`);
// one answer at a time: each question waits for the next "speak"
let heard = null;
hm.addEventListener("message", (e) => {
  const m = e.message;
  // hivemind-core 5 / ovos-core say it as ovos.utterance.speak, 4 as speak
  if ((m.type === "speak" || m.type === "ovos.utterance.speak") && m.data?.utterance) heard?.(m.data.utterance);
  else console.log(`  ← ${m.type}`);
});
async function ask(left) {
  const said = new Promise((resolve) => { heard = resolve; });
  const t1 = performance.now();
  await hm.emit("recognizer_loop:utterance", { utterances: [question], lang: link.lang || "en-us" });
  console.log(`asked: ${question}`);
  const answer = await Promise.race([said, new Promise((r) => setTimeout(() => r(null), left))]);
  console.log(answer ? `speak: ${answer}  (answered in ${secs(t1)} s)` : `no answer in ${(left / 1000).toFixed(0)} s`);
  return answer;
}
// Just after a start, padatious answers from what it had compiled before while it compiles the rest
// ("serving last compiled state"): another skill may take the question. Asked again, as long as there is time
const end = performance.now() + +seconds * 1000;
for (;;) {
  const answer = await ask(end - performance.now());
  if (answer && new RegExp(should, "i").test(answer)) process.exit(0);
  if (answer) console.log(`that is no answer to it: it should say ${should}`);
  if (!answer || !should || end - performance.now() < 15e3) process.exit(1);
  await new Promise((done) => setTimeout(done, 5000));
  console.log("asked again");
}
