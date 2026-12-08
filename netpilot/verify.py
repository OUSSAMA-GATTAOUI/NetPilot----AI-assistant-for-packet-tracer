import re
from . import tools, agent, control, config, layout

def _tests(sheet):
    t = [(x.source, x.target_ip) for x in sheet.tests]
    if t: return t
    model = {d.name: d.model for d in sheet.devices}
    ends = [(a.device, a.ip) for a in sheet.addressing if layout.kind(model.get(a.device, "")) == "end"]
    return [(ends[0][0], ip) for _, ip in ends[1:7]] if len(ends) > 1 else []

def _ping(src, ip):
    """Ping from the PC's own Command Prompt window (twice: the first ping often loses a packet to ARP)."""
    out = tools.device_commands.invoke({"device": src, "commands": [f"ping {ip}", f"ping {ip}"], "hold_seconds": 3, "screenshot_caption": f"ping {src} -> {ip}"})
    if out.startswith("ERROR"): control.current.emit("say", f"Ping window problem: {out[:220]}"); return False, out
    m = re.findall(r"Received\s*=\s*(\d)", out)
    return ((int(m[-1]) >= 3) if m else ("reply from" in out.lower() and "timed out" not in out.lower())), out

def run(sheet):
    c = control.current; tests = _tests(sheet)
    if not tests: c.emit("say", "No connectivity tests to run."); return []
    res = {}
    def test(items):
        for src, ip in items:
            c.checkpoint(); c.emit("say", f"Ping {src} -> {ip}")
            ok, out = _ping(src, ip); res[(src, ip)] = (ok, out)
    test(tests)
    for attempt in range(config.MAX_RETRIES):
        bad = [(k, v[1]) for k, v in res.items() if not v[0]]
        if not bad: break
        c.emit("say", f"{len(bad)} test(s) failed. Diagnosing and repairing (attempt {attempt + 1})...")
        task = ("Connectivity tests failed:\n" + "\n".join(f"- {s} -> {i}: {o[-300:]}" for (s, i), o in bad) +
                f"\n\nDATA SHEET:\n{sheet.model_dump_json()[:6000]}\nUse device_commands with show ip interface brief / show ip route / show running-config on the relevant devices, "
                "find the root cause, fix it (run_builder_js or device_commands), then end with STEP_RESULT line.")
        try: agent.run_agent(task, repair=True, role="planner" if attempt == config.MAX_RETRIES - 1 else "agent")
        except config.OfflineBlocked: c.emit("say", "Offline mode: automatic repair needs the AI, skipped."); break
        test([k for k, _ in bad])
    rows = [["Test", "Result"]] + [[f"{s} -> {i}", "PASS" if ok else "FAIL"] for (s, i), (ok, _) in res.items()]
    c.emit("table", "Ping results", rows)
    return rows


def evidence(sheet):
    """Screenshots the TP usually asks for (and the screen text, for the checklist): interfaces, routes, VLANs, trunks, one traceroute."""
    c = control.current; model = {d.name: d.model for d in sheet.devices}; outs = {}
    def show(dev, cmd, cap):
        c.checkpoint()
        outs[(dev, cmd)] = tools.device_commands.invoke({"device": dev, "commands": ["enable", cmd], "hold_seconds": 1, "screenshot_caption": cap})
    for r in [d.name for d in sheet.devices if layout.kind(d.model) == "router" or layout.is_l3(d.model)]:
        c.emit("say", f"Capturing interfaces and routing table of {r}...")
        show(r, "show ip interface brief", f"show ip interface brief on {r}"); show(r, "show ip route", f"show ip route on {r}")
    for sw in [d.name for d in sheet.devices if layout.kind(d.model) == "switch"]:
        if any(v.device == sw for v in sheet.vlans):
            c.emit("say", f"Capturing VLANs and trunks of {sw}...")
            show(sw, "show vlan brief", f"show vlan brief on {sw}")
            if any(p.device == sw and p.mode == "trunk" for p in sheet.ports): show(sw, "show interfaces trunk", f"show interfaces trunk on {sw}")
    ends = [a for a in sheet.addressing if layout.kind(model.get(a.device, "")) == "end"]
    if len(ends) >= 2:
        c.checkpoint(); src, dst = ends[0].device, ends[-1].ip; c.emit("say", f"Capturing tracert {src} -> {dst}...")
        tools.device_commands.invoke({"device": src, "commands": [f"tracert {dst}"], "hold_seconds": 1, "screenshot_caption": f"tracert {src} -> {dst}"})
    return outs
