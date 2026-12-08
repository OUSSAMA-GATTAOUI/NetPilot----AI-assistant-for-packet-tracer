"""Checks a data sheet BEFORE building: catches wrong gateways, duplicate IPs, missing VLANs, missing routes... Returns [(severity, message)]."""
import ipaddress
from . import recipes
from .layout import kind, is_l3

def _net(a):
    try: return ipaddress.ip_interface(f"{a.ip}/{a.mask}").network
    except ValueError: return None

def check(s):
    I = []; E = lambda m: I.append(("error", m)); W = lambda m: I.append(("warning", m))
    names = [d.name for d in s.devices]; model = {d.name: d.model for d in s.devices}
    for n in {n for n in names if names.count(n) > 1}: E(f"device name used twice: {n}")
    linked = set()
    for l in s.links:
        for n in (l.a, l.b):
            if n not in model: E(f"link uses unknown device {n}")
            linked.add(n)
    for n in names:
        if n not in linked and len(names) > 1: W(f"{n} has no cable")
    ips = {}; own = {}
    for a in s.addressing:
        if a.ip.lower() == "dhcp": continue
        n = _net(a)
        if n is None: E(f"bad IP/mask for {a.device} {a.interface}: {a.ip} {a.mask}"); continue
        key = a.ip
        if key in ips and ips[key] != a.device: E(f"IP {a.ip} used by {ips[key]} and {a.device}")
        ips[key] = a.device
        if kind(model.get(a.device, "")) != "end":
            for other in own.setdefault(a.device, []):
                if n.overlaps(other): E(f"{a.device}: overlapping subnets {n} / {other}")
            own[a.device].append(n)
    routers_ip = {a.ip for a in s.addressing if kind(model.get(a.device, "")) != "end"}
    for a in s.addressing:
        if kind(model.get(a.device, "")) == "end":
            n = _net(a)
            if a.gateway:
                try:
                    if n and ipaddress.ip_address(a.gateway) not in n: E(f"{a.device}: gateway {a.gateway} is not in {n}")
                    elif a.gateway not in routers_ip: W(f"{a.device}: gateway {a.gateway} is not an address of any router/L3 interface")
                except ValueError: E(f"{a.device}: bad gateway {a.gateway}")
            elif len({x.device for x in s.addressing if kind(model.get(x.device, "")) == "router"}) and a.ip.lower() != "dhcp": W(f"{a.device}: no gateway")
    for d in s.devices:
        if kind(d.model) == "end" and not any(a.device == d.name for a in s.addressing): W(f"{d.name} has no IP address")
    vl = {}
    for v in s.vlans: vl.setdefault(v.device, set()).add(v.id)
    for p in s.ports:
        if p.mode == "access" and p.vlan and p.vlan not in vl.get(p.device, set()): E(f"{p.device} {p.interface}: VLAN {p.vlan} is not created on {p.device}")
    tr = {(p.device, p.interface) for p in s.ports if p.mode == "trunk"}
    for l in s.links:
        if kind(model.get(l.a, "")) == "switch" and kind(model.get(l.b, "")) == "switch":
            if (l.a, l.a_port) not in tr or (l.b, l.b_port) not in tr: W(f"link {l.a}-{l.b} between switches is not a trunk on both sides")
            for v in vl.get(l.a, set()) ^ vl.get(l.b, set()): W(f"VLAN {v} exists on only one of {l.a}/{l.b}: it will not cross the trunk")
    for a in s.addressing:
        if "." in a.interface and kind(model.get(a.device, "")) != "end":
            vid = a.interface.rsplit(".", 1)[1]
            if not any(str(v.id) == vid for v in s.vlans): W(f"{a.device} {a.interface}: no VLAN {vid} defined on any switch")
    for r in s.routes:
        try:
            nh = ipaddress.ip_address(r.next_hop)
            if not any(nh in n for n in own.get(r.device, [])): E(f"{r.device}: next hop {r.next_hop} is not on a connected network")
        except ValueError: E(f"{r.device}: bad next hop '{r.next_hop}'")
    lans = {_net(a) for a in s.addressing if kind(model.get(a.device, "")) == "end" and _net(a)}
    routers = [d for d in own if kind(model.get(d, "")) != "end"]
    if len(routers) > 1 and not s.routes and not s.dynamic and s.routing_mode != "static_full":
        W("several routers but no routing (no static route, no dynamic protocol)")
    for l in s.links:
        if l.cable == "serial" and not l.dce: W(f"serial link {l.a}-{l.b} has no DCE end")
    for u in s.recipes:
        for m in recipes.validate(u): E(m)
        if u.device not in model: E(f"recipe {u.recipe}: unknown device {u.device}")
    for t in s.tests:
        if t.source not in model: E(f"test source {t.source} does not exist")
        if t.target_ip not in ips: W(f"test target {t.target_ip} is not an address in the sheet")
    return I

def format(issues):
    if not issues: return "Checker: no problem found."
    e = [m for s, m in issues if s == "error"]; w = [m for s, m in issues if s == "warning"]
    return "Checker: " + f"{len(e)} error(s), {len(w)} warning(s)\n" + "\n".join(f"  ERROR: {m}" for m in e) + ("\n" if e and w else "") + "\n".join(f"  warning: {m}" for m in w)
