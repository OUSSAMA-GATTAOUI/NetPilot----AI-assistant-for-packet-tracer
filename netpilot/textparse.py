"""Rule-based reader for TP texts (French/English, the format used by your teachers): IP lists, interface lines, VLAN lines, 'switch N : connected to ...'.
Returns a data sheet WITHOUT any AI, or None when the text is not recognised. The checker decides if the result is good enough."""
import re, ipaddress, unicodedata
from .datasheet import Sheet, Dev, Lnk, Addr
from .datasheet import Vlan, SwPort, Dyn, Question

IP = r"(\d{1,3}(?:\.\d{1,3}){3})"
PCRE = re.compile(rf"PC\s*(\d+)\s*(?:\(\s*VLAN\s*(\d+)\s*\))?\s*:\s*{IP}\s*/\s*(\d+)\s*,?\s*(?:Passerelle|Gateway|Gw|Pass\w+)\s*:\s*{IP}", re.I)
IFRE = re.compile(rf"Interface\s+([A-Za-z]+\s?\d+(?:/\d+)*)\s*(?:\(\s*(?:vers|to)\s+(R\d+)\s*\))?\s*:\s*{IP}\s*/\s*(\d+)", re.I)
VLRE = re.compile(rf"VLAN\s*(\d+)\s*:\s*(.+?)\s*avec\s+adresse\s+IP\s*:\s*{IP}\s*/\s*(\d+)", re.I)

def _plain(s): return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn").lower()
def _mask(p): return str(ipaddress.ip_network(f"0.0.0.0/{p}").netmask)
def _net(ip, p): return ipaddress.ip_interface(f"{ip}/{p}").network
def _count(t, word):
    m = re.search(rf"(\d+)\s*{word}", t, re.I); return int(m.group(1)) if m else 0

def _title(t):
    m = re.search(r"\bTP\s*:?\s*\n\s*([^\n]{4,80})", t)
    return re.sub(r"[:\s]+$", "", m.group(1)).strip() if m else "TP"

def _questions(t):
    Q = []
    def add(kind, text): Q.append(Question(id=f"Q{len(Q) + 1}", kind=kind, text=text))
    if re.search(r"table de routage", t, re.I): add("observation", "Vérifiez la table de routage de chaque routeur (show ip route) et expliquez-la.")
    if re.search(r"show ip interface brief", t, re.I): add("observation", "Exécutez show ip interface brief sur le routeur et indiquez l'état et l'adresse de chaque interface.")
    if re.search(r"show vlan|vérifier .*vlan|verifier .*vlan", t, re.I): add("observation", "Exécutez show vlan brief sur chaque switch et indiquez les ports de chaque VLAN.")
    if re.search(r"trace\s?route|tracert", t, re.I): add("observation", "Utilisez traceroute (tracert sur un PC) et indiquez le chemin emprunté par les paquets.")
    if re.search(r"connectivit", t, re.I): add("network", "Les PC communiquent-ils entre eux ? Expliquez avec les résultats des pings.")
    return Q

