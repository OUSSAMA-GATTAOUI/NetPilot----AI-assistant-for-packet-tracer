import json
from . import templates
from .layout import kind
q = json.dumps
WS = "ipc.appWindow().getActiveWorkspace().getLogicalWorkspace()"

def _step(title, js): return {"title": title, "goal": title, "check": "", "mode": "script", "js": js}

def _module_js(dev, slot, model):
    first = f"Serial0/{slot.split('/')[-1]}/0"
    return ("(function(){var d=ipc.network().getDevice(" + q(dev) + ");try{if(d.getPort(" + q(first) + ")){return;}}catch(e){}"
            "try{d.setPower(false);}catch(e){}var ok=false,errs=[];"
            "var t=[function(){addModule(" + q(dev) + "," + q(slot) + "," + q(model) + ");},function(){addModule(" + q(dev) + "," + q(int(slot.split('/')[-1])) + "," + q(model) + ");}];"
            "for(var i=0;i<t.length&&!ok;i++){try{t[i]();ok=true;}catch(e){errs.push(''+e);}}"
            "try{d.setPower(true);}catch(e){}if(!ok)throw new Error('MODULE FAILED '+errs.join(' | '));})();")

def device_steps(d, pos):
    x, y = pos.get(d.name, (200, 200))
    S = [_step(f"Place {d.name} ({d.model})", f"addDevice({q(d.name)},{q(d.model)},{x},{y});")]
    for i, m in enumerate(d.modules): S.append(_step(f"Add {m} module to {d.name}", _module_js(d.name, f"0/{i}", m)))
    return S

def link_step(l):
    return _step(f"Connect {l.a} {l.a_port} to {l.b} {l.b_port} ({l.cable})", f"addLink({q(l.a)},{q(l.a_port)},{q(l.b)},{q(l.b_port)},{q(l.cable)});")

def ip_step(a):
    dhcp = a.ip.lower() == "dhcp"
    return _step(f"Set IP on {a.device}", f"configurePcIp({q(a.device)},{str(dhcp).lower()},{q('' if dhcp else a.ip)},{q('' if dhcp else a.mask)},{q(a.gateway or '')});")

def ios_step(name, cmds): return _step(f"Configure {name}", f"configureIosDevice({q(name)},{q(chr(10).join(cmds))});")
def remove_step(name): return _step(f"Remove {name}", f"{WS}.removeDevice({q(name)});")
def unlink_step(l): return _step(f"Remove cable {l.a} {l.a_port} - {l.b} {l.b_port}", f"{WS}.deleteLink({q(l.a)},{q(l.a_port)});")

def build(sheet, pos):
    S = []
    for d in sheet.devices: S += device_steps(d, pos)
    for l in sheet.links: S.append(link_step(l))
    model = {d.name: d.model for d in sheet.devices}
    for a in sheet.addressing:
        if kind(model.get(a.device, "")) == "end": S.append(ip_step(a))
    for d in sheet.devices:
        cmds = templates.ios_commands(sheet, d.name)
        if cmds: S.append(ios_step(d.name, cmds))
    return S
