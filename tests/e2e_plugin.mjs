// End-to-end test: the built Stream Deck plugin + the Remote Script on a fake
// Live, with a fake Stream Deck app in the middle.
//   cd plugin && npm run build && cd .. && node tests/e2e_plugin.mjs
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { createRequire } from "node:module";

const here = path.dirname(fileURLToPath(import.meta.url));
const require = createRequire(path.join(here, "..", "plugin", "package.json"));
const { WebSocketServer } = require("ws");
const sdPlugin = path.join(here, "..", "plugin", "com.streamdecklive.ableton.sdPlugin");
const home = fs.mkdtempSync(path.join(os.tmpdir(), "sdl-e2e-"));
const lib = path.join(home, "Music", "Ableton", "User Library");
fs.mkdirSync(lib, { recursive: true });
const tokenFile = path.join(lib, "Remote Scripts", "StreamDeckLive", "token.txt");

const python = process.platform === "win32" ? "python" : "python3";
const live = spawn(python, [path.join(here, "serve_fake_live.py"), tokenFile, "6"]);
let liveOut = "";
live.stdout.on("data", (d) => (liveOut += d));
live.stderr.on("data", (d) => process.stderr.write(d));
await new Promise((r) => live.stdout.once("data", r));

const sent = [];
const wss = new WebSocketServer({ port: 0 });
const port = wss.address().port;
const U = "com.streamdecklive.ableton.";
const ev = (event, id, extra = {}) => JSON.stringify({ event, action: U + id, context: "ctx-" + id, device: "dev1", ...extra });
const appear = (id, settings = {}) => ev("willAppear", id, { payload: { controller: "Keypad", coordinates: { column: 0, row: 0 }, isInMultiAction: false, settings, state: 0 } });
const key = (id, settings = {}) => ev("keyDown", id, { payload: { coordinates: { column: 0, row: 0 }, isInMultiAction: false, settings, state: 0 } });
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

wss.on("connection", async (ws) => {
	ws.on("message", (m) => {
		const j = JSON.parse(m);
		if (j.event !== "logMessage") sent.push(j);
	});
	await wait(300);
	ws.send(JSON.stringify({ event: "deviceDidConnect", device: "dev1", deviceInfo: { name: "SD", size: { columns: 5, rows: 3 }, type: 0 } }));
	ws.send(appear("load-plugin", { pluginName: "Pro-Q 3" }));
	ws.send(appear("mute", { trackName: "drums" }));
	ws.send(appear("play"));
	ws.send(appear("tempo", { tempoMode: "set", bpm: "174" }));
	await wait(400);
	ws.send(key("load-plugin", { pluginName: "Pro-Q 3" }));
	await wait(200);
	ws.send(key("mute", { trackName: "drums" }));
	await wait(200);
	ws.send(key("play"));
	await wait(200);
	ws.send(key("tempo", { tempoMode: "set", bpm: "174" }));
	await wait(200);
	ws.send(key("load-plugin", { pluginName: "Nonexistent" }));
	await wait(200);
	ws.send(ev("propertyInspectorDidAppear", "load-plugin"));
	await wait(100);
	ws.send(ev("sendToPlugin", "load-plugin", { payload: { event: "getList", what: "plugins" } }));
	ws.send(ev("sendToPlugin", "load-plugin", { payload: { event: "getStatus" } }));
	await wait(900);
});

const info = {
	application: { font: "x", language: "en", platform: "mac", platformVersion: "14", version: "7.1.0.0" },
	plugin: { uuid: "com.streamdecklive.ableton", version: "2.0.0.0" },
	devicePixelRatio: 2, colors: {},
	devices: [{ id: "dev1", name: "SD", size: { columns: 5, rows: 3 }, type: 0 }],
};
const plugin = spawn(process.execPath, [path.join(sdPlugin, "bin", "plugin.js"), "-port", `${port}`, "-pluginUUID", "TEST", "-registerEvent", "registerPlugin", "-info", JSON.stringify(info)], {
	cwd: sdPlugin,
	env: { ...process.env, HOME: home, USERPROFILE: home },
});
plugin.stderr.on("data", (d) => process.stderr.write(d));

await wait(4000);
plugin.kill();
wss.close();
await new Promise((r) => live.on("exit", r));

const of = (event) => sent.filter((s) => s.event === event);
const states = of("setState").map((s) => `${s.context}=${s.payload.state}`);
console.log(liveOut.trim());
console.log("showOk", of("showOk").map((s) => s.context));
console.log("showAlert", of("showAlert").map((s) => s.context));
console.log("setState", states);

assert.ok(fs.existsSync(path.join(lib, "Remote Scripts", "StreamDeckLive", "StreamDeckLive.py")), "script installed");
assert.match(liveOut, /playing=True drums_muted=True tempo=174/);
assert.match(liveOut, /loaded=\['FabFilter Pro-Q 3'\]/);
assert.deepEqual(of("showOk").map((s) => s.context).sort(), ["ctx-load-plugin", "ctx-tempo"]);
assert.deepEqual(of("showAlert").map((s) => s.context), ["ctx-load-plugin"]);
assert.ok(states.includes("ctx-mute=1") && states.includes("ctx-play=1"), "keys light up");
const list = of("sendToPropertyInspector").find((s) => s.payload.event === "list");
assert.ok(list.payload.items.includes("FabFilter Pro-Q 3"), "plugin list for the settings panel");
const status = of("sendToPropertyInspector").find((s) => s.payload.event === "status");
assert.equal(status.payload.connected, true);
assert.equal(JSON.stringify(sent).includes(fs.readFileSync(tokenFile, "utf8")), false, "token never sent to Stream Deck");
fs.rmSync(home, { recursive: true, force: true });
console.log("E2E OK");
