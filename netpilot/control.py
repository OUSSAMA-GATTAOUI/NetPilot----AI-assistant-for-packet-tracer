import time

class Stopped(Exception): pass

class Control:
    """Shared run flags + event sink. UI and CLI both read/write this."""
    def __init__(self, emit=None):
        self.emit = emit or (lambda kind, text, data=None: print(f"[{kind}] {text}"))
        self.stop = False; self.paused = False; self.once = False; self.learning = False

    def checkpoint(self):
        if self.stop: raise Stopped()
        while self.paused and not self.once and not self.stop: time.sleep(0.1)
        self.once = False
        if self.stop: raise Stopped()

current = Control()
def set_current(c):
    global current; current = c
