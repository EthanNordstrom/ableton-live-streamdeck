import sys, os
from PIL import Image, ImageDraw, ImageFont
OUT = sys.argv[1]
BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
S = 4  # supersample
BG = (27, 27, 31, 255)
ORANGE = (255, 166, 0, 255); WHITE = (235, 235, 235, 255); GREEN = (70, 200, 110, 255)
BLUE = (60, 150, 255, 255); GREY = (120, 120, 125, 255); RED = (230, 80, 70, 255); YELLOW=(255, 214, 60, 255)

def font(px): return ImageFont.truetype(BOLD, px)

def text(d, xy, t, size, col):
    f = font(size); d.text(xy, t, font=f, fill=col, anchor="mm")

def plus(d, cx, cy, r, col, w):
    d.line([(cx-r, cy), (cx+r, cy)], fill=col, width=w); d.line([(cx, cy-r), (cx, cy+r)], fill=col, width=w)

# each glyph draws on a 144*S canvas (coords in 144 space, scaled by k)
def g_play(d, k, c): d.polygon([(48*k, 30*k), (48*k, 98*k), (104*k, 64*k)], fill=c)
def g_stop(d, k, c): d.rectangle([44*k, 34*k, 100*k, 90*k], fill=c)
def g_playpause(d, k, c):
    d.polygon([(26*k, 34*k), (26*k, 94*k), (72*k, 64*k)], fill=c)
    d.rectangle([84*k, 36*k, 96*k, 92*k], fill=c); d.rectangle([106*k, 36*k, 118*k, 92*k], fill=c)
def tracks(d, k, c, n=2):
    for i in range(n):
        y = (36 + i*26)*k; d.rounded_rectangle([22*k, y, 92*k, y+18*k], radius=4*k, fill=c)
def g_dup_track(d, k, c): tracks(d, k, c); plus(d, 110*k, 64*k, 14*k, c, int(7*k))
def g_dup_clip(d, k, c):
    d.rounded_rectangle([30*k, 28*k, 92*k, 72*k], radius=6*k, outline=c, width=int(7*k))
    d.rounded_rectangle([52*k, 52*k, 114*k, 96*k], radius=6*k, fill=c)
def g_midi(d, k, c):
    for i in range(5): d.rectangle([(18+i*16)*k, 34*k, (30+i*16)*k, 94*k], fill=c)
    plus(d, 116*k, 64*k, 14*k, c, int(7*k))
def g_audio(d, k, c):
    hs = [10, 26, 40, 22, 34, 14, 28, 8]
    for i, h in enumerate(hs):
        x = (16+i*10)*k; d.rectangle([x, (64-h)*k, x+6*k, (64+h)*k], fill=c)
    plus(d, 116*k, 64*k, 14*k, c, int(7*k))
def g_fx(d, k, c):
    d.rounded_rectangle([24*k, 26*k, 120*k, 102*k], radius=10*k, outline=c, width=int(7*k))
    text(d, (72*k, 64*k), "FX", int(44*k), c)
def g_letter(letter):
    def g(d, k, c):
        d.rounded_rectangle([36*k, 26*k, 108*k, 98*k], radius=10*k, outline=c, width=int(7*k))
        text(d, (72*k, 63*k), letter, int(50*k), c)
    return g
def g_letter_fill(letter, fg):
    def g(d, k, c):
        d.rounded_rectangle([36*k, 26*k, 108*k, 98*k], radius=10*k, fill=c)
        text(d, (72*k, 63*k), letter, int(50*k), fg)
    return g
def g_unsolo(d, k, c):
    g_letter("S")(d, k, c); d.line([(30*k, 104*k), (114*k, 20*k)], fill=c, width=int(8*k))
def flag(d, k, c, cx):
    d.polygon([((cx-22)*k, 30*k), ((cx+22)*k, 30*k), (cx*k, 56*k)], fill=c)
    d.line([(cx*k, 56*k), (cx*k, 100*k)], fill=c, width=int(6*k))
def g_locator(d, k, c): flag(d, k, c, 72)
def g_next(d, k, c):
    flag(d, k, c, 96); d.polygon([(22*k, 52*k), (22*k, 84*k), (54*k, 68*k)], fill=c)
def g_prev(d, k, c):
    flag(d, k, c, 48); d.polygon([(122*k, 52*k), (122*k, 84*k), (90*k, 68*k)], fill=c)
def g_add_loc(d, k, c): flag(d, k, c, 58); plus(d, 108*k, 72*k, 16*k, c, int(7*k))

DEJAVU = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
def symbol(ch, size=70):
    def g(d, k, c):
        f = ImageFont.truetype(DEJAVU, int(size*k)); d.text((72*k, 62*k), ch, font=f, fill=c, anchor="mm")
    return g
def label(t, size=40, box=True):
    def g(d, k, c):
        if box: d.rounded_rectangle([18*k, 30*k, 126*k, 96*k], radius=10*k, outline=c, width=int(6*k))
        text(d, (72*k, 63*k), t, int(size*k), c)
    return g
def g_record(d, k, c): d.ellipse([40*k, 30*k, 104*k, 94*k], fill=c)
def g_record_ring(d, k, c): d.ellipse([40*k, 30*k, 104*k, 94*k], outline=c, width=int(8*k))
def g_metronome(d, k, c):
    d.polygon([(52*k, 100*k), (92*k, 100*k), (80*k, 26*k), (64*k, 26*k)], outline=c, width=int(6*k))
    d.line([(72*k, 88*k), (98*k, 40*k)], fill=c, width=int(6*k))
