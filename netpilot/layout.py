"""Tiered topology layout: routers on top, switches below, end devices at the bottom. No AI involved."""
TIERS = [120, 270, 420, 560]

def kind(model):
    m = model.lower()
    if m.startswith(("pc", "laptop", "server", "printer", "smart", "tablet", "tv", "ip phone")): return "end"
    if m.startswith(("2960", "3560", "3650", "2950", "3750", "2970", "switch")) or "switch" in m: return "switch"
    return "router"

def is_l3(model):
    """Layer-3 switches (route like a router; placed like a switch)."""
    return model.lower().startswith(("3560", "3650", "3750", "3850", "9300"))

def compute(devices, links):
    K = {d.name: kind(d.model) for d in devices}
    adj = {n: [] for n in K}
    for l in links:
        if l.a in adj and l.b in adj: adj[l.a].append(l.b); adj[l.b].append(l.a)
    routers = [n for n in K if K[n] == "router"]
    order, seen = [], set()
    def walk(s):
        stack = [s]
        while stack:
            n = stack.pop()
            if n in seen: continue
            seen.add(n); order.append(n)
            for m in sorted(adj[n], reverse=True):
                if K[m] == "router" and m not in seen: stack.append(m)
    for r in sorted(routers, key=lambda r: sum(1 for m in adj[r] if K[m] == "router")): walk(r)
    placed, children = set(order), {n: [] for n in K}
    def bfs(queue):
        i = 0
        while i < len(queue):
            n = queue[i]; i += 1
            for m in sorted(adj[n]):
                if m in placed or K[m] == "router": continue
                placed.add(m); children[n].append(m); queue.append(m)
    bfs(list(order))
    for n in K:
        if n not in placed: placed.add(n); order.append(n); bfs([n])
    U = 130
    def width(n): return max(U, sum(width(c) for c in children[n])) if children[n] else U
    pos = {}
    def place(n, xl, depth):
        x = xl
        for c in children[n]: place(c, x, depth + 1); x += width(c)
        pos[n] = [xl + width(n) / 2, TIERS[min(depth, 3)]]
    x = 0
    for r in order: place(r, x, 0); x += width(r) + 40
    total = max(x - 40, 1); s = min(1.0, 800 / total); off = 100 + (800 - total * s) / 2
    return {n: (int(off + p[0] * s), p[1]) for n, p in pos.items()}
