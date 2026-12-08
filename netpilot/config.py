import os, re, json, time
from pathlib import Path
from dotenv import load_dotenv
load_dotenv()
ROOT = Path(__file__).resolve().parent.parent
WORKSPACE = ROOT / "workspace"; WORKSPACE.mkdir(exist_ok=True)
AGENT_MODEL = os.getenv("AGENT_MODEL", os.getenv("NETPILOT_MODEL", "gemini-2.5-flash"))
PLANNER_MODEL = os.getenv("PLANNER_MODEL", "gemini-2.5-flash")
MODEL = AGENT_MODEL
PT = {"pt_title": "Packet Tracer", "step_delay": 0.8}
MAX_RETRIES = 2
PARSER = os.getenv("PARSER", "1") != "0"
EVIDENCE = os.getenv("EVIDENCE", "1") != "0"
MAX_TOOL_ITERS = 14

PROVIDERS = {
    "gemini": ("GEMINI_API_KEY", "https://generativelanguage.googleapis.com/v1beta/openai/"),
    "groq": ("GROQ_API_KEY", "https://api.groq.com/openai/v1"),
    "openrouter": ("OPENROUTER_API_KEY", "https://openrouter.ai/api/v1"),
    "ollama": (None, "http://localhost:11434/v1"),
}
PROVIDER = os.getenv("PROVIDER", "gemini").lower()
POOL = [x.strip() for x in os.getenv("MODEL_POOL", "").split(",") if x.strip()]
AUTO = {"groq": ["llama-3.3-70b-versatile", "llama-3.1-8b-instant"], "openrouter": ["openrouter/free"]}
MAX_WAIT = int(os.getenv("QUOTA_MAX_WAIT", "900"))
_QFILE = WORKSPACE / "quota.json"

def parse(spec):
    head, _, rest = spec.partition(":")
    return (head.lower(), rest) if rest and head.lower() in PROVIDERS else (PROVIDER, spec)

def _has_key(provider):
    env = PROVIDERS[provider][0]
    return env is None or bool(os.getenv(env, ""))

def _all_specs(role):
    first, second = (PLANNER_MODEL, AGENT_MODEL) if role == "planner" else (AGENT_MODEL, PLANNER_MODEL)
    auto = [f"{p}:{m}" for p, ms in AUTO.items() if os.getenv("AUTO_POOL", "1") != "0" and _has_key(p) for m in ms]
    return list(dict.fromkeys([first] + POOL + [second] + auto))

def _order(role):
    specs = [s for s in _all_specs(role) if _has_key(parse(s)[0])]
    if not specs:
        env = PROVIDERS[PROVIDER][0]
        raise RuntimeError(f"{env} missing. Copy .env.example to .env and set at least one key.")
    return specs

def _load():
    try:
        d = json.loads(_QFILE.read_text(encoding="utf-8")); now = time.time()
        return {k: v for k, v in d.items() if v > now}
    except Exception: return {}
_until = _load()

def _mark(spec, kind, delay):
    now = time.time()
    default = {"daily": 1800, "rate": 60, "transient": 30, "bad": 900}[kind]
    d = min(max(delay or default, 1800 if kind == "daily" else 5), 86400)
    _until[spec] = now + d
    try: _QFILE.write_text(json.dumps(_until), encoding="utf-8")
    except Exception: pass

def _delay(e, s):
    try:
        h = getattr(getattr(e, "response", None), "headers", None)
        if h and h.get("retry-after"): return float(h.get("retry-after"))
    except Exception: pass
    m = re.search(r"(?:try again in|retry in|retrydelay|retry after)\D{0,6}((?:\d+(?:\.\d+)?(?:ms|h|m|s)\s*){1,4})", s)
    if not m: return None
    mult = {"h": 3600, "m": 60, "s": 1, "ms": 0.001}
    return sum(float(n) * mult[u] for n, u in re.findall(r"(\d+(?:\.\d+)?)(ms|h|m|s)", m.group(1)))

class InvalidModelResponse(Exception):
    """Raised when a model returns no valid structured response."""