def g_loop(d, k, c):
    d.arc([22*k, 34*k, 122*k, 94*k], 200, 340, fill=c, width=int(8*k))
    d.arc([22*k, 34*k, 122*k, 94*k], 20, 160, fill=c, width=int(8*k))
    d.polygon([(106*k, 34*k), (124*k, 50*k), (100*k, 54*k)], fill=c)
    d.polygon([(38*k, 94*k), (20*k, 78*k), (44*k, 74*k)], fill=c)
def clip_box(d, k, c):
    d.rounded_rectangle([20*k, 34*k, 88*k, 94*k], radius=6*k, outline=c, width=int(6*k))
    for i in range(3): d.rectangle([(32+i*16)*k, (50+i*10)*k, (42+i*16)*k, (58+i*10)*k], fill=c)
def g_new_clip(d, k, c): clip_box(d, k, c); plus(d, 112*k, 64*k, 14*k, c, int(7*k))
def g_del_clip(d, k, c):
    clip_box(d, k, c); r = 12*k
    d.line([(112*k-r, 64*k-r), (112*k+r, 64*k+r)], fill=c, width=int(7*k)); d.line([(112*k-r, 64*k+r), (112*k+r, 64*k-r)], fill=c, width=int(7*k))
def g_quantize(d, k, c):
    for i in range(5): d.line([((24+i*24)*k, 30*k), ((24+i*24)*k, 98*k)], fill=c, width=int(2*k))
    for i, y in enumerate([44, 70, 56, 82]): d.rectangle([(24+i*24)*k, (y-6)*k, (40+i*24)*k, (y+6)*k], fill=c)
def g_capture(d, k, c):
    for i in range(4): d.rectangle([(20+i*14)*k, 40*k, (30+i*14)*k, 90*k], fill=c)
    d.ellipse([84*k, 46*k, 120*k, 82*k], outline=c, width=int(6*k)); d.ellipse([96*k, 58*k, 108*k, 70*k], fill=c)

ACTIONS = {
  "record": (g_record_ring, RED, (g_record, RED)),
  "metronome": (g_metronome, WHITE, (g_metronome, ORANGE)),
  "loop": (g_loop, WHITE, (g_loop, ORANGE)),
  "tempo": (label("BPM", 34), WHITE, None),
  "tap-tempo": (label("TAP", 36), WHITE, None),
  "undo": (symbol("\u21b6", 86), WHITE, None),
  "redo": (symbol("\u21b7", 86), WHITE, None),
  "capture-midi": (g_capture, YELLOW, None),
  "arm": (g_record_ring, WHITE, (g_record, RED)),
  "create-midi-clip": (g_new_clip, YELLOW, None),
  "delete-clip": (g_del_clip, RED, None),
  "quantize": (g_quantize, BLUE, None),
  "double-loop": (label("\u00d72", 46), ORANGE, None),
  # name: (glyph, key colour, state2 (glyph, colour) or None)
  "play": (g_play, GREEN, (g_play, (140, 255, 170, 255))),
  "stop": (g_stop, WHITE, None),
  "playpause": (g_playpause, WHITE, (g_playpause, GREEN)),
  "duplicate-track": (g_dup_track, ORANGE, None),
  "duplicate-clip": (g_dup_clip, ORANGE, None),
  "midi-track": (g_midi, YELLOW, None),
  "audio-track": (g_audio, YELLOW, None),
  "load-plugin": (g_fx, BLUE, None),
  "mute": (g_letter("M"), WHITE, (g_letter_fill("M", BG), GREY)),
  "solo": (g_letter("S"), WHITE, (g_letter_fill("S", BG), BLUE)),
  "unsolo-all": (g_unsolo, BLUE, None),
  "locator": (g_locator, ORANGE, None),
  "next-locator": (g_next, ORANGE, None),
  "prev-locator": (g_prev, ORANGE, None),
  "add-locator": (g_add_loc, ORANGE, None),
}

def render(glyph, col, size, bg):
    big = 144*S
    im = Image.new("RGBA", (big, big), bg if bg else (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    if bg: d.rounded_rectangle([0, 0, big-1, big-1], radius=0, fill=bg)
    glyph(d, S, col)
    return im.resize((size, size), Image.LANCZOS)

def save(im, path): os.makedirs(os.path.dirname(path), exist_ok=True); im.save(path)

for name, (glyph, col, st2) in ACTIONS.items():
    base = os.path.join(OUT, "imgs/actions", name)
    save(render(glyph, WHITE, 20, None), base + "/icon.png")
    save(render(glyph, WHITE, 40, None), base + "/icon@2x.png")
    save(render(glyph, col, 72, BG), base + "/key.png")
    save(render(glyph, col, 144, BG), base + "/key@2x.png")
    if st2:
        save(render(st2[0], st2[1], 72, BG), base + "/key-on.png")
        save(render(st2[0], st2[1], 144, BG), base + "/key-on@2x.png")

# plugin / category icons
def g_logo(d, k, c):
    g_play(d, k, c)
save(render(g_logo, WHITE, 28, None), OUT + "/imgs/plugin/category-icon.png")
save(render(g_logo, WHITE, 56, None), OUT + "/imgs/plugin/category-icon@2x.png")
def logo(size):
    im = render(g_playpause, ORANGE, size, BG); return im
save(logo(288), OUT + "/imgs/plugin/marketplace.png")
save(logo(576), OUT + "/imgs/plugin/marketplace@2x.png")
print("ok")
