// Ableton Live Control: Stream Deck plugin.
//
// Each key sends one short request to the StreamDeckLive Remote Script
// running inside Ableton (http://127.0.0.1:19877). On start-up the plugin
// copies that script into Ableton's User Library and gives it a random
// token, so the only manual step is picking "StreamDeckLive" as a Control
// Surface in Live's settings.

import streamDeck, { SingletonAction } from "@elgato/streamdeck";
import { installAbletonScript, currentToken } from "./installer.js";
import { createUpdateChecker, safeReleaseUrl } from "./updates.js";

const BASE = "http://127.0.0.1:19877";
const POLL_MS = 500;
const UUID_PREFIX = "com.streamdecklive.ableton.";
const MAX_PARAM_LENGTH = 200;
// Loading a plugin can take Live a few seconds the first time; everything else is instant.
const SLOW_COMMANDS = new Set(["load", "list"]);

let install = { done: false, installedTo: [], errors: [], token: "" };
const updates = createUpdateChecker({ logger: streamDeck.logger });
const installing = installAbletonScript(streamDeck.logger).then((r) => (install = r));

/** Send one command to Live. Never throws. */
async function live(command, params = {}, retry = true) {
	await installing;
	const query = new URLSearchParams();
	for (const [k, v] of Object.entries(params)) {
		for (const one of Array.isArray(v) ? v : [v]) {
			const value = one === undefined || one === null ? "" : `${one}`.trim().slice(0, MAX_PARAM_LENGTH);
			if (value) query.append(k, value);
		}
	}
	const qs = query.toString();
	try {
		const res = await fetch(`${BASE}/${command}${qs ? "?" + qs : ""}`, {
			headers: { "X-StreamDeckLive-Token": install.token },
			signal: AbortSignal.timeout(SLOW_COMMANDS.has(command) ? 10000 : 2500),
		});
		const text = await res.text();
		if (res.status === 401 && retry) {
			// token.txt may have been replaced by a reinstall: read it again.
			install.token = currentToken(install.installedTo);
			return live(command, params, false);
		}
		return { ok: res.ok, status: res.status, text, reachable: true };
	} catch {
		return { ok: false, status: 0, text: "Ableton isn't reachable", reachable: false };
	}
}

/** Turn a key's settings into the command's query parameters. */
const fromName = (key) => (s) => ({ name: s[key], state: s.mode && s.mode !== "toggle" ? s.mode : undefined });

/**
 * Every key type. `params` maps settings to query parameters, `light` says
 * what lights the key (a field of /state, or a track field), `title` is shown
 * on the key, and `needs` is a settings field that must be filled in.
 */
const ACTIONS = [
	// transport
	{ id: "play", command: "play", light: "playing" },
	{ id: "stop", command: "stop" },
	{ id: "playpause", command: "pause", light: "playing" },
	{ id: "record", command: "record", light: "record" },
	{ id: "metronome", command: "metronome", light: "metronome" },
	{ id: "loop", command: "loop", light: "loop" },
	{
		id: "tempo",
		command: "tempo",
		params: (s) => (s.tempoMode === "up" || s.tempoMode === "down"
			? { change: (s.tempoMode === "down" ? -1 : 1) * Math.abs(parseFloat(s.step || "1") || 1) }
			: { bpm: s.bpm || "174" }),
		title: (s) => (s.tempoMode === "up" ? `+${s.step || 1}` : s.tempoMode === "down" ? `-${s.step || 1}` : `${s.bpm || 174}`),
	},
	{ id: "tap-tempo", command: "tap_tempo" },
	{ id: "undo", command: "undo" },
	{ id: "redo", command: "redo" },
	{ id: "capture-midi", command: "capture_midi" },
	// tracks
	{ id: "duplicate-track", command: "duplicate" },
	{ id: "midi-track", command: "midi_track" },
	{ id: "audio-track", command: "audio_track" },
	{ id: "mute", command: "mute", params: fromName("trackName"), trackLight: "mute", title: (s) => s.trackName },
	{ id: "solo", command: "solo", params: fromName("trackName"), trackLight: "solo", title: (s) => s.trackName },
	{ id: "arm", command: "arm", params: fromName("trackName"), trackLight: "arm", title: (s) => s.trackName },
	{ id: "unsolo-all", command: "unsolo_all" },
	// clips
	{ id: "duplicate-clip", command: "duplicate_clip" },
	{ id: "create-midi-clip", command: "create_clip", params: (s) => ({ bars: s.bars || "4" }), title: (s) => `${s.bars || 4} bar${(s.bars || "4") === "1" ? "" : "s"}` },
	{ id: "delete-clip", command: "delete_clip" },
	{
		id: "quantize",
		command: "quantize",
		params: (s) => ({ grid: s.grid || "1/16", amount: s.amount || "100" }),
		title: (s) => `${s.grid || "1/16"}${(s.amount || "100") !== "100" ? ` ${s.amount}%` : ""}`,
	},
	{ id: "double-loop", command: "double_loop" },
	// devices
	{ id: "load-plugin", command: "load", params: (s) => ({ name: s.pluginName }), title: (s) => s.pluginName, needs: "pluginName" },
	// locators
	{ id: "locator", command: "locator", params: (s) => ({ name: s.locatorName }), title: (s) => s.locatorName, needs: "locatorName" },
	{ id: "next-locator", command: "next_locator" },
	{ id: "prev-locator", command: "prev_locator" },
	{ id: "add-locator", command: "add_locator" },
];

