"""Run the Remote Script against the fake Live for N seconds (used by e2e_plugin.mjs).

usage: python serve_fake_live.py <token file> <seconds>
"""
import importlib.util
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "fake_live"))
sys.path.insert(0, HERE)
from fake_song import Song  # noqa: E402

PKG = os.path.join(HERE, "..", "remote-script", "StreamDeckLive")
spec = importlib.util.spec_from_file_location("StreamDeckLive", os.path.join(PKG, "__init__.py"), submodule_search_locations=[PKG])
pkg = importlib.util.module_from_spec(spec)
sys.modules["StreamDeckLive"] = pkg
spec.loader.exec_module(pkg)
script = sys.modules["StreamDeckLive.StreamDeckLive"]
os.makedirs(os.path.dirname(sys.argv[1]), exist_ok=True)
script.TOKEN_FILE = sys.argv[1]

song = Song()
sd = pkg.create_instance(song)
print("READY", flush=True)
end = time.time() + float(sys.argv[2])
while time.time() < end:
    sd.update_display()
    time.sleep(0.03)
print("FINAL", "playing=%s drums_muted=%s tempo=%s loaded=%s" % (
    song.is_playing, song.tracks[0].mute, song.tempo,
    [i.name for i in __import__("Live").Application.get_application().browser.loaded]), flush=True)
print("MESSAGES", sd.messages, flush=True)
sd.disconnect()
