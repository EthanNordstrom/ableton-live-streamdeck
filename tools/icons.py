"""
Generates every image the plugin uses from vector (SVG) icon definitions.

    pip install cairosvg pillow
    python tools/icons.py plugin/com.streamdecklive.ableton.sdPlugin

Each icon is drawn on a 24-unit grid with one stroke weight, rendered at 4x,
cropped to its visible pixels and placed exactly in the centre of the image,
so every icon is the same weight and sits dead centre.

Outputs per action (imgs/actions/<id>/):
    icon.png / icon@2x.png        20/40 px white icon for the action list
    key.png / key@2x.png          72/144 px key image
    key-on.png / key-on@2x.png    lit state (play, record, mute, solo...)
"""

import io
import os
import sys

import cairosvg
from PIL import Image, ImageDraw

SS = 4  # supersampling factor

# ------------------------------------------------------------------ palette --
WHITE = "#F4F5F7"
GREEN = "#3DDC84"
RED = "#FF4F4F"
AMBER = "#FFB224"
YELLOW = "#FFD84D"
BLUE = "#4DA3FF"
CYAN = "#3FD0E8"
PURPLE = "#B794FF"
ORANGE = "#FF8A3D"
GREY = "#9AA0AA"
DARK = "#141518"

# --------------------------------------------------------------- icon paths --
# Each value is SVG markup on a 24x24 grid. "S" = stroked shape, "F" = filled.
S = 'fill="none" stroke="{c}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"'
F = 'fill="{c}" stroke="{c}" stroke-width="1.5" stroke-linejoin="round"'
THIN = 'fill="none" stroke="{c}" stroke-width="1.25" stroke-linecap="round" opacity="0.55"'


def g(attrs, *elements):
    return '<g %s>%s</g>' % (attrs, "".join(elements))


PLUS_BADGE = g(S, '<path d="M20 9v6M17 12h6"/>')