class LiveAction extends SingletonAction {
	constructor(def) {
		super();
		this.def = def;
		this.manifestId = UUID_PREFIX + def.id;
		this.settings = new Map(); // action id -> settings
		this.lastState = new Map(); // action id -> 0 | 1
	}

	get lit() {
		return Boolean(this.def.light || this.def.trackLight);
	}

	async onWillAppear(ev) {
		this.remember(ev);
		await this.updateTitle(ev.action, ev.payload.settings);
		poller.kick();
	}

	onWillDisappear(ev) {
		this.settings.delete(ev.action.id);
		this.lastState.delete(ev.action.id);
	}

	async onDidReceiveSettings(ev) {
		this.remember(ev);
		await this.updateTitle(ev.action, ev.payload.settings);
		poller.kick();
	}

	remember(ev) {
		this.settings.set(ev.action.id, ev.payload.settings ?? {});
		this.lastState.delete(ev.action.id);
	}

	async updateTitle(action, settings = {}) {
		if (!this.def.title || !action.isKey()) return;
		const value = `${this.def.title(settings) ?? ""}`.trim();
		await action.setTitle(value || undefined);
	}

	async onKeyDown(ev) {
		const settings = ev.payload.settings ?? {};
		if (this.def.needs && !`${settings[this.def.needs] ?? ""}`.trim()) {
			streamDeck.logger.warn(`${this.def.id}: no name set`);
			await ev.action.showAlert();
			return;
		}
		const result = await live(this.def.command, this.def.params ? this.def.params(settings) : {});
		if (result.ok) {
			if (!this.lit) await ev.action.showOk();
			poller.kick();
		} else {
			streamDeck.logger.warn(`${this.def.command} failed (${result.status}): ${result.text}`);
			await ev.action.showAlert();
		}
	}

	// Messages from the settings panel.
	async onSendToPlugin(ev) {
		const msg = ev.payload ?? {};
		if (msg.event === "getStatus" || msg.event === "reinstall") {
			if (msg.event === "reinstall") install = await installAbletonScript(streamDeck.logger);
			const ping = await live("state");
			await streamDeck.ui.sendToPropertyInspector({
				event: "status",
				connected: ping.ok,
				reachable: ping.reachable,
				install: { installedTo: install.installedTo, errors: install.errors },
				update: {
					available: updates.state.available,
					latest: updates.state.latest,
					current: updates.state.current,
				},
			});
		} else if (msg.event === "openUpdate") {
			await streamDeck.system.openUrl(safeReleaseUrl(updates.state.url));
		} else if (msg.event === "getList" && ["plugins", "tracks", "locators"].includes(msg.what)) {
			const res = await live("list", { what: msg.what });
			await streamDeck.ui.sendToPropertyInspector({
				event: "list",
				what: msg.what,
				items: res.ok ? res.text.split("\n").filter(Boolean).slice(0, 5000) : [],
			});
		}
	}
}

const handlers = ACTIONS.map((def) => new LiveAction(def));
for (const h of handlers) streamDeck.actions.registerAction(h);

/**
 * Keeps lit keys (play, record, mute, solo...) in sync with Live using ONE
 * /state request per tick, and only while such keys are on screen.
 */
const poller = {
	busy: false,
	idleUntil: 0, // back off while Ableton is closed
	async tick(force = false) {
		const lit = handlers.filter((h) => h.lit && h.settings.size > 0);
		if (lit.length === 0 || this.busy) return;
		if (!force && Date.now() < this.idleUntil) return;
		this.busy = true;
		try {
			const names = new Set();
			let selected = false;
			for (const h of lit) {
				if (!h.def.trackLight) continue;
				for (const s of h.settings.values()) {
					const n = `${s.trackName ?? ""}`.trim();
					if (n) names.add(n);
					else selected = true;
				}
			}
			const res = await live("state", { t: [...names], selected: selected ? "1" : undefined });
			this.idleUntil = res.reachable ? 0 : Date.now() + 3000;
			let state = null;
			if (res.ok) {
				try {
					state = JSON.parse(res.text);
				} catch {
					state = null;
				}
			}
			for (const h of lit) {
				for (const action of h.actions) {
					if (!action.isKey()) continue;
					let on = false;
					if (state && h.def.light) on = Boolean(state[h.def.light]);
					if (state && h.def.trackLight) {
						const n = `${h.settings.get(action.id)?.trackName ?? ""}`.trim();
						on = Boolean(state.tracks?.[n]?.[h.def.trackLight]);
					}
					const value = on ? 1 : 0;
					if (h.lastState.get(action.id) !== value) {
						h.lastState.set(action.id, value);
						await action.setState(value);
					}
				}
			}
		} catch (e) {
			streamDeck.logger.debug(`poll: ${e}`);
		} finally {
			this.busy = false;
		}
	},
	kick() {
		setTimeout(() => this.tick(true), 60);
	},
};
setInterval(() => poller.tick(), POLL_MS);

streamDeck.connect();
updates.start();
