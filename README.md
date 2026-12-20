<div align="center">

# Ableton Live Control for Stream Deck

**Run Ableton Live from your Stream Deck, without reaching for the mouse.**

Transport, tempo, tracks, clips, quantize, mute/solo groups, locators, and one-press plugin loading (Pro-Q 3 or anything else in your library).

[![CI](../../actions/workflows/ci.yml/badge.svg)](../../actions/workflows/ci.yml)
![Ableton Live 11 | 12](https://img.shields.io/badge/Ableton%20Live-11%20%7C%2012-000000)
![Stream Deck 7.1+](https://img.shields.io/badge/Stream%20Deck-7.1%2B-1f6feb)
![Windows | macOS](https://img.shields.io/badge/Windows%20%7C%20macOS-supported-555)
![License: MIT](https://img.shields.io/badge/license-MIT-green)

[**⬇ Download the latest release**](../../releases/latest)

<img src="docs/images/keys.png" alt="The plugin's Stream Deck keys" width="720">

</div>

---

## Why

Making a track means doing the same small jobs hundreds of times: drop Pro-Q 3 on a channel, mute the drum bus to check the bassline, jump back to the drop, make a new MIDI clip, quantize it. Each one is a menu, a drag, or a shortcut that only works when Ableton is focused.

This plugin turns each job into one key press. The keys work even when Ableton isn't the focused window, and they light up to show what Live is doing.

## Features

**28 actions**, grouped under *Ableton Live Control* in the Stream Deck app:

| | Actions |
|---|---|
| **Transport** | Play · Stop · Play/Pause · Record · Metronome · Loop · Undo · Redo · Capture MIDI |
| **Tempo** | Set tempo (e.g. 174) · Nudge up/down · Tap tempo |
| **Tracks** | New MIDI track · New audio track · Duplicate track · Arm |
| **Mix** | Mute and Solo any track or group by name (e.g. *Drums*, *Sidechain*) · Unsolo all |
| **Clips** | New MIDI clip (1 to 32 bars) · Duplicate clip · Delete clip · Quantize (1/4 to 1/32, triplets, strength) · Double loop |
| **Plugins** | **Load Plugin**: one key per plugin. Type *Pro-Q 3*, *Serum*, *OTT*, *EQ Eight* or the name of a rack you saved, and it goes on the selected track. |
| **Arrangement** | Go to locator by name (*Intro*, *Drop*, *Break*) · Next/previous locator · Add locator |

What makes it nice to use:

- **Type names, pick from a list.** The settings panel suggests your installed plugins, track names and locator names as you type.
- **Loose matching.** `pro-q 3`, `ProQ3` and `FabFilter Pro-Q 3` all find the same plugin, and the VST3 version is preferred over VST2.
- **Live feedback.** Play, Record, Metronome, Loop, Mute, Solo and Arm keys light up to match Live.
- **Two drops?** If you have two locators called *Drop*, each press goes to the next one along.
- **Installs itself.** The plugin copies its Ableton script into your User Library, so there are no folders to find.
- **Tells you about updates.** Once a day it checks this repo's latest release. When there's a newer version, every settings panel shows an *Update available* banner with a Download button.

<img src="docs/images/settings.png" alt="Settings panels for Load Plugin, Mute and Quantize" width="900">

## Install

> You need **Ableton Live 11 or 12** (any edition) and the **Stream Deck app 7.1 or newer**.

1. **Download** `com.streamdecklive.ableton.streamDeckPlugin` from the [latest release](../../releases/latest) and **double-click it**. Stream Deck installs it.
2. **Restart Ableton.** The plugin has already put its helper script in your User Library.
3. In Ableton, open **Options → Settings → Link, Tempo & MIDI** (on Live 11: *Preferences*). In an empty **Control Surface** slot, choose **StreamDeckLive**. Leave Input and Output on *None*.

The bottom of the Ableton window shows **"StreamDeckLive ready"**. You're done. Step 3 is the only manual step: Ableton doesn't let anything else pick a control surface for you.

## Set up your keys

Drag actions from **Ableton Live Control** onto your keys, then click a key to change its settings.

**A drum and bass starter layout** for a 15-key Stream Deck:

| | | | | |
|:-:|:-:|:-:|:-:|:-:|
| Play/Pause | Stop | Record | Metronome | Tempo **174** |
| Go to **Intro** | Go to **Drop** | Go to **Break** | Previous locator | Next locator |
| Mute **Drums** | Solo **Drums** | Mute **Sidechain** | Load **Pro-Q 3** | Quantize **1/16** |

More ideas: a second page with New MIDI Track, New MIDI Clip (4 bars), Duplicate Track, Double Loop, Capture MIDI and a row of your favourite plugins (Pro-Q 3, Pro-L 2, OTT, Serum).

<details>
<summary><b>Tips for each action</b></summary>

- **Load Plugin:** works with plugins, Ableton's own devices and racks or presets in your User Library. It goes on whichever track is selected. For the plugin window to pop open when it loads, turn on **Settings → Plug-Ins → Auto-Open Plug-In Custom Showing** in Ableton.
- **Mute / Solo / Arm:** leave the name empty to control the selected track. Choose *Always turn on/off* instead of *Toggle* for keys that should only ever do one thing. Solo doesn't clear other solos, so you can solo drums and bass together; use **Unsolo All** to reset.
- **New MIDI Clip:** select a MIDI track and an empty Session slot. In Arrangement View (Live 12) it goes at the playhead.
- **Quantize / Double Loop:** acts on the clip shown in Clip View, or the selected Session clip. Lower amounts keep some swing.
- **Delete Clip:** deletes the selected clip. Undo brings it back.
- **Go To Locator:** while playing, the jump follows Ableton's global quantize (the *1 Bar* box). Set it to *None* for instant jumps.
- **Tempo:** set an exact BPM, or nudge up/down by a step. One key for 174 and one for 87 makes half-time checks easy.

</details>

## How it works

```mermaid
flowchart LR
    SD["Stream Deck app<br/>Ableton Live Control plugin<br/>(Node.js)"] -- "HTTP on 127.0.0.1:19877<br/>+ secret token" --> RS["StreamDeckLive<br/>Remote Script (Python)<br/>inside Ableton"]
    RS -- "Live API" --> L["Ableton Live<br/>tracks, clips, devices, transport"]
    RS -- "state for key lights" --> SD
```

- **`remote-script/StreamDeckLive`** is an Ableton [Remote Script](https://help.ableton.com/hc/en-us/articles/209072009). It runs inside Live, listens on your own computer only, and calls Live's API on Live's main thread.
- **`plugin/`** is a Stream Deck plugin built with Elgato's official [SDK](https://www.npmjs.com/package/@elgato/streamdeck). Each key sends one short request. All the lit keys share one status request every half second, and only while such keys are on screen.

## Security

The script accepts requests only from your own computer, and only when they carry the random token the plugin created. Websites open in your browser can't trigger it. See [SECURITY.md](SECURITY.md) for details.

## Troubleshooting

| Problem | Fix |
|---|---|
| Key shows a **yellow triangle** | Ableton isn't connected, nothing is selected, or the name wasn't found. The bottom of the Ableton window says which. |
| Settings panel says **"Ableton isn't connected yet"** | Do install step 3, then click **Check again**. If *StreamDeckLive* isn't in the list, restart Ableton; it only looks for scripts at startup. |
| *StreamDeckLive* still isn't listed | The settings panel shows where the script was installed. If your User Library is somewhere unusual, copy `remote-script/StreamDeckLive` into `<User Library>/Remote Scripts/` yourself. |
| **"Could not find"** a plugin | Check it appears in Ableton's browser under *Plugins*. You may need **Settings → Plug-Ins → Use VST3 Plug-In System Folders**. Restart Ableton after installing new plugins. |
| **"Port 19877 is busy"** | Ableton may be open twice, or another app uses that port. |
| Anything else | Ableton's log (`%AppData%\Ableton\Live <version>\Preferences\Log.txt` on Windows, `~/Library/Preferences/Ableton/Live <version>/Log.txt` on Mac) has `StreamDeckLive` lines. [Open an issue](../../issues) with them. |

## Build from source

Needs Node.js 20+ and Python 3. To redraw the icons: `pip install cairosvg pillow` then `python tools/icons.py plugin/com.streamdecklive.ableton.sdPlugin docs/images/keys.png`.

```bash
git clone https://github.com/EthanNordstrom/ableton-live-streamdeck.git
cd ableton-live-streamdeck/plugin
npm ci
npm run pack          # creates dist/com.streamdecklive.ableton.streamDeckPlugin
cd ..
python -m unittest discover -s tests -v   # Remote Script tests (fake Live)
node --test tests/updates.test.mjs        # update checker tests
node tests/e2e_plugin.mjs                 # plugin + script end-to-end test
```

```
remote-script/StreamDeckLive/   Ableton Remote Script (Python, runs inside Live)
plugin/src/                     Stream Deck plugin (plugin.js, installer.js, updates.js)
plugin/com.streamdecklive.ableton.sdPlugin/   manifest, icons, settings panels
tests/                          fake Live API, unit tests, end-to-end test
tools/icons.py                  vector icon set; renders every key image
```

## Updating

When a new version is out, any key's settings panel shows **Update available**. Click **Download**, then double-click the downloaded file. Your keys and settings stay as they are. Restart Ableton afterwards so it picks up the updated script.

## Uninstall

Remove the plugin in the Stream Deck app (right-click *Ableton Live Control* → Uninstall). In Ableton, set the Control Surface slot back to *None*, then delete `User Library/Remote Scripts/StreamDeckLive`.

## License

[MIT](LICENSE). Not affiliated with Ableton or Elgato. "Ableton" and "Stream Deck" are trademarks of their owners.
