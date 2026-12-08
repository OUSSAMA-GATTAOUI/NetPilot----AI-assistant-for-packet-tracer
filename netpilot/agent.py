import json
from langchain_core.utils.function_calling import convert_to_openai_tool
from . import config, prompts, control
from .tools import ALL

def _short(x, n=160):
    s = str(x).replace("\n", " "); return s if len(s) <= n else s[:n] + "..."

SIG = {"google": {"thought_signature": "skip_thought_signature_validator"}}

def _for(provider, msgs):
    """Copy of the history adapted to the provider about to receive it (lets the pool switch providers mid-task)."""
    out = []
    for m in msgs:
        m = dict(m)
        if m.get("role") == "assistant":
            m = {k: v for k, v in m.items() if k in ("role", "content", "tool_calls")}
            tcs = []
            for tc in m.get("tool_calls") or []:
                tc = {k: v for k, v in tc.items() if k in ("id", "type", "function", "extra_content")}
                if provider == "gemini": tc.setdefault("extra_content", SIG)
                else: tc.pop("extra_content", None)
                tcs.append(tc)
            if tcs: m["tool_calls"] = tcs
            else: m.pop("tool_calls", None)
            if m.get("content") is None: m["content"] = ""
        out.append(m)
    return out

def run_agent(task: str, repair=False, role="agent"):
    ctrl = control.current
    specs = [convert_to_openai_tool(t) for t in ALL]; by = {t.name: t for t in ALL}
    msgs = [{"role": "system", "content": prompts.AGENT + (prompts.REPAIR if repair else "")},
            {"role": "user", "content": task}]
    log = []
    for _ in range(config.MAX_TOOL_ITERS):
        ctrl.checkpoint()
        r = config.with_fallback(role, lambda p, mo: config.client(p).chat.completions.create(model=mo, messages=_for(p, msgs), tools=specs, temperature=0.1), why="agent step")
        m = r.choices[0].message
        d = m.model_dump(exclude_none=True)
        msgs.append(d)
        if not m.tool_calls: return m.content or "", log
        for call in m.tool_calls:
            name = call.function.name
            try: args = json.loads(call.function.arguments or "{}")
            except Exception: args = {}
            ctrl.emit("tool", f"{name}({_short(args)})")
            try: out = by[name].invoke(args)
            except control.Stopped: raise
            except Exception as e: out = f"ERROR: {e}"
            ctrl.emit("result", _short(out)); log.append((name, str(out)))
            msgs.append({"role": "tool", "tool_call_id": call.id, "content": str(out)})
    return "STEP_RESULT: FAILED - tool iteration limit reached", log
