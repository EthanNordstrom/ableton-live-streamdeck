"""Minimal stand-in for Live's _Framework.ControlSurface used by the tests."""


class ControlSurface(object):
    def __init__(self, c_instance):
        self._song = c_instance
        self.messages = []
        self.logs = []

    def song(self):
        return self._song

    def log_message(self, *args):
        self.logs.append(" ".join(str(a) for a in args))

    def show_message(self, message):
        self.messages.append(message)

    def update_display(self):
        pass

    def disconnect(self):
        pass
