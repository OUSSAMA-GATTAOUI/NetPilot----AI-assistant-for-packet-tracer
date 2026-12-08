"""Draws the data sheet as a picture: one colour per department/VLAN/subnet, port names on every cable, IP under every device, trunks thick, legend."""
import ipaddress, math
from PIL import Image, ImageDraw, ImageFont
from . import config, recipes
from .layout import kind

PAL = ["#2a9d8f", "#e76f51", "#6a4c93", "#e9a820", "#3a86ff", "#d62976", "#588157", "#8d6a4f"]
FONTS = ["arial.ttf", "segoeui.ttf", "DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "LiberationSans-Regular.ttf"]

def _font(size, bold=False):
    for f in (["arialbd.ttf", "DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"] if bold else []) + FONTS:
        try: return ImageFont.truetype(f, size)
        except Exception: pass
    return ImageFont.load_default()

def _groups(s):
    """device -> (label, colour index) for end devices: by VLAN of its switch port, else by subnet."""
    model = {d.name: d.model for d in s.devices}; vname = {}
    for v in s.vlans: vname.setdefault(v.id, v.name)
    port_vlan = {(p.device, p.interface): p.vlan for p in s.ports if p.mode == "access" and p.vlan}
    ip = {a.device: a for a in s.addressing if kind(model.get(a.device, "")) == "end"}
    key = {}
    for l in s.links:
        for end, sw, sp in ((l.a, l.b, l.b_port), (l.b, l.a, l.a_port)):
            if kind(model.get(end, "")) == "end" and (sw, sp) in port_vlan: key[end] = ("vlan", port_vlan[(sw, sp)])
    for n, a in ip.items():
        if n not in key:
            try: key[n] = ("net", str(ipaddress.ip_interface(f"{a.ip}/{a.mask}").network))
            except ValueError: key[n] = ("net", "?")
    order = sorted(set(key.values()), key=str); out = {}
    for n, k in key.items():
        if k[0] == "vlan":
            net = next((str(ipaddress.ip_interface(f"{ip[m].ip}/{ip[m].mask}").network) for m, kk in key.items() if kk == k and m in ip), "")
            label = f"VLAN {k[1]} {vname.get(k[1], '')} {net}".strip()
        else: label = f"Network {k[1]}"
        out[n] = (label, order.index(k) % len(PAL))
    return out

def draw(s, pos, path=None):
    path = path or config.WORKSPACE / "diagram.png"
    model = {d.name: d.model for d in s.devices}; K = 1.45; mx, my = 70, 70
    X = lambda n: int(pos[n][0] * K - 40 + mx); Y = lambda n: int(pos[n][1] * 1.2 - 60 + my)
    W = max(X(n) for n in pos) + 120; H = max(Y(n) for n in pos) + 230
    im = Image.new("RGB", (max(W, 900), H), "white"); d = ImageDraw.Draw(im, "RGBA")
    f, fb, fs = _font(15), _font(17, True), _font(12)
    groups = _groups(s); legend = {}
    d.text((20, 14), s.title or "Network diagram", font=_font(22, True), fill="#1f3a5f")
    for lab, ci in sorted(set(groups.values())):
        members = [n for n, g in groups.items() if g[1] == ci and n in pos]
        if not members: continue
        x0, y0 = min(X(n) for n in members) - 60, min(Y(n) for n in members) - 50; x1, y1 = max(X(n) for n in members) + 60, max(Y(n) for n in members) + 80
        c = PAL[ci]; d.rounded_rectangle([x0, y0, x1, y1], 18, fill=c + "26", outline=c, width=2); legend[lab] = c
        d.text((x0 + 8, y1 - 18), lab, font=fs, fill=c)
    port_vlan_t = {(p.device, p.interface) for p in s.ports if p.mode == "trunk"}
    for l in s.links:
        if l.a not in pos or l.b not in pos: continue
        a, b = (X(l.a), Y(l.a)), (X(l.b), Y(l.b))
        trunk = (l.a, l.a_port) in port_vlan_t or (l.b, l.b_port) in port_vlan_t or any("." in x.interface and x.device in (l.a, l.b) and x.interface.startswith(l.a_port if x.device == l.a else l.b_port) for x in s.addressing)
        col = "#d62828" if l.cable == "serial" else "#222222" if trunk else (PAL[groups[l.a][1]] if l.a in groups else PAL[groups[l.b][1]] if l.b in groups else "#6b7785")
        w = 6 if trunk else 3
        if l.cable == "serial":
            mid = ((a[0] + b[0]) // 2, (a[1] + b[1]) // 2 - 28); d.line([a, mid, b], fill=col, width=w)
        else: d.line([a, b], fill=col, width=w)
        for (p, n, other) in ((a, l.a_port, b), (b, l.b_port, a)):
            t = recipes.short(n); vx, vy = other[0] - p[0], other[1] - p[1]; ln = math.hypot(vx, vy) or 1
            dist = max(52, min(0.3 * ln, 95)); tx, ty = p[0] + vx / ln * dist - 14, p[1] + vy / ln * dist - 8
            d.rectangle([tx - 2, ty - 1, tx + 8 * len(t) + 2, ty + 15], fill="white"); d.text((tx, ty), t, font=fs, fill="#333333")
    ip = {}
    for a in s.addressing:
        if a.ip.lower() != "dhcp": ip.setdefault(a.device, []).append((recipes.short(a.interface) + " " if kind(model[a.device]) != "end" and a.interface else "") + a.ip)
    for n in pos:
        x, y = X(n), Y(n); k = kind(model.get(n, "")); c = PAL[groups[n][1]] if n in groups else None
        if k == "router":
            d.ellipse([x - 28, y - 28, x + 28, y + 28], fill="#1d4e89", outline="white", width=2); d.line([x - 15, y, x + 15, y], fill="white", width=3); d.line([x, y - 15, x, y + 15], fill="white", width=3)
        elif k == "switch":
            d.rounded_rectangle([x - 36, y - 16, x + 36, y + 16], 5, fill="#2b7a78"); d.line([x - 22, y, x + 22, y], fill="white", width=3)
        else:
            d.rounded_rectangle([x - 22, y - 18, x + 22, y + 12], 4, fill=c or "#5d6b79", outline="#222222", width=2); d.rectangle([x - 16, y - 12, x + 16, y + 6], fill="#e8f4fa"); d.rectangle([x - 10, y + 14, x + 10, y + 18], fill="#555555")
        bw = d.textlength(n, font=fb); d.rectangle([x - bw / 2 - 3, y + 23, x + bw / 2 + 3, y + 43], fill="white"); d.text((x, y + 24), n, font=fb, fill="#111111", anchor="mt")
        if k == "end":
            for i, t in enumerate(ip.get(n, [])[:4]): d.text((x, y + 46 + i * 14), t, font=fs, fill="#0b3d91", anchor="mt")
        else:
            for i, t in enumerate(ip.get(n, [])[:6]):
                tw = d.textlength(t, font=fs); d.rectangle([x + 38, y - 12 + i * 14, x + 42 + tw, y + 2 + i * 14], fill="white"); d.text((x + 40, y - 12 + i * 14), t, font=fs, fill="#0b3d91")
    ly = H - 120; d.line([20, ly - 8, im.width - 20, ly - 8], fill="#cccccc")
    x = 20
    for lab, c in legend.items():
        d.rectangle([x, ly, x + 18, ly + 14], fill=c); d.text((x + 24, ly - 1), lab, font=f, fill="#222222"); x += 40 + int(d.textlength(lab, font=f))
        if x > im.width - 260: x = 20; ly += 24
    ly += 30; x = 20
    for col, wd, lab in (("#222222", 6, "trunk"), ("#6b7785", 3, "access / ethernet (colour = department)"), ("#d62828", 3, "serial (DCE end first)")):
        d.line([x, ly + 8, x + 44, ly + 8], fill=col, width=wd); d.text((x + 52, ly), lab, font=f, fill="#222222"); x += 52 + int(d.textlength(lab, font=f)) + 40
    im.save(path); return str(path)
