"""Deterministic IOS / PTBuilder generation from the data sheet. No AI, no API requests."""
import re, ipaddress
from .layout import kind, is_l3
from .datasheet import Route

MODELS = {"PC": "PC-PT", "Laptop": "Laptop-PT", "Server": "Server-PT", "2960": "2960-24TT", "Switch": "2960-24TT", "Router": "2911",
          "3560": "3560-24PS", "2950": "2950-24", "1841": "1841", "2811": "2811"}

SERIAL = ["Serial0/0/0", "Serial0/0/1", "Serial0/1/0", "Serial0/1/1"]
GIGA_ONLY = ("2911", "1941", "2901")

def ports_for(m):
    if m == "2911": return [f"GigabitEthernet0/{i}" for i in range(3)]
    if m in ("1941", "2901"): return [f"GigabitEthernet0/{i}" for i in range(2)]
    if m in ("1841", "2811"): return [f"FastEthernet0/{i}" for i in range(2)] + SERIAL
    if m.startswith(("2960", "3560", "2950")): return [f"FastEthernet0/{i}" for i in range(1, 25)] + ["GigabitEthernet0/1", "GigabitEthernet0/2"]
    if m in ("PC-PT", "Laptop-PT", "Server-PT"): return ["FastEthernet0"]
    return None

def full(p):
    s = (p or "").strip().replace(" ", "")
    m = re.match(r"(?i)^vlan(\d+)$", s)
    if m: return "Vlan" + m.group(1)
    m = re.match(r"(?i)^(gigabitethernet|gigabit|gig|gi|g)(\d.*)$", s)
    if m: return "GigabitEthernet" + m.group(2)
    m = re.match(r"(?i)^(fastethernet|fast|fa|f)(\d.*)$", s)
    if m: return "FastEthernet" + m.group(2)
    m = re.match(r"(?i)^(serial|se|s)(\d.*)$", s)
    if m:
        r = m.group(2)
        return "Serial" + (r if r.count("/") >= 2 else "0/0/" + r.split("/")[-1] if r.count("/") == 1 and False else r)
    return s

def normalize(sheet):
    """Fix model names, port names, duplicate ports, cable types, serial DCE/modules and static-route next hops. Returns the corrections."""
    W = []
    for d in sheet.devices: d.model = MODELS.get(d.model, d.model)
    seen = {}
    for l in sheet.links: seen.setdefault(l.a, set()).add(full(l.a_port)); seen.setdefault(l.b, set()).add(full(l.b_port))
    for a in sheet.addressing:
        if a.interface: seen.setdefault(a.device, set()).add(full(a.interface))
    for d in sheet.devices:
        if d.model in GIGA_ONLY and any(p.startswith(("FastEthernet", "Serial")) for p in seen.get(d.name, ())):
            W.append(f"{d.name}: {d.model} has no FastEthernet/Serial ports -> 2811"); d.model = "2811"
    mod = {d.name: d.model for d in sheet.devices}; used = set(); rename = {}
    for l in sheet.links:
        for side in "ab":
            dev, port = getattr(l, side), full(getattr(l, side + "_port")); valid = ports_for(mod.get(dev, ""))
            if valid is not None and (port not in valid or (dev, port) in used):
                new = next((p for p in valid if (dev, p) not in used and (p.startswith("Serial") == port.startswith("Serial"))), None)
                if new: W.append(f"{dev} {port} -> {new}"); rename[(dev, port)] = new; port = new
            used.add((dev, port)); setattr(l, side + "_port", port)
        ka, kb = kind(mod.get(l.a, "")), kind(mod.get(l.b, ""))
        if l.a_port.startswith("Serial") or l.b_port.startswith("Serial"):
            if l.cable != "serial": W.append(f"cable {l.a}-{l.b}: {l.cable} -> serial")
            l.cable = "serial"
            if not l.dce or l.dce not in (l.a, l.b): l.dce = l.a
            if l.dce == l.b: l.a, l.b, l.a_port, l.b_port = l.b, l.a, l.b_port, l.a_port
        else:
            want = "cross" if (ka == kb or {ka, kb} == {"router", "end"}) else "straight"
            if l.cable != want: W.append(f"cable {l.a}-{l.b}: {l.cable} -> {want}"); l.cable = want
    for a in sheet.addressing:
        i = full(a.interface); a.interface = rename.get((a.device, i), i)
    for p in sheet.ports: p.interface = full(p.interface)
    for d in sheet.devices:
        slots = [int(p.split("/")[1]) for (dv, p) in used if dv == d.name and p.startswith("Serial")]
        if slots and not d.modules: d.modules = ["WIC-2T"] * (max(slots) + 1); W.append(f"{d.name}: serial module(s) {d.modules}")
    return W + fix_routes(sheet)

