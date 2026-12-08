"""Final checklist: compares what the devices SHOW (screen text of show commands) with what the data sheet says. PASS or CHECK (look at the screenshot)."""
import re
from . import recipes
from .layout import kind

def run(sheet, ping_rows, outs):
    """outs: {(device, command): text read from the screen}. Returns rows [[requirement, result], ...]."""
    rows = [["Requirement", "Result"]]; model = {d.name: d.model for d in sheet.devices}
    def add(label, ok): rows.append([label, "PASS" if ok else "CHECK (see screenshot)"])
    def text(dev, cmd): return next((t for (d, c), t in outs.items() if d == dev and c == cmd), None)
    for a in sheet.addressing:
        if kind(model.get(a.device, "")) != "end" and a.ip.lower() != "dhcp":
            t = text(a.device, "show ip interface brief")
            if t is not None: add(f"{a.device} {recipes.short(a.interface)} has {a.ip}", a.ip in t)
    for v in sheet.vlans:
        t = text(v.device, "show vlan brief")
        if t is not None: add(f"{v.device}: VLAN {v.id} {v.name}", str(v.id) in t and (not v.name or v.name.lower() in t.lower()))
    for p in sheet.ports:
        if p.mode == "access":
            t = text(p.device, "show vlan brief")
            if t is not None: add(f"{p.device} {recipes.short(p.interface)} in VLAN {p.vlan}", recipes.short(p.interface).lower() in t.lower())
        else:
            t = text(p.device, "show interfaces trunk")
            if t is not None: add(f"{p.device} {recipes.short(p.interface)} is a trunk", recipes.short(p.interface).lower() in t.lower() and "trunking" in t.lower())
    for r in sheet.routes:
        t = text(r.device, "show ip route")
        if t is not None: add(f"{r.device} route to {r.network}", r.network in t)
    for u in sheet.recipes:
        c = recipes.check_of(u)
        if c: rows.append([f"{u.device}: {u.recipe} ({c[0]})", "see screenshot"])
    for pr in (ping_rows or [])[1:]: rows.append([f"ping {pr[0]}", pr[1]])
    return rows
