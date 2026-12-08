import threading
from rich.console import Console
from rich.panel import Panel
from . import control, executor, docs, pt_bridge, config, chat

con = Console()
STYLE = {"say": "cyan", "tool": "yellow", "result": "dim", "step_start": "bold magenta", "step_ok": "green",
         "step_fail": "red", "ai": "magenta", "diagram": "cyan", "ai_summary": "bold magenta", "error": "bold red", "done": "bold green", "plan": "bold blue"}

def emit(kind, text, data=None):
    if kind == "table":
        from rich.table import Table
        t = Table(title=text); [t.add_column(h) for h in data[0]]
        for r in data[1:]: t.add_row(*r, style="green" if r[-1] == "PASS" else "red" if r[-1] == "FAIL" else "")
        con.print(t)
    elif kind == "sheet": con.print(Panel(text, title="Data sheet", border_style="cyan"))
    elif kind == "plan":
        con.print(Panel("\n".join(f"{i+1}. {t}" for i, t in enumerate(data)), title=f"Plan: {text}", border_style="blue"))
    else: con.print(f"[{STYLE.get(kind,'white')}]{kind:>10}[/] {text}")

def run():
    c = control.Control(emit); control.set_current(c)
    con.print(Panel(f"NetPilot AI  |  model {config.MODEL}\n/help /status /resume /learning /stop /exit  |  /attach <file>", style="bold"))
    doc, imgs = "", []
    while True:
        try: line = con.input("[bold]you> [/]").strip()
        except (EOFError, KeyboardInterrupt): break
        if not line: continue
        if line == "/exit": break
        if line == "/help": con.print("Type a task, or /attach file.pdf then a task. /learning toggles step-by-step. /stop aborts."); continue
        if line == "/status": con.print(pt_bridge.status()); continue
        if line == "/learning": c.learning = not c.learning; con.print("learning:", c.learning); continue
        if line.startswith("/attach "): pth = line[8:].strip().strip('"'); doc = docs.read(pth); imgs = docs.images(pth); con.print(f"attached {len(doc)} chars, {len(imgs)} figure pages"); continue
        if line == "/step": c.once = True; continue
        if line == "/stop": c.stop = True; c.once = True; continue
        c.stop = False; c.paused = False
        target = executor.resume if line == "/resume" else (lambda d=doc, im=imgs: chat.handle(line, d, im))
        doc, imgs = ("", []) if line != "/resume" else (doc, imgs)
        t = threading.Thread(target=target, daemon=True); t.start()
        while t.is_alive():
            try:
                t.join(0.3)
                if c.paused:
                    cmd = con.input("[dim](/step, /stop)> [/]").strip()
                    if cmd == "/step": c.once = True
                    elif cmd == "/stop": c.stop = True; c.once = True
            except KeyboardInterrupt: c.stop = True; c.once = True
