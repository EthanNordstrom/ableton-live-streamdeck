"""Tests for the StreamDeckLive Remote Script, using a fake Live.

Run from the repository root:  python -m unittest discover -s tests -v
"""

import importlib.util
import json
import os
import socket
import sys
import tempfile
import threading
import time
import unittest
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "fake_live"))
sys.path.insert(0, HERE)

import Live  # noqa: E402  (the fake)
from fake_song import Song, Clip  # noqa: E402

PKG = os.path.join(HERE, "..", "remote-script", "StreamDeckLive")
spec = importlib.util.spec_from_file_location(
    "StreamDeckLive", os.path.join(PKG, "__init__.py"), submodule_search_locations=[PKG])
pkg = importlib.util.module_from_spec(spec)
sys.modules["StreamDeckLive"] = pkg
spec.loader.exec_module(pkg)
script = sys.modules["StreamDeckLive.StreamDeckLive"]

TMP = tempfile.mkdtemp()
script.TOKEN_FILE = os.path.join(TMP, "token.txt")  # never write into the repo
TOKEN = "ab" * 24
with open(script.TOKEN_FILE, "w") as f:
    f.write(TOKEN)


def request(path, token=TOKEN, host="127.0.0.1:19877", extra="", method="GET"):
    lines = ["%s %s HTTP/1.1" % (method, path), "Host: %s" % host]
    if token is not None:
        lines.append("X-StreamDeckLive-Token: %s" % token)
    if extra:
        lines.append(extra)
    return ("\r\n".join(lines) + "\r\n\r\n").encode("latin-1")


class Base(unittest.TestCase):
    def setUp(self):
        self.app = Live.reset()
        self.song = Song()
        self.sd = pkg.create_instance(self.song)

    def tearDown(self):
        self.sd.disconnect()

    def run_cmd(self, path):
        status, body, _ = self.sd.handle_request(request(path))
        return status, body


class SecurityTests(Base):
    def test_token_required(self):
        status, _, _ = self.sd.handle_request(request("/play", token=None))
        self.assertEqual(status, 401)
        status, _, _ = self.sd.handle_request(request("/play", token="nope"))
        self.assertEqual(status, 401)
        self.assertFalse(self.song.is_playing)

    def test_ping_is_public(self):
        status, body, _ = self.sd.handle_request(request("/ping", token=None))
        self.assertEqual(status, 200)
        self.assertIn("running", body)

    def test_browser_requests_refused(self):
        status, _, _ = self.sd.handle_request(request("/play", extra="Origin: https://evil.example"))
        self.assertEqual(status, 403)

    def test_dns_rebinding_refused(self):
        status, _, _ = self.sd.handle_request(request("/play", host="evil.example:19877"))
        self.assertEqual(status, 403)

    def test_only_get(self):
        status, _, _ = self.sd.handle_request(request("/play", method="POST"))
        self.assertEqual(status, 405)

    def test_token_reloaded_from_disk(self):
        new = "cd" * 24
        with open(script.TOKEN_FILE, "w") as f:
            f.write(new)
        try:
            status, _, _ = self.sd.handle_request(request("/play", token=new))
            self.assertEqual(status, 200)
        finally:
            with open(script.TOKEN_FILE, "w") as f:
                f.write(TOKEN)

    def test_no_cors_header(self):
        res = self._http("/ping")
        self.assertNotIn("Access-Control-Allow-Origin", res)

    def _http(self, path):
        s = socket.create_connection(("127.0.0.1", 19877))
        s.sendall(request(path))
        for _ in range(20):
            self.sd.update_display()
            time.sleep(0.01)
        data = s.recv(65536).decode()
        s.close()
        return data


class ServerTests(Base):
    def test_real_http_round_trip(self):
        result = {}

        def get():
            req = urllib.request.Request("http://127.0.0.1:19877/play", headers={"X-StreamDeckLive-Token": TOKEN})
            result["body"] = urllib.request.urlopen(req, timeout=3).read().decode()

        t = threading.Thread(target=get)
        t.start()
        for _ in range(60):
            self.sd.update_display()
            time.sleep(0.02)
            if not t.is_alive():
                break
        t.join()
        self.assertEqual(result["body"], "Play")
        self.assertTrue(self.song.is_playing)

    def test_slow_client_does_not_block(self):
        s = socket.create_connection(("127.0.0.1", 19877))
        s.send(b"GET /pi")
        start = time.time()
        self.sd.update_display()
        self.sd.update_display()
        self.assertLess(time.time() - start, 0.05)
        s.send(b"ng HTTP/1.1\r\nHost: 127.0.0.1:19877\r\n\r\n")
        time.sleep(0.02)
        self.sd.update_display()
        self.assertIn("running", s.recv(4096).decode())
        s.close()

    def test_oversized_request_dropped(self):
        s = socket.create_connection(("127.0.0.1", 19877))
        s.sendall(b"GET /" + b"a" * 9000)
        for _ in range(5):
            self.sd.update_display()
            time.sleep(0.01)
        self.assertEqual(self.sd._pending, [])
        s.close()


