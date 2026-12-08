"""Edit engine: turns the difference between two data sheets into the minimum Packet Tracer steps (used by 'modify' and 'undo')."""
from . import scripts, templates
from .layout import kind

def _lk(l): return frozenset([(l.a, l.a_port), (l.b, l.b_port)])

def clear_steps(old):
    return [scripts.remove_step(d.name) for d in old.devices]

def _removals(old, new, name, cmds):
    rm = []
    nr = {(r.network, r.mask, r.next_hop) for r in new.routes if r.device == name}
    rm += [f"no ip route {r.network} {r.mask} {r.next_hop}" for r in old.routes if r.device == name and (r.network, r.mask, r.next_hop) not in nr]
    ni = {a.interface for a in new.addressing if a.device == name}
    for a in old.addressing:
        if a.device == name and a.interface and a.interface not in ni and "." not in a.interface and not a.interface.lower().startswith("vlan"):
            rm += [f"interface {a.interface}", "no ip address", "shutdown", "exit"]
    from . import recipes
    nk = {(u.recipe, tuple((k.name, k.value) for k in u.params)) for u in new.recipes if u.device == name}
    for u in old.recipes:
        if u.device == name and (u.recipe, tuple((k.name, k.value) for k in u.params)) not in nk: rm += recipes.undo_commands(u)
    od = {(l.dce, l.a_port if l.dce == l.a else l.b_port) for l in old.links if l.cable == "serial" and l.dce}
    nd_ = {(l.dce, l.a_port if l.dce == l.a else l.b_port) for l in new.links if l.cable == "serial" and l.dce}
    rm += [x for dv, pt in od - nd_ if dv == name for x in (f"interface {pt}", "no clock rate", "exit")]
    nd = {d.protocol.lower() + d.process for d in new.dynamic if d.device == name}
    for d in old.dynamic:
        if d.device == name and d.protocol.lower() + d.process not in nd:
            rm.append(f"no router {d.protocol.lower()}" + (f" {d.process}" if d.protocol.lower() in ("ospf", "eigrp") else ""))
    return cmds[:2] + rm + cmds[2:]

def diff_steps(old, new, pos):
    S = []; om = {d.name: d for d in old.devices}; nm = {d.name: d for d in new.devices}
    replaced = sorted(n for n in nm if n in om and om[n].model != nm[n].model)
    removed = [n for n in om if n not in nm] + replaced; gone = set(removed)
    added = [n for n in nm if n not in om] + replaced
    ol = {_lk(l): l for l in old.links}; nl = {_lk(l): l for l in new.links}
    def dce_changed(k): return k in ol and k in nl and nl[k].cable == "serial" and ol[k].dce != nl[k].dce
    for k, l in ol.items():
        if (k not in nl or dce_changed(k)) and l.a not in gone and l.b not in gone: S.append(scripts.unlink_step(l))
    for n in removed: S.append(scripts.remove_step(n))
    for n in added: S += scripts.device_steps(nm[n], pos)
    for k, l in nl.items():
        if k not in ol or dce_changed(k) or l.a in added or l.b in added: S.append(scripts.link_step(l))
    model = {d.name: d.model for d in new.devices}
    oa = {(a.device, a.interface): (a.ip, a.mask, a.gateway) for a in old.addressing}
    for a in new.addressing:
        if kind(model.get(a.device, "")) == "end" and (a.device in added or oa.get((a.device, a.interface)) != (a.ip, a.mask, a.gateway)):
            S.append(scripts.ip_step(a))
    for d in new.devices:
        cmds = templates.ios_commands(new, d.name)
        if not cmds: continue
        if d.name in added or d.name not in om: S.append(scripts.ios_step(d.name, cmds)); continue
        if templates.ios_commands(old, d.name) != cmds or any(n in added for l in new.links for n in (l.a, l.b) if d.name in (l.a, l.b)):
            S.append(scripts.ios_step(d.name, _removals(old, new, d.name, cmds)))
    return S
