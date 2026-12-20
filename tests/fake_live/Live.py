"""A tiny fake of Ableton's Live module: just enough to exercise the script."""


class Item(object):
    def __init__(self, name, children=(), loadable=True, folder=False):
        self.name = name
        self.children = list(children)
        self.is_loadable = loadable
        self.is_folder = folder


def folder(name, children):
    return Item(name, children, loadable=False, folder=True)


class Browser(object):
    def __init__(self):
        self.loaded = []
        self.plugins = folder("Plugins", [
            folder("VST", [folder("FabFilter", [Item("FabFilter Pro-Q 3"), Item("FabFilter Pro-Q 3 (Mono)")])]),
            folder("VST3", [folder("FabFilter", [
                Item("FabFilter Pro-Q 3"), Item("FabFilter Pro-Q 3 (Mono)"), Item("FabFilter Pro-L 2")])]),
        ])
        self.audio_effects = folder("Audio Effects", [Item("EQ Eight", [Item("Preset A")]), Item("Glue Compressor")])
        self.instruments = folder("Instruments", [Item("Operator")])
        self.midi_effects = folder("MIDI Effects", [])
        self.user_library = folder("User Library", [folder("Presets", [Item("My Vocal Chain.adg")])])

    def load_item(self, item):
        self.loaded.append(item)


class AppView(object):
    focused_document_view = "Session"


class _App(object):
    def __init__(self):
        self.browser = Browser()
        self.view = AppView()


_app = _App()


def reset():
    global _app
    _app = _App()
    return _app


class Application(object):
    @staticmethod
    def get_application():
        return _app


class Song(object):
    class RecordingQuantization(object):
        rec_q_no_q = 0
        rec_q_quarter = 1
        rec_q_eight = 2
        rec_q_eight_triplet = 3
        rec_q_eight_eight_triplet = 4
        rec_q_sixtenth = 5
        rec_q_sixtenth_triplet = 6
        rec_q_sixtenth_sixtenth_triplet = 7
        rec_q_thirtysecond = 8
