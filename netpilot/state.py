import json
from .config import WORKSPACE
P = WORKSPACE / "state.json"

def save(d): P.write_text(json.dumps(d, indent=2), encoding="utf-8")
def load(): return json.loads(P.read_text(encoding="utf-8")) if P.exists() else None
def clear():
    if P.exists(): P.unlink()
