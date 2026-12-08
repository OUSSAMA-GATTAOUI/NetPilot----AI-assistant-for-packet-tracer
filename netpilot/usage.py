"""Counts the requests sent to an external AI during one task, so you can see whether the app handled it by itself."""
from collections import Counter
_log = []

def reset(): _log.clear()
def count(): return len(_log)

def note(why, spec):
    from . import control
    _log.append((why, spec))
    control.current.emit("ai", f"AI request #{len(_log)}: {why}  ->  {spec}", len(_log))

def summary():
    if not _log:
        return "AI usage: none. This was handled entirely by the app itself (rules, templates, screen reading), with no external AI."
    c = Counter(w for w, _ in _log)
    return (f"AI usage: {len(_log)} request(s) sent to an external AI ({', '.join(f'{n}x {w}' for w, n in c.items())}). "
            f"Models: {', '.join(sorted({s for _, s in _log}))}.")
