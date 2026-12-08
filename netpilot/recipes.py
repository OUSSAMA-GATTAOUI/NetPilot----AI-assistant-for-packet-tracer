"""Library of IOS configuration recipes (netpilot/recipes.json). A recipe = parameters + command template + check + undo + explanation.
The AI (or you) only has to pick a recipe and fill its parameters; the app writes the commands, checks them and can undo them."""
import json, re, ipaddress
from pathlib import Path

DB = json.loads((Path(__file__).parent / "recipes.json").read_text(encoding="utf-8"))
BY = {r["name"]: r for r in DB}
TOKEN = re.compile(r"\{(\w+)(?:\.(\w+))?(\?)?\}")

def get(name): return BY.get(name)

def short(p):
    return re.sub(r"(?i)gigabitethernet", "Gi", re.sub(r"(?i)fastethernet", "Fa", re.sub(r"(?i)serial", "S", p.strip())))

def _classful(net):
    o = str(net.network_address).split("."); f = int(o[0])
    return f"{o[0]}.0.0.0" if f < 128 else f"{o[0]}.{o[1]}.0.0" if f < 192 else f"{o[0]}.{o[1]}.{o[2]}.0"

def _attr(v, attr):
    v = str(v).strip()
    if attr is None: return v
    if attr == "short": return short(v)
    if v.lower() == "any": return {"net": "any", "ip": "any"}.get(attr, "")
    try: ifc = ipaddress.ip_interface(v if "/" in v else v + "/32")
    except ValueError: return ""
    n = ifc.network
    return {"ip": str(ifc.ip), "net": str(n.network_address), "mask": str(n.netmask), "wc": str(n.hostmask), "prefix": str(n.prefixlen), "classful": _classful(n)}.get(attr, "")

def _line(line, p):
    miss = [False]
    def rep(m):
        name, attr, opt = m.groups(); val = p.get(name)
        if val in (None, ""):
            if not opt: miss[0] = True
            return ""
        return _attr(val, attr)
    out = TOKEN.sub(rep, line)
    return [] if miss[0] else [re.sub(r"\s+", " ", out).strip()]

def _render(lines, p):
    out = []
    for line in lines:
        m = re.search(r"\{(\w+)\[\]", line)
        if m:
            for it in [x.strip() for x in str(p.get(m.group(1), "")).replace(";", ",").split(",") if x.strip()]:
                out += _line(line.replace("{" + m.group(1) + "[]", "{_item"), {**p, "_item": it})
        else: out += _line(line, p)
    return out

def fill(recipe, given):
    p = {x["name"]: x["default"] for x in recipe["params"] if x["default"] is not None}
    p.update({k: v for k, v in given.items() if v not in (None, "")}); return p

def params_of(use): return {kv.name: kv.value for kv in use.params}

def validate(use):
    r = get(use.recipe)
    if not r: return [f"unknown recipe '{use.recipe}'"]
    p = fill(r, params_of(use))
    return [f"recipe {use.recipe} on {use.device}: missing parameter '{x['name']}'" for x in r["params"] if not x["optional"] and p.get(x["name"]) in (None, "")]

def commands(use):
    r = get(use.recipe); return _render(r["commands"], fill(r, params_of(use))) if r and not validate(use) else []
def undo_commands(use):
    r = get(use.recipe); return _render(r["undo"], fill(r, params_of(use))) if r and not validate(use) else []
def check_of(use):
    r = get(use.recipe)
    if not r or not r["check"]: return None
    p = fill(r, params_of(use)); cmd = _render([r["check"]["cmd"]], p); exp = _render([r["check"]["expect"]], p)
    return (cmd[0], exp[0]) if cmd and exp else None

def catalog_text():
    out = []
    for r in DB:
        ps = ",".join(x["name"] + ("?" if x["optional"] else "") for x in r["params"])
        out.append(f"{r['name']}({ps}): {r['title']}; device {r['device']}")
    return "\n".join(out)

def suggest(text):
    t = text.lower(); return [r["name"] for r in DB if any(k.lower() in t for k in r["keywords"])]

def describe(name):
    r = get(name)
    if not r: return None
    ps = ", ".join(x["name"] + (f"={x['default']}" if x["default"] else "") + ("?" if x["optional"] else "") for x in r["params"]) or "none"
    return f"{r['name']} - {r['title']} ({r['category']}, {r['device']})\nParameters: {ps}\nWhy: {r['explain']}\nCommands: " + " / ".join(r["commands"]) + ("\nCheck: " + r["check"]["cmd"] if r["check"] else "")
