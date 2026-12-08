"""The exact commands the app will send, per device, with a short explanation. Shown before building and saved with the project."""
from . import templates, recipes
from .layout import kind

def commands_text(sheet):
    model = {d.name: d.model for d in sheet.devices}; out = []
    for d in sheet.devices:
        if kind(d.model) == "end":
            for a in sheet.addressing:
                if a.device == d.name: out.append(f"## {d.name} ({d.model})\n  IP {a.ip}  mask {a.mask}  gateway {a.gateway or '-'}")
            continue
        cmds = templates.ios_commands(sheet, d.name)
        if cmds:
            out.append(f"## {d.name} ({d.model})" + (f"   modules: {', '.join(d.modules)}" if d.modules else "") + "\n" + "\n".join("  " + c for c in cmds))
    why = [f"- {u.recipe} on {u.device}: {recipes.get(u.recipe)['explain']}" for u in sheet.recipes if recipes.get(u.recipe)]
    return "\n\n".join(out) + (("\n\nWhy:\n" + "\n".join(why)) if why else "")
