"""Understands short chat messages (modify / undo / action / question) and routes them. Keeps the current lab in session.json."""
import re
from pydantic import BaseModel
from langchain_core.messages import SystemMessage, HumanMessage
from . import config, control, executor, session, datasheet, templates, layout, agent, usage, offline

class Intent(BaseModel):
    kind: str
    instruction: str = ""

UNDO = re.compile(r"\b(undo|revert|roll ?back|go back|annul\w*|reviens|cancel (that|it|the last)|(don'?t|do not|never) do that|remove what you (just )?did|pas [cç]a)\b", re.I)
RESUME = re.compile(r"^\s*(resume|continue|go on|reprends?|continue le plan)\b", re.I)
BUILD = re.compile(r"\b(build|create|make|configure|set ?up|construct|design|lab|topology|network|routers?|switch(es)?|pcs?)\b", re.I)
ACTION = re.compile(r"\b(ping|traceroute|tracert|show|open|save|cli|console|prompt|test)\b", re.I)

CLASSIFY = """Classify the user's chat message for NetPilot, which already built the network described below in Packet Tracer.
kind: new_lab = a completely different lab/network that replaces the current one. modify = change something in the CURRENT network (add/remove/replace a device or model,
change cables, serial/DCE side, IPs, routes, VLANs, rename, 'use router X instead', 'put it on the other port', 'don't use that'). action = do or look at something in Packet Tracer
without changing the design (ping, traceroute, show routing table, open CLI, save, check). question = general explanation. resume = continue an interrupted plan.
instruction: rewrite the message as a clear self-contained English instruction, resolving words like 'it', 'that', 'the other one' using the network."""

def _summary(sess):
    s = datasheet.Sheet(**sess["sheet"])
    return "Devices: " + ", ".join(f"{d.name}[{d.model}]" for d in s.devices) + ". Links: " + "; ".join(f"{l.a} {l.a_port}-{l.b} {l.b_port}({l.cable})" for l in s.links)

def classify(text, sess):
    if sess and session.previous() and UNDO.search(text): return Intent(kind="undo")
    if RESUME.search(text): return Intent(kind="resume")
    if not sess:
        return Intent(kind="action" if ACTION.search(text) and not BUILD.search(text) else "new_lab" if BUILD.search(text) else "question", instruction=text)
    msgs = [SystemMessage(CLASSIFY), HumanMessage(f"NETWORK: {_summary(sess)}\n\nMESSAGE: {text}")]
    return config.with_fallback("agent", lambda p, m: config.llm_for(p, m).with_structured_output(Intent, method="function_calling").invoke(msgs), why="understand your message")

def _place(new, pos):
    pos = {k: tuple(v) for k, v in pos.items() if k in {d.name for d in new.devices}}
    for n, (x, y) in layout.compute(new.devices, new.links).items():
        if n not in pos:
            while any(abs(x - px) < 90 and abs(y - py) < 70 for px, py in pos.values()): x += 100
            pos[n] = (x, y)
    return pos

def modify(instruction, sess):
    c = control.current
    if not sess: c.emit("say", "There is no network yet. Describe the lab or attach the TP first."); return
    old = datasheet.Sheet(**sess["sheet"]); c.emit("say", "Working out the change...")
    new = datasheet.revise(old, instruction); new.is_task = True
    warns = templates.normalize(new)
    executor.run_edit(old, new, _place(new, sess["layout"]), "edit", warns)

def undo(sess):
    c = control.current; prev = session.previous()
    if not (sess and prev): c.emit("say", "Nothing to undo."); return
    c.emit("say", "Reverting the last change...")
    old, new = datasheet.Sheet(**sess["sheet"]), datasheet.Sheet(**prev)
    executor.run_edit(old, new, _place(new, sess["layout"]), "undo", [])

def act(text, sess):
    c = control.current
    ctx = (f"DATA SHEET:\n{datasheet.Sheet(**sess['sheet']).model_dump_json(exclude={'questions'})[:6000]}" if sess else
           "NetPilot has not built anything in this session: inspect Packet Tracer with screen_text first.")
    ans, _ = agent.run_agent(f"{ctx}\n\nThe user sent this short chat message. Do what it asks in Packet Tracer with the tools, then reply to the user in 1-3 sentences "
                             f"(include the real output you read), then end with 'STEP_RESULT: SUCCESS - done' or 'STEP_RESULT: FAILED - reason'.\nMESSAGE: {text}")
    c.emit("say", ans.split("STEP_RESULT:")[0].strip() or "Done.")

def answer(text, sess):
    ctx = _summary(sess) if sess else "no network built yet"
    msgs = [SystemMessage(f"You are NetPilot, a friendly Cisco networking assistant inside an app that controls Packet Tracer. Answer briefly. Current network: {ctx}"), HumanMessage(text)]
    r = config.with_fallback("agent", lambda p, m: config.llm_for(p, m).invoke(msgs), why="answer your question").content
    control.current.emit("say", r if isinstance(r, str) else "".join(b.get("text", "") for b in r))

OFFLINE_HELP = ("Offline mode is on and this message needs an external AI. Without AI I understand: 'ping PC1 from PC2', 'show ip route on R1', "
                "'tracert 192.168.3.2 from PC1', 'remove PC3', 'change ip of PC1 to 192.168.1.50', 'add PC7 with ip 192.168.1.9 on SW1', 'undo', 'save', "
                "'list labs', 'load lab NAME', or attach a saved .json data sheet. Untick offline mode to use the AI.")

def handle(text, doc="", images=()):
    usage.reset(); blocked = False
    try: _handle(text, doc, images)
    except config.OfflineBlocked: blocked = True; control.current.emit("say", OFFLINE_HELP)
    finally: control.current.emit("ai_summary", "AI usage: none (offline mode blocked this request, nothing was sent to an AI)." if blocked else usage.summary())

def _handle(text, doc="", images=()):
    if doc or images: return executor.run(text, doc, images)
    sess = session.load()
    if re.match(r"^\s*(use the ai|re-?read .*ai|read it again with the ai)", text, re.I): return executor.reread_with_ai()
    if sess and session.previous() and UNDO.search(text): return undo(sess)
    if offline.try_handle(text, sess): return
    it = classify(text, sess); k = it.kind; ins = it.instruction or text
    if k == "undo": return undo(sess)
    if k == "resume": return executor.resume()
    if k == "new_lab": return executor.run(ins)
    if k == "modify": return modify(ins, sess)
    if k == "action": return act(ins, sess)
    return answer(ins, sess)
