"""Rules first, AI only if needed. Understands common short messages WITHOUT any external AI,
and manages the library of saved labs (workspace/labs/*.json)."""
import re, copy, ipaddress
from . import control, datasheet, templates, tools, executor
from .config import WORKSPACE
from .layout import kind

IP = r"\d+\.\d+\.\d+\.\d+"
PING1 = re.compile(rf"\bping\s+(?P<dst>[\w.]+)\s+(?:from|de|depuis)\s+(?P<src>\w+)", re.I)
PING2 = re.compile(rf"\bping\s+(?P<src>\w+)\s+(?:to|vers|->|and)\s+(?P<dst>[\w.]+)", re.I)
SHOW = re.compile(r"\b(?:show|affiche\w*)\s+(?P<cmd>.+?)\s+(?:on|of|sur|de)\s+(?P<dev>\w+)\s*$", re.I)
TRACE = re.compile(r"\b(?:tracert|traceroute)\s+(?P<dst>[\w.]+)\s+(?:from|de|depuis)\s+(?P<src>\w+)", re.I)
REMOVE = re.compile(r"^\s*(?:remove|delete|supprime\w*|enl[eè]ve)\s+(?:the\s+|le\s+|la\s+)?(?P<dev>\w+)\s*$", re.I)
SETIP = re.compile(rf"\b(?:change|set|modifie\w*|met\w*)\s+(?:the\s+|l')?(?:ip|adresse)\s*(?:address\s*)?(?:of|de|d')?\s*(?P<dev>\w+)\s+(?:to|en|=|:)\s*(?P<ip>{IP})", re.I)
ADDPC = re.compile(rf"\badd\s+(?:a\s+|one\s+)?(?P<name>(?:pc|laptop)\s*\d*)\s+(?:with\s+)?(?:the\s+)?ip\s*(?P<ip>{IP})(?:.*?\b(?:on|to)\s+(?P<sw>\w+))?", re.I)
SAVE = re.compile(r"^\s*save\b", re.I)
LABS = re.compile(r"^\s*(?:list|show)\s+labs?\s*$", re.I)
LISTREC = re.compile(r"^\s*(?:list|show)\s+recipes?\s*$", re.I)
RECIPE = re.compile(r"^\s*recipe\s+(?P<name>\w+)\s*$", re.I)
DRY = re.compile(r"^\s*(?:dry[ -]?run|show commands|commands?)\s*$", re.I)
DIAG = re.compile(r"^\s*(?:diagnose|diagnostic|check the network)\s*$", re.I)
REPAIR = re.compile(r"^\s*(?:repair|reconfigure|re-?send)\s+(?P<dev>\w+)\s*$", re.I)
LOAD = re.compile(r"^\s*load\s+lab\s+(?P<name>.+?)\s*$", re.I)

def _say(t): control.current.emit("say", t)
def _find(sheet, name):
    return {d.name.lower(): d.name for d in sheet.devices}.get((name or "").lower())
def _ip_of(sheet, name):
    return next((a.ip for a in sheet.addressing if a.device == name and a.ip and a.ip.lower() != "dhcp"), None)
def _target(sheet, tok):
    if re.fullmatch(IP, tok): return tok
    n = _find(sheet, tok); return _ip_of(sheet, n) if n else None
def _pos(sess): return {k: tuple(v) for k, v in sess["layout"].items()}

def _ping(sheet, src_tok, dst_tok):
    src, ip = _find(sheet, src_tok), _target(sheet, dst_tok)
    if not src or not ip or kind(next(d.model for d in sheet.devices if d.name == src)) != "end": return False
    _say(f"Pinging {ip} from {src}...")
    out = tools.device_commands.invoke({"device": src, "commands": [f"ping {ip}", f"ping {ip}"], "hold_seconds": 2, "screenshot_caption": f"ping {src} -> {ip}"})
    n = re.findall(r"Received\s*=\s*(\d)", out)
    _say(f"{src} -> {ip}: " + (("PASS" if int(n[-1]) >= 3 else "FAIL") + f" ({n[-1]}/4 replies)" if n else "could not read the result. " + out[-200:]))
    return True