class RobustnessTests(Base):
    def test_large_response_is_sent_without_blocking(self):
        # A huge plugin list must still arrive in full, over several ticks.
        names = ["Plugin %05d" % i for i in range(15000)]
        self.app.browser.plugins.children = [Live.Item(n) for n in names]
        s = socket.create_connection(("127.0.0.1", 19877))
        s.sendall(request("/list?what=plugins"))
        s.setblocking(False)
        received = b""
        for _ in range(400):
            start = time.time()
            self.sd.update_display()
            self.assertLess(time.time() - start, 0.5)
            try:
                chunk = s.recv(1 << 20)
                if not chunk:
                    break
                received += chunk
            except BlockingIOError:
                time.sleep(0.005)
        s.close()
        body = received.split(b"\r\n\r\n", 1)[1].decode()
        self.assertIn("Plugin 14999", body)
        self.assertEqual(self.sd._outgoing, [])

    def test_stalled_reader_is_dropped(self):
        s = socket.create_connection(("127.0.0.1", 19877))
        s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
        self.app.browser.plugins.children = [Live.Item("P%06d" % i) for i in range(60000)]
        s.sendall(request("/list?what=plugins"))
        for _ in range(5):
            self.sd.update_display()
            time.sleep(0.01)
        for entry in self.sd._outgoing:
            entry[2] -= 10  # pretend the client has been stuck for a while
        self.sd.update_display()
        self.assertEqual(self.sd._outgoing, [])
        s.close()

    def test_wrong_tokens_dont_hammer_the_disk(self):
        reads = []
        original = script._read_token
        script._read_token = lambda: reads.append(1) or TOKEN
        try:
            for _ in range(50):
                self.sd.handle_request(request("/play", token="x" * 48))
        finally:
            script._read_token = original
        self.assertLessEqual(len(reads), 1)

    def test_search_has_a_time_limit(self):
        original = script.SEARCH_SECONDS
        script.SEARCH_SECONDS = 0.0
        try:
            self.app.browser.user_library.children = [Live.Item("x%05d" % i) for i in range(5000)]
            start = time.time()
            self.assertEqual(self.run_cmd("/load?name=nothing-matches")[0], 409)
            self.assertLess(time.time() - start, 0.5)
        finally:
            script.SEARCH_SECONDS = original

    def test_plugin_list_is_cached_until_rescan(self):
        first = self.run_cmd("/list?what=plugins")[1]
        self.app.browser.plugins.children = []
        self.assertEqual(self.run_cmd("/list?what=plugins")[1], first)
        self.run_cmd("/rescan")
        self.assertNotEqual(self.run_cmd("/list?what=plugins")[1], first)

    def test_internal_errors_dont_leak_details(self):
        self.song.start_playing = None  # make /play blow up
        status, body = self.run_cmd("/play")
        self.assertEqual(status, 500)
        self.assertNotIn("NoneType", body)


class TransportTests(Base):
    def test_play_pause_stop(self):
        self.assertEqual(self.run_cmd("/play"), (200, "Play"))
        self.assertEqual(self.run_cmd("/pause"), (200, "Paused"))
        self.assertEqual(self.run_cmd("/pause"), (200, "Resumed"))
        self.assertEqual(self.run_cmd("/stop"), (200, "Stop"))
        self.assertEqual(self.song.calls, ["start", "stop", "continue", "stop"])

    def test_toggles(self):
        for cmd, attr in (("record", "record_mode"), ("metronome", "metronome"), ("loop", "loop")):
            self.run_cmd("/" + cmd)
            self.assertTrue(getattr(self.song, attr))
            self.run_cmd("/%s?state=on" % cmd)
            self.assertTrue(getattr(self.song, attr))
            self.run_cmd("/" + cmd)
            self.assertFalse(getattr(self.song, attr))

    def test_tempo(self):
        self.run_cmd("/tempo?bpm=174")
        self.assertEqual(self.song.tempo, 174)
        self.run_cmd("/tempo?change=-2")
        self.assertEqual(self.song.tempo, 172)
        self.run_cmd("/tempo?bpm=5000")
        self.assertEqual(self.song.tempo, 999)
        self.assertEqual(self.run_cmd("/tempo?bpm=fast")[0], 409)

    def test_undo_redo_tap_capture(self):
        self.assertEqual(self.run_cmd("/undo")[0], 200)
        self.assertEqual(self.run_cmd("/redo")[0], 409)
        self.assertEqual(self.run_cmd("/tap_tempo")[0], 200)
        self.assertEqual(self.run_cmd("/capture_midi")[0], 409)
        self.song.can_capture_midi = True
        self.assertEqual(self.run_cmd("/capture_midi")[0], 200)
        self.assertEqual(self.song.calls, ["undo", "tap", "capture"])


