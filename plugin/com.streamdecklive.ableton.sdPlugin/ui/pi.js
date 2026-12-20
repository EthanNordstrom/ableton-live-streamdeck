// Shared settings-panel code. Talks to Stream Deck over its WebSocket, saves
// fields marked data-setting, fills suggestion lists, and shows whether
// Ableton is connected.
(function () {
	let ws, uuid, actionUUID, settings = {};

	function send(event, payload) {
		if (!ws || ws.readyState !== 1) return;
		const msg = { event, context: uuid, payload };
		if (event === "sendToPlugin") msg.action = actionUUID;
		ws.send(JSON.stringify(msg));
	}

	function fillFields() {
		document.querySelectorAll("[data-setting]").forEach((el) => {
			const key = el.dataset.setting;
			const value = settings[key];
			el.value = value !== undefined && value !== "" ? value : (el.dataset.default || "");
		});
		updateVisibility();
	}

	// Show rows marked data-show-when="field=value1,value2".
	function updateVisibility() {
		document.querySelectorAll("[data-show-when]").forEach((el) => {
			const [key, values] = el.dataset.showWhen.split("=");
			const field = document.querySelector('[data-setting="' + key + '"]');
			const current = field ? field.value : "";
			el.style.display = values.split(",").includes(current) ? "" : "none";
		});
	}

	function save() {
		document.querySelectorAll("[data-setting]").forEach((el) => {
			settings[el.dataset.setting] = el.value.trim();
		});
		send("setSettings", settings);
		updateVisibility();
	}

	function renderStatus(msg) {
		const box = document.getElementById("status");
		if (!box) return;
		const install = msg.install || {};
		let html;
		if (msg.connected) {
			box.className = "status ok";
			html = "<b>✓ Connected to Ableton</b>";
		} else {
			box.className = "status bad";
			html = "<b>Ableton isn't connected yet</b>" +
				"<ol><li>Open Ableton Live (restart it if it was already open the first time).</li>" +
				"<li>Go to Options → Settings → Link, Tempo &amp; MIDI.</li>" +
				"<li>In an empty Control Surface slot pick <b>StreamDeckLive</b>. Leave Input and Output on None.</li></ol>";
		}
		if (install.installedTo && install.installedTo.length) {
			html += '<div class="path">Ableton script installed in:<br>' +
				install.installedTo.map(escapeHtml).join("<br>") + "</div>";
		}
		if (install.errors && install.errors.length) {
			html += '<div class="path">Install problem: ' + install.errors.map(escapeHtml).join("<br>") + "</div>";
		}
		html += '<button id="recheck">Check again</button>';
		box.innerHTML = html;
		document.getElementById("recheck").onclick = () => {
			send("sendToPlugin", { event: "reinstall" });
			requestLists();
		};
	}

	function renderUpdate(update) {
		let banner = document.getElementById("update");
		if (!update || !update.available) {
			if (banner) banner.remove();
			return;
		}
		if (!banner) {
			banner = document.createElement("div");
			banner.id = "update";
			banner.className = "update";
			document.body.insertBefore(banner, document.body.firstChild);
		}
		banner.innerHTML = "<span><b>Update available:</b> " + escapeHtml(update.latest) +
			' <span class="muted">(you have ' + escapeHtml(String(update.current || "").replace(/\.0$/, "")) + ")</span></span>" +
			'<button id="getUpdate">Download</button>';
		document.getElementById("getUpdate").onclick = () => send("sendToPlugin", { event: "openUpdate" });
	}

	function escapeHtml(s) {
		return String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
	}

	function requestLists() {
		send("sendToPlugin", { event: "getStatus" });
		document.querySelectorAll("datalist[data-list]").forEach((dl) => {
			send("sendToPlugin", { event: "getList", what: dl.dataset.list });
		});
	}

	window.connectElgatoStreamDeckSocket = function (port, inUUID, registerEvent, info, actionInfo) {
		uuid = inUUID;
		try {
			const a = JSON.parse(actionInfo);
			actionUUID = a.action;
			settings = (a.payload && a.payload.settings) || {};
		} catch (e) {}
		if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", fillFields);
		else fillFields();
		ws = new WebSocket("ws://127.0.0.1:" + port);
		ws.onopen = () => {
			ws.send(JSON.stringify({ event: registerEvent, uuid: inUUID }));
			requestLists();
		};
		ws.onmessage = (e) => {
			const msg = JSON.parse(e.data);
			if (msg.event === "didReceiveSettings") {
				settings = (msg.payload && msg.payload.settings) || {};
				fillFields();
			} else if (msg.event === "sendToPropertyInspector") {
				const p = msg.payload || {};
				if (p.event === "status") {
					renderStatus(p);
					renderUpdate(p.update);
				}
				if (p.event === "list") {
					const dl = document.querySelector('datalist[data-list="' + p.what + '"]');
					if (dl) dl.innerHTML = (p.items || []).map((n) => '<option value="' + escapeHtml(n) + '">').join("");
				}
			}
		};
	};

	document.addEventListener("DOMContentLoaded", () => {
		document.querySelectorAll("[data-setting]").forEach((el) => {
			el.addEventListener(el.tagName === "SELECT" ? "change" : "input", save);
		});
	});
})();
