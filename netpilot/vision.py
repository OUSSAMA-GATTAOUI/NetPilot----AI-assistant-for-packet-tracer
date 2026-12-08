import mss, numpy as np, pyautogui
from PIL import Image
_ocr = None

def _engine():
    global _ocr
    if _ocr is None:
        from rapidocr_onnxruntime import RapidOCR
        _ocr = RapidOCR()
    return _ocr

def clamp(r):
    W, H = pyautogui.size()
    l, t = max(0, r["left"]), max(0, r["top"])
    return {"left": l, "top": t, "width": max(40, min(r["width"], W - l)), "height": max(40, min(r["height"], H - t))}

def read(region, scale=1):
    region = clamp(region)
    with mss.mss() as s:
        shot = s.grab(region)
    img = Image.frombytes("RGB", shot.size, shot.rgb)
    if scale != 1: img = img.resize((int(img.width * scale), int(img.height * scale)), Image.LANCZOS)
    res, _ = _engine()(np.array(img))
    out = []
    for box, text, _score in (res or []):
        xs = [p[0] for p in box]; ys = [p[1] for p in box]
        out.append((text.strip(), region["left"] + int(sum(xs) / 4 / scale), region["top"] + int(sum(ys) / 4 / scale)))
    return out

def find(word, region, exact=False):
    w = word.lower()
    for sc in (1, 2):
        for text, x, y in read(region, sc):
            t = text.lower()
            if (t == w) if exact else (w in t): return x, y
    return None


def read_b64(b64):
    """OCR of a picture (not the screen): returns (text, x, y) in picture pixels."""
    import base64, io
    img = Image.open(io.BytesIO(base64.b64decode(b64))).convert("RGB")
    res, _ = _engine()(np.array(img))
    out = []
    for box, text, _score in (res or []):
        xs = [p[0] for p in box]; ys = [p[1] for p in box]
        out.append((text.strip(), int(sum(xs) / 4), int(sum(ys) / 4)))
    return out

def figure_text(images, limit=6000):
    """Text found inside figures with positions, so a text-only model can rebuild the topology."""
    parts = []
    for i, (_mime, b64) in enumerate(images, 1):
        items = sorted(read_b64(b64), key=lambda t: (t[2] // 25, t[1]))
        parts.append(f"[Figure {i}] " + " ; ".join(f"{t}@({x},{y})" for t, x, y in items))
    return "\n".join(parts)[:limit]


def ocr_lines(b64):
    """OCR of a scanned page as plain text lines in reading order."""
    items = sorted(read_b64(b64), key=lambda t: (t[2], t[1])); lines, cur, y0 = [], [], None
    for t, x, y in items:
        if y0 is None or abs(y - y0) > 14:
            if cur: lines.append(" ".join(w for _, w in sorted(cur)))
            cur, y0 = [], y
        cur.append((x, t))
    if cur: lines.append(" ".join(w for _, w in sorted(cur)))
    return "\n".join(lines)
