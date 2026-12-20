"""
StreamDeckLive: an Ableton Live Remote Script that lets the "Ableton Live
Control" Stream Deck plugin (or any local tool) control Live.

Live loads this as a Control Surface. It listens on http://127.0.0.1:19877,
on this computer only, and runs one command per request, e.g. GET /play or
GET /load?name=Pro-Q+3.

Security
  * Binds to 127.0.0.1 only. Nothing on your network can reach it.
  * Every request (except /ping) must carry the header
    "X-StreamDeckLive-Token: <token>". The token is a random value stored in
    token.txt next to this file. Web pages can't send custom headers to
    another site without permission, and this server never gives that
    permission, so a website open in your browser can't press your buttons.
  * Requests with an Origin header (sent by browsers) are refused, and the
    Host header must be 127.0.0.1 or localhost, which blocks DNS-rebinding
    tricks.

Threading
  All Live calls happen in update_display, which Live runs on its main
  thread roughly every 100 ms. The socket is non-blocking, so a slow or
  idle client can never freeze Live.

Commands (all GET):
  Transport   /play  /stop  /pause (play/pause toggle)  /continue
              /record  /metronome  /loop  (toggle; add &state=on|off)
              /tempo?bpm=174  /tempo?change=1  /tap_tempo
              /undo  /redo  /capture_midi
  Tracks      /duplicate  /midi_track  /audio_track
              /mute /solo /arm ?name=Drums (no name = selected) &state=on|off
              /unsolo_all
  Clips       /duplicate_clip  /create_clip?bars=4  /delete_clip
              /quantize?grid=1/16&amount=100  /double_loop
  Devices     /load?name=Pro-Q 3
  Locators    /locator?name=Drop  /next_locator  /prev_locator  /add_locator
  Info        /ping  /state?t=Drums&t=Bass  /list?what=plugins|tracks|locators
              /rescan
"""

import hmac
import json
import os
import select
import socket
import time

try:
    from urllib.parse import urlsplit, parse_qs, unquote_plus
except ImportError:  # pragma: no cover - Live 10 and older are not supported
    from urlparse import urlsplit, parse_qs  # type: ignore
    from urllib import unquote_plus  # type: ignore

import Live
from _Framework.ControlSurface import ControlSurface

# ---------------------------------------------------------------- settings --
HOST = "127.0.0.1"   # only this computer can talk to the script
PORT = 19877         # if you change it, change BASE in the plugin as well
MAX_BROWSER_ITEMS = 20000  # safety cap when searching the browser
SEARCH_SECONDS = 1.5       # never freeze Live longer than this on one search
LIST_CACHE_SECONDS = 120   # how long the plugin list for suggestions is reused
# ----------------------------------------------------------------------------

VERSION = "2.0.3"
TOKEN_HEADER = "x-streamdecklive-token"
TOKEN_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "token.txt")
REQUEST_TIMEOUT = 2.0
MAX_REQUEST_BYTES = 8192
MAX_CONNECTIONS = 32
PUBLIC_COMMANDS = ("ping",)
ALLOWED_HOSTS = ("127.0.0.1:%d" % PORT, "localhost:%d" % PORT)

# Live.Song.RecordingQuantization names, by the label the plugin sends.
QUANTIZE_GRIDS = {
    "1/4": "rec_q_quarter",
    "1/8": "rec_q_eight",
    "1/8t": "rec_q_eight_triplet",
    "1/8+1/8t": "rec_q_eight_eight_triplet",
    "1/16": "rec_q_sixtenth",
    "1/16t": "rec_q_sixtenth_triplet",
    "1/16+1/16t": "rec_q_sixtenth_sixtenth_triplet",
    "1/32": "rec_q_thirtysecond",
}


class UserError(Exception):
    """Something the user can fix (nothing selected, name not found...)."""


def _normalize(text):
    """'FabFilter Pro-Q 3.vst3' -> 'fabfilterproq3vst3' for loose matching."""
    return "".join(ch for ch in text.lower() if ch.isalnum())


def _read_token():
    try:
        with open(TOKEN_FILE, "r") as f:
            return f.read().strip()
    except (IOError, OSError):
        return ""


