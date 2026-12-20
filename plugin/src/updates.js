// Checks GitHub once a day for a newer release of this plugin.
//
// One anonymous request to the public GitHub API. Nothing about the user is
// sent. Pre-releases are ignored. Any failure (offline, rate limit, private
// repo) just means "no update shown".

import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

export const REPO = "EthanNordstrom/ableton-live-streamdeck";
const LATEST_URL = `https://api.github.com/repos/${REPO}/releases/latest`;
const RELEASES_PAGE = `https://github.com/${REPO}/releases/`;
const DAY = 24 * 60 * 60 * 1000;

/** "2.0.1.0" or "v2.0.1" -> [2, 0, 1] */
export function parseVersion(v) {
	const m = /^v?(\d+)\.(\d+)\.(\d+)/.exec(`${v ?? ""}`.trim());
	return m ? m.slice(1, 4).map(Number) : null;
}

export function isNewer(latest, current) {
	const a = parseVersion(latest);
	const b = parseVersion(current);
	if (!a || !b) return false;
	for (let i = 0; i < 3; i++) {
		if (a[i] !== b[i]) return a[i] > b[i];
	}
	return false;
}

export function installedVersion() {
	try {
		const here = path.dirname(fileURLToPath(import.meta.url)); // <plugin>/bin
		return JSON.parse(fs.readFileSync(path.join(here, "..", "manifest.json"), "utf8")).Version;
	} catch {
		return null;
	}
}

/** Only ever open this repository's release pages. */
export function safeReleaseUrl(url) {
	return typeof url === "string" && url.startsWith(RELEASES_PAGE) ? url : RELEASES_PAGE + "latest";
}

export function createUpdateChecker({ fetchImpl = fetch, current = installedVersion(), logger } = {}) {
	const state = { current, latest: null, available: false, url: RELEASES_PAGE + "latest", checkedAt: 0 };

	async function check() {
		state.checkedAt = Date.now();
		try {
			const res = await fetchImpl(LATEST_URL, {
				headers: { Accept: "application/vnd.github+json", "User-Agent": "ableton-live-control-streamdeck" },
				signal: AbortSignal.timeout(8000),
			});
			if (!res.ok) return state; // 404 while the repo is private, 403 when rate limited
			const release = await res.json();
			if (release.draft || release.prerelease || !parseVersion(release.tag_name)) return state;
			state.latest = release.tag_name;
			state.url = safeReleaseUrl(release.html_url);
			state.available = isNewer(release.tag_name, state.current);
			if (state.available) logger?.info(`Update available: ${release.tag_name} (installed ${state.current})`);
		} catch (e) {
			logger?.debug(`update check failed: ${e}`);
		}
		return state;
	}

	return {
		state,
		check,
		/** Check now, then once a day. */
		start() {
			check();
			const timer = setInterval(check, DAY);
			timer.unref?.();
			return timer;
		},
	};
}