def _classify(e):
    """-> (kind, delay_seconds). kind: daily | rate | transient | bad | fatal (fatal = our own bug, show it)."""
    if isinstance(e, InvalidModelResponse): return "bad", None
    s = str(e).lower(); code = getattr(e, "status_code", None); delay = _delay(e, s)
    daily = any(k in s for k in ("per day", "perday", "per-day", "per_day", "daily", "tpd", "rpd"))
    if code == 402 or ("credit" in s and ("insufficient" in s or "afford" in s)): return "daily", delay or 3600
    if code == 429 or "429" in s or "resource_exhausted" in s or "rate limit" in s or "rate_limit" in s or "quota" in s or code == 413 or "too large" in s:
        return ("daily" if daily else "rate"), delay
    if code in (401, 403): return "bad", 3600
    if code in (500, 502, 503, 504, 529) or any(k in s for k in ("overloaded", "unavailable", "timed out", "timeout", "connection", "temporarily")):
        return "transient", delay
    name = type(e).__name__
    if code == 404 or name in ("OutputParserException", "ValidationError") or any(k in s for k in
            ("tool_use_failed", "failed to call a function", "not support", "does not support", "not found", "no endpoints", "function calling", "tool")):
        return "bad", 600
    return "fatal", None

def _next(role):
    now = time.time(); order = _order(role)
    for s in order:
        if _until.get(s, 0) <= now: return s, 0
    return None, min(_until.get(s, 0) for s in order) - now

def _sleep(sec):
    from . import control
    end = time.time() + sec
    while time.time() < end:
        control.current.checkpoint(); time.sleep(min(1, max(0.05, end - time.time())))

def pick(role):
    spec, wait = _next(role)
    return spec or _order(role)[0]

OFFLINE = os.getenv("OFFLINE", "0") == "1"

class OfflineBlocked(Exception):
    """Raised instead of calling an external AI when offline mode is on."""

def with_fallback(role, fn, why=""):
    """fn(provider, model). Any quota / rate / overload / tool-support problem silently moves to the next model."""
    from . import control, usage
    if OFFLINE: raise OfflineBlocked("Offline mode is on: no external AI is used.")
    order = _order(role)
    invalid_responses = set()
    last = None
    for _ in range(80):
        control.current.checkpoint()
        spec, wait = _next(role)
        if spec is None:
            if wait > MAX_WAIT:
                raise RuntimeError("All your free models reached their limit and none resets within "
                                   f"{MAX_WAIT // 60} min. Progress is saved: press Resume plan later, or add another provider key / MODEL_POOL entry in .env.")
            if wait > 10: control.current.emit("say", f"Free quotas are cooling down, continuing in about {int(wait) + 1} s...")
            _sleep(wait + 1); continue
        prov, model = parse(spec)
        usage.note(why or ("planning" if role == "planner" else "agent step"), spec)
        try: return fn(prov, model)
        except Exception as e:
            if isinstance(e, control.Stopped): raise
            if isinstance(e, InvalidModelResponse):
                invalid_responses.add(spec)
                if len(invalid_responses) == len(order):
                    raise RuntimeError("Every configured model returned an invalid response.") from e
            kind, delay = _classify(e)
            if kind == "fatal": raise
            _mark(spec, kind, delay); last = e
    raise RuntimeError(f"Every model failed. Last error: {last}")

def client(provider=None):
    """Raw OpenAI-compatible client (keeps Gemini thought signatures intact in the tool loop)."""
    provider = provider or PROVIDER
    env, base = PROVIDERS[provider]
    key = "ollama" if env is None else os.getenv(env, "")
    if not key: raise RuntimeError(f"{env} missing. Copy .env.example to .env and set it.")
    from openai import OpenAI
    return OpenAI(api_key=key, base_url=base, timeout=900 if env is None else 120, max_retries=0)

def llm_for(provider, model, temp=0.1):
    env, base = PROVIDERS[provider]
    key = "ollama" if env is None else os.getenv(env, "")
    if not key: raise RuntimeError(f"{env} missing. Copy .env.example to .env and set it.")
    from langchain_openai import ChatOpenAI
    return ChatOpenAI(model=model, api_key=key, base_url=base, temperature=temp, timeout=900 if env is None else 120, max_retries=0)


def supports_vision(provider, model):
    m = model.lower()
    if provider == "ollama": return any(k in m for k in ("vl", "vision", "llava", "minicpm", "moondream", "gemma3"))
    if provider == "groq": return any(k in m for k in ("vision", "llama-4", "scout", "maverick"))
    return True

def slug(text, fallback="lab"):
    import re, unicodedata
    t = "".join(c for c in unicodedata.normalize("NFD", text or "") if unicodedata.category(c) != "Mn")
    return re.sub(r"[^A-Za-z0-9]+", "_", t).strip("_")[:40] or fallback