class TrackTests(Base):
    def test_duplicate_and_new_tracks(self):
        self.run_cmd("/duplicate")
        self.assertEqual(self.song.tracks[3].name, "Reese Bass copy")
        self.assertIs(self.song.view.selected_track, self.song.tracks[3])
        self.run_cmd("/midi_track")
        self.assertEqual(self.song.tracks[4].name, "MIDI")
        self.run_cmd("/audio_track")
        self.assertEqual(self.song.tracks[5].name, "Audio")
        self.assertIs(self.song.view.selected_track, self.song.tracks[5])

    def test_mute_solo_arm_by_name(self):
        self.assertEqual(self.run_cmd("/mute?name=drums"), (200, "DRUMS muted"))
        self.assertEqual(self.run_cmd("/mute?name=drums"), (200, "DRUMS unmuted"))
        self.run_cmd("/mute?name=drums&state=on")
        self.run_cmd("/mute?name=drums&state=on")
        self.assertTrue(self.song.tracks[0].mute)
        self.run_cmd("/solo?name=sidechain")
        self.assertTrue(self.song.tracks[1].solo)
        self.run_cmd("/solo")  # selected track
        self.assertTrue(self.song.tracks[2].solo)
        self.run_cmd("/unsolo_all")
        self.assertFalse(any(t.solo for t in self.song.tracks))
        self.run_cmd("/arm?name=reese")
        self.assertTrue(self.song.tracks[2].arm)
        self.assertEqual(self.run_cmd("/arm?name=reverb")[0], 409)
        self.assertEqual(self.run_cmd("/mute?name=nothing")[0], 409)

    def test_master_protected(self):
        self.song.view.selected_track = self.song.master_track
        self.assertEqual(self.run_cmd("/mute")[0], 409)
        self.assertEqual(self.run_cmd("/duplicate")[0], 409)


class ClipTests(Base):
    def test_duplicate_clip(self):
        self.run_cmd("/duplicate_clip")
        self.assertTrue(self.song.tracks[2].clip_slots[1].has_clip)

    def test_create_clip_session(self):
        self.song.view.highlighted_clip_slot = self.song.tracks[2].clip_slots[2]
        self.assertEqual(self.run_cmd("/create_clip?bars=8")[0], 200)
        self.assertEqual(self.song.tracks[2].clip_slots[2].clip.length, 32)
        self.assertEqual(self.run_cmd("/create_clip")[0], 409)  # slot now full

    def test_create_clip_needs_midi_track(self):
        self.song.view.selected_track = self.song.tracks[3]
        self.assertEqual(self.run_cmd("/create_clip")[0], 409)

    def test_create_clip_arrangement(self):
        self.app.view.focused_document_view = "Arranger"
        self.song.current_song_time = 32.0
        self.run_cmd("/create_clip?bars=2")
        clip = self.song.tracks[2].arrangement_clips[0]
        self.assertEqual((clip.start_time, clip.length), (32.0, 8.0))

    def test_delete_clip(self):
        self.run_cmd("/delete_clip")
        self.assertFalse(self.song.tracks[2].clip_slots[0].has_clip)
        self.assertEqual(self.run_cmd("/delete_clip")[0], 409)

    def test_delete_arrangement_clip(self):
        track = self.song.tracks[2]
        clip = track.create_midi_clip(0, 4)
        self.song.view.detail_clip = clip
        self.app.view.focused_document_view = "Arranger"
        self.assertEqual(self.run_cmd("/delete_clip")[0], 200)
        self.assertEqual(track.arrangement_clips, [])

    def test_quantize(self):
        clip = self.song.tracks[2].clip_slots[0].clip
        self.run_cmd("/quantize?grid=1/16&amount=75")
        self.assertEqual(clip.quantized, (Live.Song.RecordingQuantization.rec_q_sixtenth, 0.75))
        self.run_cmd("/quantize?grid=1/8t")
        self.assertEqual(clip.quantized, (Live.Song.RecordingQuantization.rec_q_eight_triplet, 1.0))
        self.assertEqual(self.run_cmd("/quantize?grid=1/5")[0], 409)

    def test_double_loop(self):
        clip = self.song.tracks[2].clip_slots[0].clip
        self.run_cmd("/double_loop")
        self.assertEqual(clip.loops_doubled, 1)
        self.song.view.detail_clip = Clip(midi=False)
        self.assertEqual(self.run_cmd("/double_loop")[0], 409)

    def test_no_clip_selected(self):
        self.song.view.highlighted_clip_slot = self.song.tracks[2].clip_slots[2]
        self.assertEqual(self.run_cmd("/quantize")[0], 409)