def _show(sheet, cmd, dev_tok):
    dev = _find(sheet, dev_tok)
    if not dev or kind(next(d.model for d in sheet.devices if d.name == dev)) == "end": return False
    out = tools.device_commands.invoke({"device": dev, "commands": ["enable", f"show {cmd}"], "hold_seconds": 1, "screenshot_caption": f"show {cmd} on {dev}"})
    _say(out[-1800:]); return True

def _trace(sheet, src_tok, dst_tok):
    src, ip = _find(sheet, src_tok), _target(sheet, dst_tok)
    if not src or not ip: return False
    is_pc = kind(next(d.model for d in sheet.devices if d.name == src)) == "end"
    out = tools.device_commands.invoke({"device": src, "commands": [f"{'tracert' if is_pc else 'traceroute'} {ip}"], "hold_seconds": 1, "screenshot_caption": f"trace {src} -> {ip}"})
    _say(out[-1500:]); return True

def _drop(new, dev):
    new.devices = [d for d in new.devices if d.name != dev]; new.links = [l for l in new.links if dev not in (l.a, l.b)]
    for f in ("addressing", "routes", "dynamic", "vlans", "ports", "dhcp"):
        setattr(new, f, [x for x in getattr(new, f) if x.device != dev])
    new.tests = [t for t in new.tests if t.source != dev]

def _remove(sess, tok):
    sheet = datasheet.Sheet(**sess["sheet"]); dev = _find(sheet, tok)
    if not dev: return False
    new = copy.deepcopy(sheet); _drop(new, dev); w = templates.normalize(new)
    executor.run_edit(sheet, new, _pos(sess), "edit", w); return True

def _setip(sess, tok, ip):
    sheet = datasheet.Sheet(**sess["sheet"]); dev = _find(sheet, tok)
    if not dev or kind(next(d.model for d in sheet.devices if d.name == dev)) != "end": return False
    new = copy.deepcopy(sheet)
    for a in new.addressing:
        if a.device == dev: a.ip = ip
    executor.run_edit(sheet, new, _pos(sess), "edit", []); return True

def _addpc(sess, name, ip, sw_tok):
    from . import chat
    sheet = datasheet.Sheet(**sess["sheet"]); new = copy.deepcopy(sheet); model = {d.name: d.model for d in sheet.devices}
    name = re.sub(r"\s+", "", name or ""); laptop = name.lower().startswith("laptop")
    if name.lower() in ("pc", "laptop"): name = ""
    if not name:
        i = 1
        while _find(sheet, f"PC{i}"): i += 1
        name = f"PC{i}"
    elif _find(sheet, name): _say(f"{name} already exists."); return True
    sw = _find(sheet, sw_tok) if sw_tok else None; mask, gw = "255.255.255.0", ""
    for a in sheet.addressing:
        try: n = ipaddress.ip_interface(f"{a.ip}/{a.mask}").network
        except ValueError: continue
        if ipaddress.ip_address(ip) in n:
            mask = a.mask
            if kind(model.get(a.device, "")) == "end":
                gw = gw or a.gateway
                if not sw: sw = next((l.b if l.a == a.device else l.a for l in sheet.links if a.device in (l.a, l.b)), None)
            elif not gw: gw = a.ip
    if not sw or kind(model.get(sw, "")) != "switch":
        sw = next((d.name for d in sheet.devices if kind(d.model) == "switch"), None)
    if not sw: _say("There is no switch to connect it to. Say for example: add PC7 with ip 192.168.1.9 on SW1."); return True
    used = {p for l in sheet.links for dv, p in ((l.a, l.a_port), (l.b, l.b_port)) if dv == sw}
    port = next((p for p in templates.ports_for(model[sw]) if p.startswith("FastEthernet") and p not in used), None)
    if not port: _say(f"No free port left on {sw}."); return True
    new.devices.append(datasheet.Dev(name=name, model="Laptop-PT" if laptop else "PC-PT"))
    new.links.append(datasheet.Lnk(a=name, a_port="FastEthernet0", b=sw, b_port=port, cable="straight"))
    new.addressing.append(datasheet.Addr(device=name, ip=ip, mask=mask, gateway=gw))
    executor.run_edit(sheet, new, chat._place(new, sess["layout"]), "edit", []); return True