def _ensure_token():
    """Return the token, creating token.txt if this is a manual install."""
    token = _read_token()
    if token:
        return token
    import binascii
    token = binascii.hexlify(os.urandom(24)).decode("ascii")
    try:
        with open(TOKEN_FILE, "w") as f:
            f.write(token)
    except (IOError, OSError):
        pass
    return token


def _constant_time_equals(a, b):
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


def parse_request(data):
    """Return (method, target, headers) from raw HTTP request bytes."""
    head = data.split(b"\r\n\r\n", 1)[0].split(b"\n\n", 1)[0]
    lines = head.decode("latin-1").splitlines()
    parts = lines[0].split(" ") if lines else []
    method = parts[0].upper() if parts else ""
    target = parts[1] if len(parts) > 1 else ""
    headers = {}
    for line in lines[1:]:
        if ":" in line:
            key, value = line.split(":", 1)
            headers[key.strip().lower()] = value.strip()
    return method, target, headers


class StreamDeckLive(ControlSurface):

    def __init__(self, c_instance):
        ControlSurface.__init__(self, c_instance)
        self._server = None
        self._pending = []        # [socket, bytes received, time accepted]
        self._outgoing = []       # [socket, bytes left to send, time queued]
        self._last_poll_error = 0.0
        self._last_token_read = 0.0
        self._plugin_names_cache = None  # (time, names) for /list?what=plugins
        self._item_cache = {}     # normalized search -> BrowserItem
        self._token = _ensure_token()
        self._commands = {
            # transport
            "ping": self._cmd_ping,
            "play": self._cmd_play,
            "stop": self._cmd_stop,
            "pause": self._cmd_pause,
            "toggle": self._cmd_pause,
            "continue": self._cmd_continue,
            "record": self._cmd_record,
            "metronome": self._cmd_metronome,
            "loop": self._cmd_loop,
            "tempo": self._cmd_tempo,
            "tap_tempo": self._cmd_tap_tempo,
            "undo": self._cmd_undo,
            "redo": self._cmd_redo,
            "capture_midi": self._cmd_capture_midi,
            # tracks
            "duplicate": self._cmd_duplicate_track,
            "duplicate_track": self._cmd_duplicate_track,
            "midi_track": self._cmd_midi_track,
            "audio_track": self._cmd_audio_track,
            "mute": self._cmd_mute,
            "solo": self._cmd_solo,
            "arm": self._cmd_arm,
            "unsolo_all": self._cmd_unsolo_all,
            # clips
            "duplicate_clip": self._cmd_duplicate_clip,
            "create_clip": self._cmd_create_clip,
            "delete_clip": self._cmd_delete_clip,
            "quantize": self._cmd_quantize,
            "double_loop": self._cmd_double_loop,
            # devices
            "load": self._cmd_load,
            "rescan": self._cmd_rescan,
            # locators
            "locator": self._cmd_locator,
            "next_locator": self._cmd_next_locator,
            "prev_locator": self._cmd_prev_locator,
            "previous_locator": self._cmd_prev_locator,
            "add_locator": self._cmd_add_locator,
            # info
            "state": self._cmd_state,
            "list": self._cmd_list,
        }
        # Commands the Stream Deck asks often; don't flash Live's status bar.
        self._quiet = set(["ping", "state", "list"])
        self._start_server()

    # ------------------------------------------------------------ server --
    def _start_server(self):
        try:
            server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):  # Windows: no port sharing
                server.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            else:
                server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            server.bind((HOST, PORT))
            server.listen(16)
            server.setblocking(False)
            self._server = server
            self.log_message("StreamDeckLive %s listening on %s:%d" % (VERSION, HOST, PORT))
            self.show_message("StreamDeckLive ready")
        except Exception as e:
            self._server = None
            self.log_message("StreamDeckLive could not open port %d: %r" % (PORT, e))
            self.show_message("StreamDeckLive: port %d is busy. Is Live open twice?" % PORT)

    def disconnect(self):
        for conn in [e[0] for e in self._pending] + [e[0] for e in self._outgoing]:
            self._close(conn)
        self._pending = []
        self._outgoing = []
        if self._server is not None:
            self._close(self._server)
            self._server = None
        ControlSurface.disconnect(self)

    @staticmethod
    def _close(sock):
        try:
            sock.close()
        except Exception:
            pass

    def update_display(self):
        ControlSurface.update_display(self)
        try:
            self._poll()
        except Exception as e:
            # Don't flood Live's log if something keeps failing every tick.
            now = time.time()
            if now - self._last_poll_error > 10:
                self._last_poll_error = now
                self.log_message("StreamDeckLive poll error: %r" % (e,))

    def _poll(self):
        """One non-blocking pass: accept, read, answer, flush. Never waits."""
        if self._server is None:
            return
        readers = [self._server] + [e[0] for e in self._pending]
        writers = [e[0] for e in self._outgoing]
        readable, writable, _ = select.select(readers, writers, [], 0)
        if not readable and not writable and not self._pending and not self._outgoing:
            return  # the common case: nothing to do, costs one select() call

        if self._server in readable:
            while len(self._pending) + len(self._outgoing) < MAX_CONNECTIONS:
                try:
                    conn, _ = self._server.accept()
                except (socket.error, OSError):
                    break
                conn.setblocking(False)
                self._pending.append([conn, b"", time.time()])

        now = time.time()
        still_pending = []
        for entry in self._pending:
            conn, data, started = entry
            if conn in readable:
                try:
                    chunk = conn.recv(4096)
                except (socket.error, OSError):
                    chunk = None
                if not chunk:  # closed by the client, or an error
                    self._close(conn)
                    continue
                data += chunk
                entry[1] = data
            if b"\r\n\r\n" in data or b"\n\n" in data:
                self._answer(conn, data)
            elif len(data) > MAX_REQUEST_BYTES or now - started > REQUEST_TIMEOUT:
                self._close(conn)
            else:
                still_pending.append(entry)
        self._pending = still_pending
        self._flush(writable)

    def _flush(self, writable=None):
        """Send queued responses without blocking; drop clients that stall."""
        now = time.time()
        still = []
        for entry in self._outgoing:
            conn, data, started = entry
            if writable is None or conn in writable:
                try:
                    sent = conn.send(data)
                    data = data[sent:]
                    entry[1] = data
                except (BlockingIOError, InterruptedError):
                    pass
                except (socket.error, OSError):
                    data = b""
            if data and now - started < REQUEST_TIMEOUT:
                still.append(entry)
            else:
                self._close(conn)
        self._outgoing = still

    def _answer(self, conn, data):
        try:
            status, body, ctype = self.handle_request(data)
        except Exception as e:
            self.log_message("StreamDeckLive request error: %r" % (e,))
            status, body, ctype = 500, "internal error", "text/plain"
        reason = {200: "OK", 400: "Bad Request", 401: "Unauthorized", 403: "Forbidden",
                  404: "Not Found", 405: "Method Not Allowed", 409: "Conflict",
                  500: "Internal Server Error"}.get(status, "OK")
        payload = body.encode("utf-8")
        head = (
            "HTTP/1.1 %d %s\r\n"
            "Content-Type: %s; charset=utf-8\r\n"
            "Content-Length: %d\r\n"
            "Cache-Control: no-store\r\n"
            "X-Content-Type-Options: nosniff\r\n"
            "Connection: close\r\n\r\n" % (status, reason, ctype, len(payload))
        ).encode("latin-1")
        self._outgoing.append([conn, head + payload, time.time()])
        self._flush()  # usually sends everything straight away

    def handle_request(self, data):
        """Check a raw request and run it. Returns (status, body, content type)."""
        method, target, headers = parse_request(data)
        if method != "GET":
            return 405, "only GET is supported", "text/plain"
        if headers.get("host", "").lower() not in ALLOWED_HOSTS:
            return 403, "bad host", "text/plain"
        if "origin" in headers:
            return 403, "browser requests are not allowed", "text/plain"
        name = urlsplit(target).path.strip("/").lower()
        if name not in PUBLIC_COMMANDS and not self._token_ok(headers.get(TOKEN_HEADER, "")):
            return 401, "missing or wrong token", "text/plain"
        status, body = self.handle_path(target)
        ctype = "application/json" if body[:1] in ("{", "[") else "text/plain"
        return status, body, ctype

    def _token_ok(self, given):
        if not given:
            return False
        if self._token and _constant_time_equals(given, self._token):
            return True
        # The plugin may have written a new token.txt since Live started.
        # Re-read at most once a second so wrong guesses can't hammer the disk.
        now = time.time()
        if now - self._last_token_read < 1.0:
            return False
        self._last_token_read = now
        fresh = _read_token()
        if fresh and fresh != self._token:
            self._token = fresh
            return _constant_time_equals(given, fresh)
        return False

    def handle_path(self, path):
        """Run the command named by a URL path. Returns (status, text)."""
        parts = urlsplit(path)
        name = unquote_plus(parts.path).strip("/").lower()
        multi = parse_qs(parts.query)
        query = dict((k, v[0]) for k, v in multi.items())
        query["_multi"] = multi
        if name.startswith("load/") and "name" not in query:
            query["name"] = name[len("load/"):]
            name = "load"
        command = self._commands.get(name)
        if command is None:
            return 404, "unknown command '%s'" % name
        try:
            message = command(query)
        except UserError as e:
            self.show_message("StreamDeckLive: %s" % e)
            return 409, str(e)
        except Exception as e:
            self.log_message("StreamDeckLive %s failed: %r" % (name, e))
            self.show_message("StreamDeckLive: %s failed" % name)
            return 500, "%s failed, see Live's Log.txt" % name
        if name not in self._quiet:
            self.show_message(message)
        return 200, message

    # ----------------------------------------------------------- helpers --
    def _selected_track_index(self):
        """Index of the selected track in song.tracks, or None for return/master."""
        song = self.song()
        selected = song.view.selected_track
        for i, track in enumerate(song.tracks):
            if track == selected:
                return i
        return None

    def _select_track(self, index):
        song = self.song()
        tracks = list(song.tracks)
        if 0 <= index < len(tracks):
            song.view.selected_track = tracks[index]

    def _track_by_name(self, wanted):
        """Track or return track by loose name; selected track if empty."""
        song = self.song()
        wanted = (wanted or "").strip()
        if not wanted:
            return song.view.selected_track
        key = _normalize(wanted)
        partial = None
        for track in list(song.tracks) + list(song.return_tracks):
            name = _normalize(track.name)
            if name == key:
                return track
            if partial is None and key and key in name:
                partial = track
        return partial

    def _find_track(self, query):
        track = self._track_by_name(query.get("name"))
        if track is None:
            raise UserError("No track or group called '%s'" % query.get("name", ""))
        return track

    @staticmethod
    def _wanted_state(query, current):
        state = (query.get("state") or "").strip().lower()
        if state in ("on", "1", "true", "yes"):
            return True
        if state in ("off", "0", "false", "no"):
            return False
        return not current

    def _arranger_focused(self):
        try:
            view = Live.Application.get_application().view
            return view.focused_document_view == "Arranger"
        except Exception:
            return False

    def _selected_clip(self):
        """The clip shown in Clip View, else the highlighted Session clip."""
        song = self.song()
        clip = song.view.detail_clip
        if clip is None:
            slot = song.view.highlighted_clip_slot
            if slot is not None and slot.has_clip:
                clip = slot.clip
        if clip is None:
            raise UserError("Select a clip first")
        return clip

    def _beats_per_bar(self):
        song = self.song()
        return song.signature_numerator * 4.0 / song.signature_denominator

    # -------------------------------------------------------- transport --
    def _cmd_ping(self, query):
        return "StreamDeckLive %s is running" % VERSION

    def _cmd_play(self, query):
        self.song().start_playing()
        return "Play"

    def _cmd_stop(self, query):
        self.song().stop_playing()
        return "Stop"

    def _cmd_continue(self, query):
        self.song().continue_playing()
        return "Continue"

    def _cmd_pause(self, query):
        song = self.song()
        if song.is_playing:
            song.stop_playing()
            return "Paused"
        song.continue_playing()
        return "Resumed"

    def _cmd_record(self, query):
        song = self.song()
        song.record_mode = self._wanted_state(query, song.record_mode)
        return "Record on" if song.record_mode else "Record off"

    def _cmd_metronome(self, query):
        song = self.song()
        song.metronome = self._wanted_state(query, song.metronome)
        return "Metronome on" if song.metronome else "Metronome off"

    def _cmd_loop(self, query):
        song = self.song()
        song.loop = self._wanted_state(query, song.loop)
        return "Loop on" if song.loop else "Loop off"

    def _cmd_tempo(self, query):
        song = self.song()
        try:
            if query.get("bpm"):
                tempo = float(query["bpm"])
            elif query.get("change"):
                tempo = song.tempo + float(query["change"])
            else:
                raise UserError("Give a tempo, e.g. 174")
        except ValueError:
            raise UserError("Tempo must be a number")
        song.tempo = max(20.0, min(999.0, tempo))
        return "Tempo %.2f" % song.tempo

    def _cmd_tap_tempo(self, query):
        self.song().tap_tempo()
        return "Tap"

    def _cmd_undo(self, query):
        song = self.song()
        if not song.can_undo:
            raise UserError("Nothing to undo")
        song.undo()
        return "Undo"

    def _cmd_redo(self, query):
        song = self.song()
        if not song.can_redo:
            raise UserError("Nothing to redo")
        song.redo()
        return "Redo"

    def _cmd_capture_midi(self, query):
        song = self.song()
        if not getattr(song, "can_capture_midi", False):
            raise UserError("Nothing to capture yet. Play some notes on an armed MIDI track first")
        song.capture_midi()
        return "Captured MIDI"

    # ----------------------------------------------------------- tracks --
    def _cmd_duplicate_track(self, query):
        index = self._selected_track_index()
        if index is None:
            raise UserError("Select an audio or MIDI track to duplicate")
        self.song().duplicate_track(index)
        self._select_track(index + 1)
        return "Duplicated track"

    def _new_track_index(self):
        index = self._selected_track_index()
        return -1 if index is None else index + 1

    def _cmd_midi_track(self, query):
        index = self._new_track_index()
        self.song().create_midi_track(index)
        self._select_track(index if index >= 0 else len(self.song().tracks) - 1)
        return "New MIDI track"

    def _cmd_audio_track(self, query):
        index = self._new_track_index()
        self.song().create_audio_track(index)
        self._select_track(index if index >= 0 else len(self.song().tracks) - 1)
        return "New audio track"

    def _cmd_mute(self, query):
        track = self._find_track(query)
        if track == self.song().master_track:
            raise UserError("The master track can't be muted")
        track.mute = self._wanted_state(query, track.mute)
        return "%s %s" % (track.name, "muted" if track.mute else "unmuted")

    def _cmd_solo(self, query):
        track = self._find_track(query)
        if track == self.song().master_track:
            raise UserError("The master track can't be soloed")
        track.solo = self._wanted_state(query, track.solo)
        return "%s %s" % (track.name, "soloed" if track.solo else "unsoloed")

    def _cmd_arm(self, query):
        track = self._find_track(query)
        if not getattr(track, "can_be_armed", False):
            raise UserError("%s can't be armed" % track.name)
        track.arm = self._wanted_state(query, track.arm)
        return "%s %s" % (track.name, "armed" if track.arm else "disarmed")

    def _cmd_unsolo_all(self, query):
        song = self.song()
        for track in list(song.tracks) + list(song.return_tracks):
            if track.solo:
                track.solo = False
        return "Unsoloed all"

    # ------------------------------------------------------------ clips --
    def _cmd_duplicate_clip(self, query):
        song = self.song()
        slot = song.view.highlighted_clip_slot
        if slot is None or not slot.has_clip:
            raise UserError("Select a Session View clip to duplicate")
        track = song.view.selected_track
        slots = list(track.clip_slots)
        for i, s in enumerate(slots):
            if s == slot:
                new_index = track.duplicate_clip_slot(i)
                if new_index is not None and 0 <= new_index < len(slots):
                    song.view.highlighted_clip_slot = list(track.clip_slots)[new_index]
                return "Duplicated clip"
        raise UserError("Could not find the selected clip")

    def _cmd_create_clip(self, query):
        song = self.song()
        track = song.view.selected_track
        if not getattr(track, "has_midi_input", False):
            raise UserError("Select a MIDI track to create a MIDI clip")
        try:
            bars = float(query.get("bars") or 4)
        except ValueError:
            raise UserError("Bars must be a number")
        bars = max(0.25, min(64.0, bars))
        length = bars * self._beats_per_bar()
        label = "%g bar MIDI clip" % bars
        if self._arranger_focused() and hasattr(track, "create_midi_clip"):
            track.create_midi_clip(song.current_song_time, length)  # Live 12+
            return "New %s in Arrangement" % label
        slot = song.view.highlighted_clip_slot
        if slot is None:
            raise UserError("Select an empty Session View slot")
        if slot.has_clip:
            raise UserError("That slot already has a clip")
        slot.create_clip(length)
        return "New " + label

    def _cmd_delete_clip(self, query):
        song = self.song()
        if self._arranger_focused():
            clip = song.view.detail_clip
            if clip is not None and getattr(clip, "is_arrangement_clip", False):
                track = clip.canonical_parent
                if hasattr(track, "delete_clip"):
                    track.delete_clip(clip)
                    return "Deleted clip"
            raise UserError("Click an Arrangement clip first")
        slot = song.view.highlighted_clip_slot
        if slot is None or not slot.has_clip:
            raise UserError("Select a Session View clip to delete")
        slot.delete_clip()
        return "Deleted clip"

    def _cmd_quantize(self, query):
        clip = self._selected_clip()
        grid_label = (query.get("grid") or "1/16").strip().lower()
        attr = QUANTIZE_GRIDS.get(grid_label)
        if attr is None:
            raise UserError("Unknown grid '%s'" % grid_label)
        grid = getattr(Live.Song.RecordingQuantization, attr)
        try:
            amount = float(query.get("amount") or 100) / 100.0
        except ValueError:
            raise UserError("Amount must be a number")
        amount = max(0.0, min(1.0, amount))
        clip.quantize(grid, amount)
        return "Quantized %s to %s (%d%%)" % (clip.name or "clip", grid_label, round(amount * 100))

    def _cmd_double_loop(self, query):
        clip = self._selected_clip()
        if not clip.is_midi_clip:
            raise UserError("Double loop works on MIDI clips")
        clip.duplicate_loop()
        return "Doubled loop"

    # ---------------------------------------------------------- devices --
    def _cmd_rescan(self, query):
        self._item_cache = {}
        self._plugin_names_cache = None
        return "Plugin list cleared, will search again"

    def _cmd_load(self, query):
        wanted = (query.get("name") or "").strip()
        if not wanted:
            raise UserError("Give a plugin name, e.g. Pro-Q 3")
        key = _normalize(wanted)
        browser = Live.Application.get_application().browser
        item = self._item_cache.get(key)
        if item is not None:
            try:
                browser.load_item(item)
                return "Loaded %s" % item.name
            except Exception:
                self._item_cache.pop(key, None)  # stale after a plugin rescan
        item = self.find_browser_item(browser, key)
        if item is None:
            raise UserError("Could not find '%s' in Plugins, Live devices or User Library" % wanted)
        self._item_cache[key] = item
        browser.load_item(item)
        return "Loaded %s" % item.name

    def find_browser_item(self, browser, key):
        """Best loadable match for a normalized name.

        Looks in Plugins, then Live's own devices, then the User Library.
        An exact name beats a partial one, VST3 beats VST2 and shorter names
        beat longer ones ('Pro-Q 3' should not pick 'Pro-Q 3 (Mono)').
        """
        deadline = time.time() + SEARCH_SECONDS
        for attr in ("plugins", "audio_effects", "instruments", "midi_effects", "user_library"):
            root = getattr(browser, attr, None)
            if root is None:
                continue
            best = None
            best_score = None
            visited = 0
            stack = [(child, child.name) for child in root.children]
            while stack:
                node, path = stack.pop()
                visited += 1
                if visited > MAX_BROWSER_ITEMS or (visited % 200 == 0 and time.time() > deadline):
                    self.log_message("StreamDeckLive: stopped searching %s after %d items" % (attr, visited))
                    break
                name = _normalize(node.name)
                if node.is_loadable and name:
                    stem = name
                    for ext in ("vst3", "vst", "dll", "adg", "adv", "component"):
                        if stem.endswith(ext) and len(stem) > len(ext):
                            stem = stem[: -len(ext)]
                            break
                    if key == stem or key == name:
                        match = 0
                    elif key in name:
                        match = 1
                    else:
                        match = None
                    if match is not None:
                        score = (match, 0 if "vst3" in path.lower() else 1, len(name))
                        if best_score is None or score < best_score:
                            best, best_score = node, score
                            if score[:2] == (0, 0):
                                break  # exact VST3 match, can't do better
                if node.is_folder or not node.is_loadable:
                    try:
                        for child in node.children:
                            stack.append((child, path + "/" + child.name))
                    except Exception:
                        pass
            if best is not None:
                return best
        return None

    # --------------------------------------------------------- locators --
    def _cmd_locator(self, query):
        song = self.song()
        wanted = (query.get("name") or "").strip()
        if not wanted:
            raise UserError("Give a locator name, e.g. Drop")
        key = _normalize(wanted)
        cues = sorted(song.cue_points, key=lambda c: c.time)
        matches = [c for c in cues if _normalize(c.name) == key]
        if not matches:
            matches = [c for c in cues if key in _normalize(c.name)]
        if not matches:
            raise UserError("No locator called '%s'" % wanted)
        # Several with the same name (Drop, Drop): go to the next one along.
        now = song.current_song_time
        target = matches[0]
        for cue in matches:
            if cue.time > now + 0.01:
                target = cue
                break
        target.jump()
        return "Locator: %s" % target.name

    def _cmd_next_locator(self, query):
        song = self.song()
        if not song.can_jump_to_next_cue:
            raise UserError("No locator after the playhead")
        song.jump_to_next_cue()
        return "Next locator"

    def _cmd_prev_locator(self, query):
        song = self.song()
        if not song.can_jump_to_prev_cue:
            raise UserError("No locator before the playhead")
        song.jump_to_prev_cue()
        return "Previous locator"

    def _cmd_add_locator(self, query):
        self.song().set_or_delete_cue()
        return "Locator added or removed at the playhead"

    # ------------------------------------------------------------- info --
    def _cmd_state(self, query):
        """Everything the plugin needs to light its keys, in one request."""
        song = self.song()
        tracks = {}
        for name in query["_multi"].get("t", []) + ([""] if "selected" in query else []):
            track = self._track_by_name(name)
            if track is None:
                continue
            is_master = track == song.master_track
            tracks[name] = {
                "mute": bool(not is_master and track.mute),
                "solo": bool(not is_master and track.solo),
                "arm": bool(getattr(track, "can_be_armed", False) and track.arm),
            }
        return json.dumps({
            "playing": bool(song.is_playing),
            "record": bool(song.record_mode),
            "metronome": bool(song.metronome),
            "loop": bool(song.loop),
            "tempo": round(song.tempo, 2),
            "tracks": tracks,
        })

    def _cmd_list(self, query):
        what = (query.get("what") or "").lower()
        song = self.song()
        if what == "tracks":
            names = [t.name for t in list(song.tracks) + list(song.return_tracks)]
        elif what == "locators":
            names = [c.name for c in sorted(song.cue_points, key=lambda c: c.time)]
        elif what == "plugins":
            names = self._plugin_names()
        else:
            raise UserError("Use what=plugins, tracks or locators")
        seen = set()
        unique = []
        for n in names:
            if n and n not in seen:
                seen.add(n)
                unique.append(n)
        return "\n".join(unique)

    def _plugin_names(self):
        cached = self._plugin_names_cache
        if cached is not None and time.time() - cached[0] < LIST_CACHE_SECONDS:
            return cached[1]
        browser = Live.Application.get_application().browser
        deadline = time.time() + SEARCH_SECONDS
        names = []
        for attr in ("plugins", "audio_effects", "instruments", "midi_effects"):
            root = getattr(browser, attr, None)
            if root is None:
                continue
            stack = list(root.children)
            visited = 0
            while stack and visited < MAX_BROWSER_ITEMS:
                if visited % 200 == 0 and time.time() > deadline:
                    break
                node = stack.pop()
                visited += 1
                if node.is_loadable:
                    names.append(node.name)
                    if attr != "plugins":
                        continue  # skip presets under Live's own devices
                if node.is_folder or not node.is_loadable:
                    try:
                        stack.extend(node.children)
                    except Exception:
                        pass
        names = sorted(set(names), key=lambda n: n.lower())
        self._plugin_names_cache = (time.time(), names)
        return names