ICONS = {
    # transport
    "play": g(F, '<path d="M7 4.5v15l12.5-7.5z"/>'),
    "stop": g(F, '<rect x="5.5" y="5.5" width="13" height="13" rx="2"/>'),
    "playpause": g(F, '<path d="M2.5 5.5v13l9.5-6.5z"/>')
    + g(F, '<rect x="14.5" y="5.5" width="2.5" height="13" rx="0.8"/><rect x="19.5" y="5.5" width="2.5" height="13" rx="0.8"/>'),
    "record": g(S, '<circle cx="12" cy="12" r="8"/>') + g(F, '<circle cx="12" cy="12" r="4.5"/>'),
    "record-on": g(F, '<circle cx="12" cy="12" r="8.5"/>'),
    "metronome": g(S, '<path d="M8.5 3.5h7L19 20.5H5z"/><path d="M5.8 16.5h12.4"/><path d="M12 16.5l5.5-10"/>')
    + g(F, '<circle cx="17.5" cy="6.5" r="1.2"/>'),
    "loop": g(S, '<path d="M17 2.5l3.5 3.5-3.5 3.5"/><path d="M3.5 11.5v-1A4.5 4.5 0 0 1 8 6h12.5"/>'
              '<path d="M7 21.5L3.5 18 7 14.5"/><path d="M20.5 12.5v1A4.5 4.5 0 0 1 16 18H3.5"/>'),
    "tempo": g(S, '<path d="M3.5 17a8.5 8.5 0 1 1 17 0"/><path d="M12 17l4.5-5.5"/>'
               '<path d="M12 8.5v1.5M6 11l1 1M18 11l-1 1"/>') + g(F, '<circle cx="12" cy="17" r="1.6"/>'),
    "tap-tempo": g(F, '<circle cx="12" cy="12" r="3"/>') + g(S, '<circle cx="12" cy="12" r="6.5"/>')
    + g(S.replace('stroke-width="2"', 'stroke-width="2" opacity="0.6"'), '<circle cx="12" cy="12" r="10"/>'),
    "undo": g(S, '<path d="M9 14.5L4 9.5l5-5"/><path d="M4 9.5h10.5a5.5 5.5 0 0 1 0 11H11"/>'),
    "redo": g(S, '<path d="M15 14.5l5-5-5-5"/><path d="M20 9.5H9.5a5.5 5.5 0 0 0 0 11H13"/>'),
    "capture-midi": g(S, '<rect x="3" y="12" width="18" height="9.5" rx="2"/><path d="M9 12v9.5M15 12v9.5"/>'
                      '<path d="M12 2.5v6.5M9 6.5l3 3 3-3"/>'),
    # tracks
    "duplicate-track": g(S, '<rect x="2.5" y="4" width="14" height="6" rx="2"/>')
    + g(S, '<rect x="7.5" y="14" width="14" height="6" rx="2"/>') + g(S, '<path d="M9.5 10v4"/>'),
    "midi-track": g(S, '<rect x="1.5" y="4.5" width="14" height="15" rx="2"/><path d="M6.17 13v6.5M10.83 13v6.5"/>')
    + g(F, '<rect x="4.9" y="4.5" width="2.4" height="8.5" rx="0.6"/><rect x="9.7" y="4.5" width="2.4" height="8.5" rx="0.6"/>')
    + PLUS_BADGE,
    "audio-track": g(S, '<path d="M2 10.5v3M5 7v10M8 4v16M11 8.5v7M14 6v12"/>') + PLUS_BADGE,
    "mute": g(F, '<path d="M11 5L6.5 9H3v6h3.5l4.5 4z"/>') + g(S, '<path d="M16 9.5l5 5M21 9.5l-5 5"/>'),
    "solo": g(S, '<path d="M3.5 17v-5a8.5 8.5 0 0 1 17 0v5"/>')
    + g(F, '<rect x="2.5" y="14" width="5" height="7" rx="1.6"/><rect x="16.5" y="14" width="5" height="7" rx="1.6"/>'),
    "arm": g(S, '<circle cx="12" cy="12" r="8.5"/>') + g(F, '<circle cx="12" cy="12" r="3"/>'),
    "arm-on": g(F, '<circle cx="12" cy="12" r="9"/>'),
    # Headphones with a gap cut around the slash so the two don't blur together.
    "unsolo-all": '<mask id="cut"><rect x="-4" y="-4" width="32" height="32" fill="#fff"/>'
    '<path d="M2.5 2.5l19 19" stroke="#000" stroke-width="5.5" stroke-linecap="round"/></mask>'
    + '<g mask="url(#cut)">'
    + g(S, '<path d="M3.5 17v-5a8.5 8.5 0 0 1 17 0v5"/>')
    + g(F, '<rect x="2.5" y="14" width="5" height="7" rx="1.6"/><rect x="16.5" y="14" width="5" height="7" rx="1.6"/>')
    + '</g>' + g(S, '<path d="M2.5 2.5l19 19"/>'),
    # clips
    "duplicate-clip": g(S, '<rect x="8.5" y="8.5" width="13" height="13" rx="2.5"/>'
                        '<path d="M4.5 15.5a2 2 0 0 1-2-2v-9a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2"/>')
    + g(F, '<rect x="11.5" y="12" width="3" height="1.6" rx="0.6"/><rect x="15" y="15" width="3.5" height="1.6" rx="0.6"/>'
        '<rect x="12.5" y="18" width="3" height="1.6" rx="0.6"/>'),
    "create-midi-clip": g(S, '<rect x="1.5" y="4.5" width="15" height="15" rx="2.5"/>')
    + g(F, '<rect x="4.5" y="8" width="4" height="1.8" rx="0.7"/><rect x="9" y="11.2" width="4.5" height="1.8" rx="0.7"/>'
        '<rect x="6" y="14.4" width="3.5" height="1.8" rx="0.7"/>') + PLUS_BADGE,
    "delete-clip": g(S, '<path d="M3.5 6.5h17"/><path d="M9 6.5V4.5a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2"/>'
                     '<path d="M5.5 6.5l1 13a2 2 0 0 0 2 1.9h7a2 2 0 0 0 2-1.9l1-13"/><path d="M10 10.5v6.5M14 10.5v6.5"/>'),
    "quantize": g(THIN, '<path d="M4 2.5v19M12 2.5v19M20 2.5v19"/>')
    + g(F, '<rect x="4" y="4.5" width="6" height="3" rx="1"/><rect x="12" y="10.5" width="6" height="3" rx="1"/>'
        '<rect x="4" y="16.5" width="6" height="3" rx="1"/>'),
    "double-loop": g(F, '<rect x="1.5" y="6.5" width="9.5" height="11" rx="2"/>')
    + g(S, '<rect x="13" y="6.5" width="9.5" height="11" rx="2" stroke-dasharray="2.6 2.4"/>'),
    # devices
    "load-plugin": g(S, '<path d="M9 2.5v5M15 2.5v5"/><path d="M5.5 7.5h13v3.5a6.5 6.5 0 0 1-13 0z"/><path d="M12 17.5v4"/>'),
    # locators
    "locator": g(F, '<path d="M6.5 3h11L12 9.5z"/>') + g(S, '<path d="M12 9.5v12"/>'),
    "next-locator": g(F, '<path d="M3 3h10L8 9z"/>') + g(S, '<path d="M8 9v12.5"/><path d="M15.5 9.5l5 5-5 5"/>'),
    "prev-locator": g(F, '<path d="M11 3h10l-5 6z"/>') + g(S, '<path d="M16 9v12.5"/><path d="M8.5 9.5l-5 5 5 5"/>'),
    "add-locator": g(F, '<path d="M2 3h10L7 9z"/>') + g(S, '<path d="M7 9v12.5"/>') + PLUS_BADGE,
}