def fix_routes(sheet):
    """Correct static-route next hops (neighbour address on the shared link) and, for routing_mode=static_full, add every missing LAN route."""
    W = []; ip = ipaddress
    R = [d.name for d in sheet.devices if kind(d.model) == "router" or is_l3(d.model)]
    own = {r: {} for r in R}; end_nets = set(); model = {d.name: d.model for d in sheet.devices}
    for a in sheet.addressing:
        try: n = ip.ip_interface(f"{a.ip}/{a.mask}").network
        except ValueError: continue
        if a.device in own: own[a.device][n] = a.ip
        elif kind(model.get(a.device, "")) == "end": end_nets.add(n)
    def hop(src, dst):
        seen, q = {src}, [(src, None)]
        while q:
            r, first = q.pop(0)
            if r != src and dst in own[r]: return first
            for net, _ in own[r].items():
                for o in R:
                    if o not in seen and net in own[o]: seen.add(o); q.append((o, first or str(own[o][net])))
        return None
    for r in sheet.routes:
        if r.device not in own: continue
        try: dst = ip.ip_network(f"{r.network}/{r.mask}", strict=False); nh = ip.ip_address(r.next_hop)
        except ValueError: continue
        if not any(nh in n for n in own[r.device]):
            h = hop(r.device, dst)
            if h: W.append(f"{r.device} route {r.network}: next hop {r.next_hop} -> {h}"); r.next_hop = h
    if sheet.routing_mode == "static_full":
        have = {(r.device, str(ip.ip_network(f"{r.network}/{r.mask}", strict=False))) for r in sheet.routes if r.device in own}
        targets = end_nets or {n for d in own.values() for n in d}
        for dev in R:
            for n in sorted(targets, key=str):
                if n in own[dev] or (dev, str(n)) in have: continue
                h = hop(dev, n)
                if h: sheet.routes.append(Route(device=dev, network=str(n.network_address), mask=str(n.netmask), next_hop=h)); W.append(f"{dev}: added route {n} via {h}")
    return W

def _classful(n):
    o = str(n.network_address).split("."); f = int(o[0])
    return f"{o[0]}.0.0.0" if f < 128 else f"{o[0]}.{o[1]}.0.0" if f < 192 else f"{o[0]}.{o[1]}.{o[2]}.0"

def _dyn(d):
    nets = [ipaddress.ip_network(n, strict=False) for n in d.networks]; p = d.protocol.lower()
    if p == "ospf": out = [f"router ospf {d.process}"] + [f"network {n.network_address} {n.hostmask} area {d.area}" for n in nets]
    elif p == "rip": out = ["router rip", "version 2", "no auto-summary"] + [f"network {x}" for x in dict.fromkeys(_classful(n) for n in nets)]
    elif p == "eigrp": out = [f"router eigrp {d.process}", "no auto-summary"] + [f"network {n.network_address} {n.hostmask}" for n in nets]
    else: return []
    return out + ["exit"]

def ios_commands(sheet, name):
    m = next((d.model for d in sheet.devices if d.name == name), ""); k = kind(m)
    if k == "end": return []
    c = ["enable", "configure terminal", f"hostname {name}"]; base = len(c)
    if k == "router":
        parents = set()
        dce = {(l.dce, l.a_port if l.dce == l.a else l.b_port) for l in sheet.links if l.cable == "serial" and l.dce}
        for a in sheet.addressing:
            if a.device != name or not a.interface: continue
            if "." in a.interface:
                par, vid = a.interface.rsplit(".", 1)
                if par not in parents: c += [f"interface {par}", "no shutdown", "exit"]; parents.add(par)
                c += [f"interface {a.interface}", f"encapsulation dot1Q {vid}", f"ip address {a.ip} {a.mask}", "exit"]
            else:
                c += [f"interface {a.interface}"] + (["clock rate 64000"] if (name, a.interface) in dce else []) + \
                     ["ip address dhcp" if a.ip.lower() == "dhcp" else f"ip address {a.ip} {a.mask}", "no shutdown", "exit"]
        for p in (x for x in sheet.dhcp if x.device == name):
            if p.excluded_from: c.append(f"ip dhcp excluded-address {p.excluded_from} {p.excluded_to or p.excluded_from}")
            c += [f"ip dhcp pool {p.pool}", f"network {p.network} {p.mask}", f"default-router {p.gateway}"] + ([f"dns-server {p.dns}"] if p.dns else []) + ["exit"]
        c += [f"ip route {r.network} {r.mask} {r.next_hop}" for r in sheet.routes if r.device == name]
        for d in (x for x in sheet.dynamic if x.device == name): c += _dyn(d)
    else:
        l3 = is_l3(m)
        if l3: c.append("ip routing")
        for v in (x for x in sheet.vlans if x.device == name): c += [f"vlan {v.id}"] + ([f"name {v.name}"] if v.name else []) + ["exit"]
        for p in (x for x in sheet.ports if x.device == name):
            c += [f"interface {p.interface}"] + (["switchport mode trunk"] if p.mode == "trunk" else ["switchport mode access"] + ([f"switchport access vlan {p.vlan}"] if p.vlan else [])) + ["exit"]
        for a in (x for x in sheet.addressing if x.device == name):
            itf = a.interface or "Vlan1"
            if itf.lower().startswith("vlan") or l3 or "." not in itf:
                c += [f"interface {itf}"] + (["no switchport"] if l3 and not itf.lower().startswith("vlan") else []) + [f"ip address {a.ip} {a.mask}", "no shutdown", "exit"]
            if a.gateway and not l3: c.append(f"ip default-gateway {a.gateway}")
        if l3:
            c += [f"ip route {r.network} {r.mask} {r.next_hop}" for r in sheet.routes if r.device == name]
            for d in (x for x in sheet.dynamic if x.device == name): c += _dyn(d)
    from . import recipes
    for u in (x for x in sheet.recipes if x.device == name): c += recipes.commands(u)
    return [] if len(c) == base and k == "switch" else c + ["end", "write memory"]
