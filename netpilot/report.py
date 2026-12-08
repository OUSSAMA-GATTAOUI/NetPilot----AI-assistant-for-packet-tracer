"""Screenshots collected during the run; they end up in the final report (workspace/answers.docx)."""
import json, re
from . import config, vision
D = config.WORKSPACE / "shots"; INDEX = D / "index.json"

def _load():
    try: return json.loads(INDEX.read_text(encoding="utf-8"))
    except Exception: return []

def reset():
    D.mkdir(exist_ok=True)
    for f in D.glob("*"):
        try: f.unlink()
        except Exception: pass
    INDEX.write_text("[]", encoding="utf-8")

def shot(caption, region):
    """Save a screenshot of a screen region and remember its caption."""
    import mss
    from PIL import Image
    D.mkdir(exist_ok=True); items = _load()
    with mss.mss() as m: s = m.grab(vision.clamp(region))
    path = D / f"{len(items) + 1:02d}_{re.sub(r'[^A-Za-z0-9]+', '_', caption)[:40]}.png"
    Image.frombytes("RGB", s.size, s.rgb).save(path)
    items.append({"path": str(path), "caption": caption}); INDEX.write_text(json.dumps(items), encoding="utf-8")
    return str(path)

def items(): return _load()