def labs():
    d = WORKSPACE / "labs"; return sorted(p.stem for p in d.glob("*.json")) if d.exists() else []

def try_handle(text, sess):
    """True if the message was fully handled by rules (no AI)."""
    t = text.strip()
    if LABS.match(t): _say("Saved labs: " + (", ".join(labs()) or "none yet. A lab is saved automatically after each successful build.")); return True
    m = LOAD.match(t)
    if m:
        p = WORKSPACE / "labs" / f"{m.group('name')}.json"
        if not p.exists(): _say(f"No saved lab named '{m.group('name')}'. Saved labs: {', '.join(labs()) or 'none'}"); return True
        executor.run(f"load lab {m.group('name')}", p.read_text(encoding="utf-8")); return True
    from . import recipes
    if LISTREC.match(t):
        cats = {}
        for r in recipes.DB: cats.setdefault(r["category"], []).append(r["name"])
        _say("Recipe library (" + str(len(recipes.DB)) + "):\n" + "\n".join(f"{k}: {', '.join(v)}" for k, v in cats.items()) + "\nSay 'recipe NAME' for details."); return True
    m = RECIPE.match(t)
    if m:
        d = recipes.describe(m.group("name").lower()) or ("No recipe with that name. Closest by keyword: " + (", ".join(recipes.suggest(m.group("name"))) or "none")); _say(d); return True
    if SAVE.match(t):
        from . import pt_bridge
        try: pt_bridge.save("TP_NetPilot"); _say("Save requested in Packet Tracer (file name TP_NetPilot).")
        except Exception as e: _say(f"Could not save: {e}")
        return True
    if not sess: return False
    sheet = datasheet.Sheet(**sess["sheet"])
    from . import dryrun, verify, checklist, scripts, pt_bridge
    if DRY.match(t): _say(dryrun.commands_text(sheet)); return True
    if DIAG.match(t):
        _say("Diagnosing: pings, then the show commands of every device..."); rows = verify.run(sheet); outs = verify.evidence(sheet)
        cl = checklist.run(sheet, rows, outs); control.current.emit("table", "Diagnosis", cl)
        bad = [r[0] for r in cl[1:] if not r[1].startswith(("PASS", "see"))]
        _say("Everything matches the data sheet." if not bad else "To look at (see the screenshots):\n- " + "\n- ".join(bad[:12]) + "\nTo send a device's configuration again, say: repair R1"); return True
    m = REPAIR.match(t)
    if m and _find(sheet, m.group("dev")):
        dev = _find(sheet, m.group("dev")); cmds = templates.ios_commands(sheet, dev)
        if not cmds: _say(f"{dev} has no configuration to send."); return True
        err = pt_bridge.run_js(scripts.ios_step(dev, cmds)["js"]); _say(f"{dev}: configuration sent again." if not err else f"{dev}: Packet Tracer reported: {err}"); return True
    for rx, fn in ((PING1, lambda m: _ping(sheet, m["src"], m["dst"])), (PING2, lambda m: _ping(sheet, m["src"], m["dst"])),
                   (TRACE, lambda m: _trace(sheet, m["src"], m["dst"])), (SHOW, lambda m: _show(sheet, m["cmd"], m["dev"])),
                   (REMOVE, lambda m: _remove(sess, m["dev"])), (SETIP, lambda m: _setip(sess, m["dev"], m["ip"])),
                   (ADDPC, lambda m: _addpc(sess, m["name"], m["ip"], m["sw"]))):
        m = rx.search(t)
        if m and fn(m): return True
    return False
