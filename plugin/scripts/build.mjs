// Builds the plugin and packs dist/com.streamdecklive.ableton.streamDeckPlugin.
//   npm run build        bundle + copy the Remote Script
//   npm run pack         build, validate and create the installer file
import { build } from "esbuild";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const sdPlugin = path.join(root, "com.streamdecklive.ableton.sdPlugin");
const scriptSrc = path.join(root, "..", "remote-script", "StreamDeckLive");
const scriptDest = path.join(sdPlugin, "ableton", "StreamDeckLive");

await build({
	entryPoints: [path.join(root, "src", "plugin.js")],
	outfile: path.join(sdPlugin, "bin", "plugin.js"),
	bundle: true,
	platform: "node",
	format: "esm",
	target: "node20",
	minify: true,
	legalComments: "none",
	// ws (used by the SDK) calls require(); give the ESM bundle one.
	banner: { js: "import { createRequire as __cr } from 'node:module'; const require = __cr(import.meta.url);" },
});
fs.writeFileSync(path.join(sdPlugin, "bin", "package.json"), '{ "type": "module" }\n');

// Ship only the .py files: never a token.txt or __pycache__.
fs.rmSync(scriptDest, { recursive: true, force: true });
fs.mkdirSync(scriptDest, { recursive: true });
for (const f of fs.readdirSync(scriptSrc)) {
	if (/^[\w-]+\.py$/.test(f)) fs.copyFileSync(path.join(scriptSrc, f), path.join(scriptDest, f));
}
console.log("built", path.relative(process.cwd(), sdPlugin));

if (process.argv.includes("--pack")) {
	const cli = path.join(root, "node_modules", "@elgato", "cli", "bin", "streamdeck.mjs");
	const run = (...args) => execFileSync(process.execPath, [cli, ...args], { stdio: "inherit", cwd: root });
	run("validate", sdPlugin, "--no-update-check");
	run("pack", sdPlugin, "--output", path.join(root, "..", "dist"), "--force", "--no-update-check", "--no-file-list");
}
