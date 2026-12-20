// Unit tests for the update checker:  node --test tests/
import { test } from "node:test";
import assert from "node:assert/strict";
import { parseVersion, isNewer, safeReleaseUrl, createUpdateChecker } from "../plugin/src/updates.js";

const reply = (status, body) => async () => ({ ok: status === 200, status, json: async () => body });

test("parses versions", () => {
	assert.deepEqual(parseVersion("v2.0.1"), [2, 0, 1]);
	assert.deepEqual(parseVersion("2.0.1.0"), [2, 0, 1]);
	assert.equal(parseVersion("latest"), null);
});

test("compares versions", () => {
	assert.equal(isNewer("v2.0.2", "2.0.1.0"), true);
	assert.equal(isNewer("v2.1.0", "2.0.9.0"), true);
	assert.equal(isNewer("v10.0.0", "9.9.9.0"), true);
	assert.equal(isNewer("v2.0.1", "2.0.1.0"), false);
	assert.equal(isNewer("v2.0.0", "2.0.1.0"), false);
	assert.equal(isNewer("nonsense", "2.0.1.0"), false);
});

test("only opens this repository's release pages", () => {
	const ok = "https://github.com/EthanNordstrom/ableton-live-streamdeck/releases/tag/v2.0.2";
	assert.equal(safeReleaseUrl(ok), ok);
	assert.match(safeReleaseUrl("https://evil.example/x"), /ableton-live-streamdeck\/releases\/latest$/);
	assert.match(safeReleaseUrl("javascript:alert(1)"), /releases\/latest$/);
});

test("flags a newer release", async () => {
	const url = "https://github.com/EthanNordstrom/ableton-live-streamdeck/releases/tag/v2.1.0";
	const c = createUpdateChecker({ current: "2.0.1.0", fetchImpl: reply(200, { tag_name: "v2.1.0", html_url: url }) });
	const s = await c.check();
	assert.equal(s.available, true);
	assert.equal(s.latest, "v2.1.0");
	assert.equal(s.url, url);
});

test("no alert for same version, pre-release, errors or offline", async () => {
	for (const fetchImpl of [
		reply(200, { tag_name: "v2.0.1" }),
		reply(200, { tag_name: "v3.0.0", prerelease: true }),
		reply(404, {}),
		reply(403, {}),
		async () => { throw new Error("offline"); },
	]) {
		const s = await createUpdateChecker({ current: "2.0.1.0", fetchImpl }).check();
		assert.equal(s.available, false);
	}
});