def parse(text):
    t = text.replace("\u2019", "'")
    pcs = {int(m[0]): m for m in PCRE.findall(t)}
    rints, cur = {}, None
    for line in t.splitlines():
        m = re.match(r"^\W*(?:[oO0]\s+)?R\s?(\d+)\b", line)
        if m and "interface" not in line.lower(): cur = int(m.group(1))
        for im in IFRE.finditer(line):
            if cur is not None: rints.setdefault(cur, []).append((im.group(1).replace(" ", ""), im.group(2), im.group(3), int(im.group(4))))
    vl = [(int(a), d, n, int(p)) for a, d, n, p in VLRE.findall(t)]
    if not pcs or not (rints or vl): return None
    nsw = max(_count(t, r"switch(?:e?s)?"), 1); title = _title(t); assumptions = []
    dev, links, addr, vlans, ports, dyn = [], [], [], [], [], []
    def link(a, ap, b, bp, cable="straight", dce=""): links.append(Lnk(a=a, a_port=ap, b=b, b_port=bp, cable=cable, dce=dce))
    if vl:
        segs = re.findall(r"switch\s*(\d+)\s*:\s*(.*?)(?=switch\s*\d+\s*:|\Z)", t, re.I | re.S)
        nsw = max([nsw] + [int(i) for i, _ in segs]); names, where = {}, {}
        for vid, dept, net, p in vl:
            ab = re.search(r"\(([A-Za-z]{2,6})\)", dept)
            names[vid] = ab.group(1).upper() if ab else _plain(re.sub(r"(?i)d[ée]partement|service", "", dept)).split()[-1].upper() if dept.split() else f"VLAN{vid}"
            toks = [w for w in re.findall(r"[a-z]{5,}", _plain(dept)) if w not in ("departement",)]
            where[vid] = next((int(i) for i, s in segs if any(w in _plain(s) for w in toks)), 1)
        dev += [Dev(name="R1", model="2811")] + [Dev(name=f"SW{i}", model="2960-24TT") for i in range(1, nsw + 1)]
        used = {i: 0 for i in range(1, nsw + 1)}; vnet = {v: _net(n, p) for v, _, n, p in vl}
        for n, (_, v, ip, p, gw) in sorted(pcs.items()):
            vid = int(v) if v else next((k for k, nn in vnet.items() if ipaddress.ip_address(ip) in nn), vl[0][0]); s = where.get(vid, 1)
            used[s] += 1; port = f"FastEthernet0/{used[s]}"; dev.append(Dev(name=f"PC{n}", model="PC-PT"))
            link(f"PC{n}", "FastEthernet0", f"SW{s}", port); ports.append(SwPort(device=f"SW{s}", interface=port, mode="access", vlan=vid))
            addr.append(Addr(device=f"PC{n}", interface="FastEthernet0", ip=ip, mask=_mask(p), gateway=gw))
        link("SW1", "FastEthernet0/24", "R1", "FastEthernet0/0"); ports.append(SwPort(device="SW1", interface="FastEthernet0/24", mode="trunk"))
        for k in range(2, nsw + 1):
            link("SW1", f"FastEthernet0/{25 - k}", f"SW{k}", "FastEthernet0/24", "cross")
            ports += [SwPort(device="SW1", interface=f"FastEthernet0/{25 - k}", mode="trunk"), SwPort(device=f"SW{k}", interface="FastEthernet0/24", mode="trunk")]
        for s in range(1, nsw + 1):
            for vid, _, _, _ in vl: vlans.append(Vlan(device=f"SW{s}", id=vid, name=names[vid]))
        for vid, _, n, p in vl:
            gw = next((m[4] for m in pcs.values() if (int(m[1]) if m[1] else None) == vid), str(next(vnet[vid].hosts())))
            addr.append(Addr(device="R1", interface=f"FastEthernet0/0.{vid}", ip=gw, mask=_mask(p)))
        assumptions += ["Cables are not drawn in the document: SW1 FastEthernet0/24 is the trunk to R1; SW1 is the trunk hub to the other switches.", "Each VLAN is created on every switch."]
        return Sheet(is_task=True, title=title, devices=dev, links=links, addressing=addr, vlans=vlans, ports=ports, assumptions=assumptions,
                     requirements=[f"VLAN {v} {names[v]} {n}/{p}" for v, _, n, p in vl] + ["trunks and router sub-interfaces (router-on-a-stick)"], questions=_questions(t))
    rids = sorted(set(rints) | set(range(1, _count(t, r"routeurs?|routers?") + 1)))
    ethfam = [i[0].lower() for v in rints.values() for i in v]
    model = "2911" if ethfam and all(x.startswith("g") for x in ethfam) else "2811"
    dev += [Dev(name=f"R{r}", model=model) for r in rids]
    lan = {}; seen = set(); sw_i = 0; used = {}
    for r in rids:
        for ifn, peer, ip, p in rints.get(r, []):
            net = _net(ip, p); addr.append(Addr(device=f"R{r}", interface=ifn, ip=ip, mask=_mask(p)))
            if ifn.lower().startswith("s"):
                for o in rids:
                    if o != r and (peer is None or peer == f"R{o}"):
                        oi = next((x for x in rints.get(o, []) if _net(x[2], x[3]) == net and x[0].lower().startswith("s")), None)
                        key = frozenset([(r, ifn), (o, oi[0] if oi else "")])
                        if oi and key not in seen:
                            seen.add(key); a, b = (r, o) if r < o else (o, r); ai = ifn if a == r else oi[0]; bi = oi[0] if a == r else ifn
                            link(f"R{a}", ai, f"R{b}", bi, "serial", f"R{a}")
            else:
                sw_i += 1; lan[net] = sw_i; used[sw_i] = 0; dev.append(Dev(name=f"SW{sw_i}", model="2960-24TT")); link(f"R{r}", ifn, f"SW{sw_i}", "FastEthernet0/24")
    for n, (_, _, ip, p, gw) in sorted(pcs.items()):
        s = lan.get(_net(ip, p))
        if s is None: s = 1; assumptions.append(f"PC{n} matches no LAN, attached to SW1")
        used.setdefault(s, 0); used[s] += 1; dev.append(Dev(name=f"PC{n}", model="PC-PT"))
        link(f"PC{n}", "FastEthernet0", f"SW{s}", f"FastEthernet0/{used[s]}"); addr.append(Addr(device=f"PC{n}", interface="FastEthernet0", ip=ip, mask=_mask(p), gateway=gw))
    assumptions.append("Cables are not drawn in the document: each LAN = router LAN interface -> one switch (port 24) -> its PCs; each (vers Rx) interface pair = one serial cable.")
    mode = "static_full" if re.search(r"routes?\s+statiques?|static\s+routes?", t, re.I) else ""
    for proto in ("ospf", "rip", "eigrp"):
        if re.search(rf"\b{proto}\b", t, re.I):
            for r in rids:
                nets = sorted({str(_net(i[2], i[3])) for i in rints.get(r, [])})
                if nets: dyn.append(Dyn(device=f"R{r}", protocol=proto, networks=nets))
    return Sheet(is_task=True, title=title, devices=dev, links=links, addressing=addr, routing_mode=mode, dynamic=dyn, assumptions=assumptions,
                 requirements=(["static routes so every LAN reaches every other LAN"] if mode else []), questions=_questions(t))
