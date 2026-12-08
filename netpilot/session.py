"""What is currently built in Packet Tracer (kept between messages and restarts) + history for undo."""
import json
from .config import WORKSPACE
P = WORKSPACE / "session.json"

def load():
    try: return json.loads(P.read_text(encoding="utf-8"))
    except Exception: return None

def save(sheet, layout, mode="new"):
    d = load() or {"history": []}
    if mode == "new": d["history"] = []
    elif mode == "edit" and d.get("sheet"): d["history"] = (d["history"] + [d["sheet"]])[-10:]
    elif mode == "undo" and d["history"]: d["history"].pop()
    d["sheet"], d["layout"] = sheet, {k: list(v) for k, v in layout.items()}
    P.write_text(json.dumps(d), encoding="utf-8")

def previous():
    d = load(); return d["history"][-1] if d and d.get("history") else None