class DeviceTests(Base):
    def loaded(self):
        return [i.name for i in self.app.browser.loaded]

    def test_load_prefers_vst3_exact_short(self):
        self.run_cmd("/load?name=Pro-Q%203")
        vst3 = self.app.browser.plugins.children[1].children[0].children[0]
        self.assertIs(self.app.browser.loaded[-1], vst3)
        self.run_cmd("/load?name=pro-q+3+(mono)")
        self.assertEqual(self.loaded()[-1], "FabFilter Pro-Q 3 (Mono)")

    def test_load_native_and_user_library(self):
        self.run_cmd("/load?name=EQ%20Eight")
        self.run_cmd("/load?name=glue")
        self.run_cmd("/load?name=My+Vocal+Chain")
        self.assertEqual(self.loaded(), ["EQ Eight", "Glue Compressor", "My Vocal Chain.adg"])

    def test_load_errors(self):
        self.assertEqual(self.run_cmd("/load?name=Nope")[0], 409)
        self.assertEqual(self.run_cmd("/load")[0], 409)

    def test_cache(self):
        self.run_cmd("/load?name=Pro-L+2")
        self.app.browser.plugins.children = []  # cached item still used
        self.run_cmd("/load?name=Pro-L+2")
        self.assertEqual(self.loaded(), ["FabFilter Pro-L 2"] * 2)


class LocatorTests(Base):
    def test_jump_by_name_cycles_duplicates(self):
        self.run_cmd("/locator?name=drop")
        self.assertEqual(self.song.current_song_time, 64)
        self.run_cmd("/locator?name=Drop")
        self.assertEqual(self.song.current_song_time, 192)
        self.run_cmd("/locator?name=drop")
        self.assertEqual(self.song.current_song_time, 64)
        self.run_cmd("/locator?name=break")
        self.assertEqual(self.song.current_song_time, 128)
        self.assertEqual(self.run_cmd("/locator?name=outro")[0], 409)

    def test_next_prev_add(self):
        self.assertEqual(self.run_cmd("/next_locator")[0], 200)
        self.assertEqual(self.run_cmd("/prev_locator")[0], 409)
        self.run_cmd("/add_locator")
        self.assertEqual(len(self.song.cue_points), 5)


class InfoTests(Base):
    def test_state(self):
        self.song.tracks[0].mute = True
        self.song.is_playing = True
        status, body = self.run_cmd("/state?t=drums&t=nothing&selected=1")
        self.assertEqual(status, 200)
        state = json.loads(body)
        self.assertTrue(state["playing"])
        self.assertTrue(state["tracks"]["drums"]["mute"])
        self.assertIn("", state["tracks"])
        self.assertNotIn("nothing", state["tracks"])

    def test_lists(self):
        self.assertIn("Reese Bass", self.run_cmd("/list?what=tracks")[1].split("\n"))
        self.assertEqual(self.run_cmd("/list?what=locators")[1].split("\n"), ["Intro", "Drop", "Break"])
        plugins = self.run_cmd("/list?what=plugins")[1].split("\n")
        self.assertIn("FabFilter Pro-Q 3", plugins)
        self.assertNotIn("Preset A", plugins)
        self.assertEqual(self.run_cmd("/list")[0], 409)

    def test_unknown(self):
        self.assertEqual(self.run_cmd("/format_c")[0], 404)


if __name__ == "__main__":
    unittest.main()