# id: (icon, colour, lit icon or None, lit colour)
ACTIONS = {
    "play": ("play", GREEN, "play", GREEN),
    "stop": ("stop", WHITE, None, None),
    "playpause": ("playpause", WHITE, "playpause", GREEN),
    "record": ("record", RED, "record-on", RED),
    "metronome": ("metronome", WHITE, "metronome", AMBER),
    "loop": ("loop", WHITE, "loop", AMBER),
    "tempo": ("tempo", CYAN, None, None),
    "tap-tempo": ("tap-tempo", CYAN, None, None),
    "undo": ("undo", WHITE, None, None),
    "redo": ("redo", WHITE, None, None),
    "capture-midi": ("capture-midi", YELLOW, None, None),
    "duplicate-track": ("duplicate-track", YELLOW, None, None),
    "midi-track": ("midi-track", YELLOW, None, None),
    "audio-track": ("audio-track", YELLOW, None, None),
    "mute": ("mute", WHITE, "mute", AMBER),
    "solo": ("solo", WHITE, "solo", BLUE),
    "arm": ("arm", WHITE, "arm-on", RED),
    "unsolo-all": ("unsolo-all", BLUE, None, None),
    "duplicate-clip": ("duplicate-clip", PURPLE, None, None),
    "create-midi-clip": ("create-midi-clip", PURPLE, None, None),
    "delete-clip": ("delete-clip", RED, None, None),
    "quantize": ("quantize", PURPLE, None, None),
    "double-loop": ("double-loop", PURPLE, None, None),
    "load-plugin": ("load-plugin", BLUE, None, None),
    "locator": ("locator", ORANGE, None, None),
    "next-locator": ("next-locator", ORANGE, None, None),
    "prev-locator": ("prev-locator", ORANGE, None, None),
    "add-locator": ("add-locator", ORANGE, None, None),
}


# ---------------------------------------------------------------- rendering --
def hex_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def render_icon(name, color, unit_px):
    """Render an icon so that 1 grid unit = unit_px pixels; return it cropped."""
    pad = 4
    size = int(round((24 + 2 * pad) * unit_px))
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="%d %d %d %d" width="%d" height="%d">%s</svg>'
           % (-pad, -pad, 24 + 2 * pad, 24 + 2 * pad, size, size, ICONS[name].replace("{c}", color)))
    im = Image.open(io.BytesIO(cairosvg.svg2png(bytestring=svg.encode()))).convert("RGBA")
    return im.crop(im.getchannel("A").getbbox())


