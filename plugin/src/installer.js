// Copies the StreamDeckLive Remote Script into Ableton's User Library.
//
// Where the User Library is:
//   1. Whatever Live's own Library.cfg says (covers moved libraries).
//   2. Documents\Ableton\User Library (Windows, including OneDrive Documents)
//      or ~/Music/Ableton/User Library (Mac).
// The script goes in "<User Library>/Remote Scripts/StreamDeckLive". Files are
// only rewritten when they differ, so an update to this plugin updates the
// script too (Live picks it up next time it starts).

import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { execFile } from "node:child_process";
import { randomBytes } from "node:crypto";
import { fileURLToPath } from "node:url";

const SCRIPT_NAME = "StreamDeckLive";

function sourceDir() {
	const here = path.dirname(fileURLToPath(import.meta.url)); // <plugin>/bin
	return path.join(here, "..", "ableton", SCRIPT_NAME);
}

function exists(p) {
	try {
		fs.accessSync(p);
		return true;
	} catch {
		return false;
	}
}

function expandEnv(p) {
	return p.replace(/%([^%]+)%/g, (m, name) => process.env[name] ?? process.env[name.toUpperCase()] ?? m);
}

function regQueryDocuments() {
	return new Promise((resolve) => {
		if (process.platform !== "win32") return resolve(null);
		execFile(
			"reg",
			["query", "HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\User Shell Folders", "/v", "Personal"],
			{ windowsHide: true, timeout: 5000 },
			(err, stdout) => {
				if (err) return resolve(null);
				const m = /Personal\s+REG_(?:EXPAND_)?SZ\s+(.+)/i.exec(stdout);
				resolve(m ? expandEnv(m[1].trim()) : null);
			},
		);
	});
}

/** User Library folders listed in Live's Library.cfg files. */
export function libraryCfgPaths(prefsRoots) {
	const found = [];
	for (const root of prefsRoots) {
		let versions = [];
		try {
			versions = fs.readdirSync(root).filter((d) => /^Live /i.test(d));
		} catch {
			continue;
		}
		// Newest Live first.
		versions.sort().reverse();
		for (const v of versions) {
			const cfg = path.join(root, v, "Preferences", "Library.cfg");
			let xml;
			try {
				xml = fs.readFileSync(cfg, "utf8");
			} catch {
				continue;
			}
			const block = /<UserLibrary>([\s\S]*?)<\/UserLibrary>/.exec(xml);
			if (!block) continue;
			const projectPath = /<ProjectPath Value="([^"]*)"/.exec(block[1]);
			const projectName = /<ProjectName Value="([^"]*)"/.exec(block[1]);
			if (projectPath && projectPath[1]) {
				found.push(path.join(expandEnv(projectPath[1]), projectName?.[1] || "User Library"));
			}
		}
	}
	return found;
}

export async function candidateLibraries() {
	const home = os.homedir();
	const list = [];
	if (process.platform === "win32") {
		const appData = process.env.APPDATA || path.join(home, "AppData", "Roaming");
		list.push(...libraryCfgPaths([path.join(appData, "Ableton")]));
		const docs = await regQueryDocuments();
		if (docs) list.push(path.join(docs, "Ableton", "User Library"));
		list.push(path.join(home, "Documents", "Ableton", "User Library"));
		list.push(path.join(home, "OneDrive", "Documents", "Ableton", "User Library"));
	} else {
		list.push(...libraryCfgPaths([path.join(home, "Library", "Preferences", "Ableton")]));
		list.push(path.join(home, "Music", "Ableton", "User Library"));
	}
	// De-duplicate, case-insensitively on Windows.
	const seen = new Set();
	return list.filter((p) => {
		const key = process.platform === "win32" ? path.resolve(p).toLowerCase() : path.resolve(p);
		if (seen.has(key)) return false;
		seen.add(key);
		return true;
	});
}

function copyIfChanged(src, dest) {
	fs.mkdirSync(dest, { recursive: true });
	let changed = false;
	for (const file of fs.readdirSync(src)) {
		if (!/^[\w-]+\.py$/.test(file)) continue;
		const from = path.join(src, file);
		const to = path.join(dest, file);
		const data = fs.readFileSync(from);
		if (exists(to) && fs.readFileSync(to).equals(data)) continue;
		fs.writeFileSync(to, data);
		changed = true;
	}
	return changed;
}

function readToken(dir) {
	try {
		return fs.readFileSync(path.join(dir, "token.txt"), "utf8").trim();
	} catch {
		return "";
	}
}

/**
 * Make every installed copy share one random token. The script only accepts
 * requests carrying it, so web pages and other apps can't drive Live.
 */
function ensureToken(dirs) {
	let token = dirs.map(readToken).find((t) => /^[0-9a-f]{32,}$/.test(t));
	if (!token) token = randomBytes(24).toString("hex");
	for (const dir of dirs) {
		if (readToken(dir) !== token) fs.writeFileSync(path.join(dir, "token.txt"), token, { mode: 0o600 });
	}
	return token;
}

/** Re-read the token from disk (e.g. after a manual reinstall). */
export function currentToken(installedTo) {
	for (const dir of installedTo ?? []) {
		const t = readToken(dir);
		if (t) return t;
	}
	return "";
}

/**
 * Install into every existing User Library; if none exists yet, into the
 * first candidate. Returns { done, installedTo, updated, errors }.
 */
export async function installAbletonScript(logger, { libraries, source } = {}) {
	const result = { done: false, installedTo: [], updated: false, errors: [], token: "" };
	try {
		const src = source ?? sourceDir();
		const candidates = libraries ?? (await candidateLibraries());
		let targets = candidates.filter(exists);
		if (targets.length === 0 && candidates.length > 0) targets = [candidates[0]];
		for (const lib of targets) {
			const dest = path.join(lib, "Remote Scripts", SCRIPT_NAME);
			try {
				if (copyIfChanged(src, dest)) result.updated = true;
				result.installedTo.push(dest);
				logger?.info(`Ableton script installed in ${dest}`);
			} catch (e) {
				result.errors.push(`${dest}: ${e.message}`);
				logger?.error(`Could not install Ableton script in ${dest}: ${e}`);
			}
		}
		if (targets.length === 0) result.errors.push("Couldn't find Ableton's User Library folder.");
		if (result.installedTo.length) result.token = ensureToken(result.installedTo);
	} catch (e) {
		result.errors.push(String(e?.message ?? e));
	}
	result.done = true;
	return result;
}
