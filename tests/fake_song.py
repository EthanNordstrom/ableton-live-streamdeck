"""A fake Live Song with tracks, clips and locators for the tests."""


class Clip(object):
    def __init__(self, name="clip", midi=True, length=16.0, arrangement=False, parent=None):
        self.name = name
        self.is_midi_clip = midi
        self.length = length
        self.is_arrangement_clip = arrangement
        self.canonical_parent = parent
        self.quantized = None
        self.loops_doubled = 0

    def quantize(self, grid, amount):
        self.quantized = (grid, amount)

    def duplicate_loop(self):
        self.loops_doubled += 1
        self.length *= 2


class Slot(object):
    def __init__(self, clip=None):
        self.clip = clip

    @property
    def has_clip(self):
        return self.clip is not None

    def create_clip(self, length):
        if self.clip is not None:
            raise RuntimeError("slot not empty")
        self.clip = Clip(length=length)

    def delete_clip(self):
        self.clip = None


class Track(object):
    def __init__(self, name, midi=True, armable=True):
        self.name = name
        self.mute = False
        self.solo = False
        self.arm = False
        self.can_be_armed = armable
        self.has_midi_input = midi
        self.clip_slots = [Slot(Clip()), Slot(), Slot()]
        self.arrangement_clips = []

    def duplicate_clip_slot(self, i):
        self.clip_slots[i + 1].clip = Clip(self.clip_slots[i].clip.name)
        return i + 1

    def create_midi_clip(self, start, length):
        clip = Clip(length=length, arrangement=True, parent=self)
        clip.start_time = start
        self.arrangement_clips.append(clip)
        return clip

    def delete_clip(self, clip):
        self.arrangement_clips.remove(clip)


class Cue(object):
    def __init__(self, song, name, time):
        self.song = song
        self.name = name
        self.time = time

    def jump(self):
        self.song.current_song_time = self.time


class View(object):
    pass


class Song(object):
    def __init__(self):
        self.tracks = [Track("DRUMS"), Track("Sidechain Group"), Track("Reese Bass"), Track("Vox", midi=False)]
        self.return_tracks = [Track("A-Reverb", armable=False)]
        self.master_track = Track("Master", armable=False)
        self.view = View()
        self.view.selected_track = self.tracks[2]
        self.view.highlighted_clip_slot = self.tracks[2].clip_slots[0]
        self.view.detail_clip = None
        self.current_song_time = 0.0
        self.is_playing = False
        self.record_mode = False
        self.metronome = False
        self.loop = False
        self.tempo = 120.0
        self.signature_numerator = 4
        self.signature_denominator = 4
        self.can_undo = True
        self.can_redo = False
        self.can_capture_midi = False
        self.can_jump_to_next_cue = True
        self.can_jump_to_prev_cue = False
        self.cue_points = [Cue(self, "Drop", 64), Cue(self, "Intro", 0), Cue(self, "Break", 128), Cue(self, "Drop", 192)]
        self.calls = []

    def start_playing(self):
        self.is_playing = True
        self.calls.append("start")

    def stop_playing(self):
        self.is_playing = False
        self.calls.append("stop")

    def continue_playing(self):
        self.is_playing = True
        self.calls.append("continue")

    def tap_tempo(self):
        self.calls.append("tap")

    def undo(self):
        self.calls.append("undo")

    def redo(self):
        self.calls.append("redo")

    def capture_midi(self):
        self.calls.append("capture")

    def jump_to_next_cue(self):
        self.calls.append("next_cue")

    def jump_to_prev_cue(self):
        self.calls.append("prev_cue")

    def set_or_delete_cue(self):
        self.cue_points.append(Cue(self, "", self.current_song_time))

    def duplicate_track(self, i):
        self.tracks.insert(i + 1, Track(self.tracks[i].name + " copy"))

    def create_midi_track(self, i):
        self._insert(Track("MIDI"), i)

    def create_audio_track(self, i):
        self._insert(Track("Audio", midi=False), i)

    def _insert(self, track, i):
        if i < 0:
            self.tracks.append(track)
        else:
            self.tracks.insert(i, track)