def centre(canvas, icon, max_box):
    """Paste icon exactly centred, scaled down only if it exceeds max_box."""
    w, h = icon.size
    scale = min(1.0, max_box / float(max(w, h)))
    if scale < 1.0:
        icon = icon.resize((int(round(w * scale)), int(round(h * scale))), Image.LANCZOS)
        w, h = icon.size
    W, H = canvas.size
    layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    layer.paste(icon, ((W - w) // 2, (H - h) // 2), icon)
    return Image.alpha_composite(canvas, layer)


def key_background(px, accent=None):
    """Dark key with a soft top-light gradient; solid accent colour when lit."""
    top, bottom = ((44, 46, 52), (20, 21, 24))
    if accent:
        r, g_, b = hex_rgb(accent)
        top = tuple(int(c * 0.95) for c in (r, g_, b))
        bottom = tuple(int(c * 0.62) for c in (r, g_, b))
    im = Image.new("RGBA", (px, px))
    d = ImageDraw.Draw(im)
    for y in range(px):
        t = y / float(px - 1)
        d.line([(0, y), (px, y)], fill=tuple(int(a + (b - a) * t) for a, b in zip(top, bottom)) + (255,))
    return im


def make_key(name, color, px, lit_accent=None):
    big = px * SS
    canvas = key_background(big, lit_accent)
    icon_color = color
    if lit_accent:
        icon_color = DARK if lit_accent in (AMBER, YELLOW, GREEN) else WHITE
    # 24 grid units span 56% of the key; nothing may exceed 68%.
    icon = render_icon(name, icon_color, big * 0.56 / 24)
    canvas = centre(canvas, icon, big * 0.68)
    return canvas.resize((px, px), Image.LANCZOS)


def make_list_icon(name, px):
    big = px * SS
    canvas = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    icon = render_icon(name, "#FFFFFF", big * 0.86 / 24)
    return centre(canvas, icon, big * 0.92).resize((px, px), Image.LANCZOS)


def save(im, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    im.save(path)


def main(out):
    for aid, (icon, color, lit_icon, lit_color) in ACTIONS.items():
        base = os.path.join(out, "imgs", "actions", aid)
        save(make_list_icon(icon, 20), base + "/icon.png")
        save(make_list_icon(icon, 40), base + "/icon@2x.png")
        save(make_key(icon, color, 72), base + "/key.png")
        save(make_key(icon, color, 144), base + "/key@2x.png")
        if lit_icon:
            save(make_key(lit_icon, color, 72, lit_color), base + "/key-on.png")
            save(make_key(lit_icon, color, 144, lit_color), base + "/key-on@2x.png")
    # Category icon (action list group) and plugin icon.
    save(make_list_icon("playpause", 28), os.path.join(out, "imgs/plugin/category-icon.png"))
    save(make_list_icon("playpause", 56), os.path.join(out, "imgs/plugin/category-icon@2x.png"))
    save(make_key("playpause", ORANGE, 288), os.path.join(out, "imgs/plugin/marketplace.png"))
    save(make_key("playpause", ORANGE, 576), os.path.join(out, "imgs/plugin/marketplace@2x.png"))


def contact_sheet(out, path):
    """All keys (and lit states) on one image, for the README."""
    tiles = []
    for aid, (_, _, lit_icon, _) in ACTIONS.items():
        base = os.path.join(out, "imgs", "actions", aid)
        tiles.append(Image.open(base + "/key@2x.png"))
        if lit_icon:
            tiles.append(Image.open(base + "/key-on@2x.png"))
    cols, gap, size = 10, 14, 144
    rows = (len(tiles) + cols - 1) // cols
    sheet = Image.new("RGBA", (cols * (size + gap) + gap, rows * (size + gap) + gap), (13, 17, 23, 255))
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, size - 1, size - 1], radius=22, fill=255)
    for i, t in enumerate(tiles):
        x, y = gap + (i % cols) * (size + gap), gap + (i // cols) * (size + gap)
        sheet.paste(t, (x, y), mask)
    sheet.save(path)


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else "plugin/com.streamdecklive.ableton.sdPlugin"
    main(target)
    if len(sys.argv) > 2:
        contact_sheet(target, sys.argv[2])
    print("icons written to", target)
