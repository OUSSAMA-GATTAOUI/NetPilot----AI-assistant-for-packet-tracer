import time, pyautogui
from langchain_core.tools import tool
from . import pt_bridge as pt, vision, control, report

def _lines(items, limit=3000):
    items = sorted(items, key=lambda t: (t[2] // 14, t[1]))
    return (" | ".join(t[0] for t in items) or "(no text found)")[:limit]

@tool
def run_builder_js(code: str) -> str:
    """MAIN TOOL. Run JavaScript (PTBuilder API) in Packet Tracer's Builder Code Editor.
    Functions: addDevice(name, model, x, y); addLink(devA, portA, devB, portB, cable);
    configurePcIp(name, false, ip, mask, gateway); configureIosDevice(name, "cmd1\\ncmd2").
    Returns OK, or ERROR with the message PT showed. Keep batches small."""
    control.current.checkpoint()
    err = pt.run_js(code)
    return f"ERROR: {err}" if err else "OK: script executed (verify with screen_text)"

@tool
def screen_text(area: str = "packet_tracer") -> str:
    """Read the visible text on screen (OCR). area: packet_tracer | builder | full_screen.
    Use it to verify devices exist, see ping output, CLI output and dialogs."""
    control.current.checkpoint()
    w = pt.pt_window() if area == "packet_tracer" else pt.editor() if area == "builder" else None
    region = pt.reg(w) if w else pt.screen_region()
    return _lines(vision.read(region))

@tool
def click_text(text: str, double: bool = False) -> str:
    """Click the on-screen text (button, menu, tab, device label) found by OCR. double=True to double-click."""
    control.current.checkpoint()
    pos = vision.find(text, pt.screen_region(), exact=True) or vision.find(text, pt.screen_region())
    if not pos: return f"ERROR: text '{text}' not visible"
    (pyautogui.doubleClick if double else pyautogui.click)(*pos); time.sleep(0.8)
    return f"clicked '{text}' at {pos}"

@tool
def type_keys(text: str, press_enter: bool = True) -> str:
    """Type text into whatever has focus, optionally followed by Enter."""
    control.current.checkpoint()
    pyautogui.write(text, interval=0.02)
    if press_enter: pyautogui.press("enter")
    time.sleep(0.6); return "typed"

def _click_label(win, words, exact=False):
    r = pt.reg(win)
    for w in words:
        pos = vision.find(w, r, exact=exact)
        if pos: pyautogui.click(*pos); time.sleep(0.9); return pos
    return None

def _open_cmd_prompt(win):
    """The Command Prompt tile only opens when its ICON (above the two-line caption) is clicked, not the caption."""
    for word, offsets in (("command", (-38, -50, -28)), ("prompt", (-58, -70, -46))):
        pos = vision.find(word, pt.reg(win))
        if not pos: continue
        for dy in offsets:
            pyautogui.click(pos[0], pos[1] + dy); time.sleep(1.6)
            w2 = next((w for w in pt.windows(win.title.strip()) if w.title.strip().lower() == win.title.strip().lower()), win)
            txt = _lines(vision.read(pt.reg(w2)), 800).lower()
            if "command line" in txt or "c:\\>" in txt or "c:>" in txt: return w2
    return None

def _open_device(device):
    """Double-click the device on the workspace and wait for its window. Returns (window, error)."""
    p = pt.pt_window()
    if not p: return None, "Packet Tracer window not found"
    pt.focus(p)
    label = vision.find(device, pt.reg(p), exact=True)
    if not label: return None, f"label '{device}' not visible on the workspace (is it hidden behind another window?)"
    for dy in (-34, -24, -44):
        pyautogui.doubleClick(label[0], label[1] + dy)
        for _ in range(8):
            time.sleep(0.5)
            win = next((w for w in pt.windows(device) if w.title.strip().lower() == device.lower()), None)
            if win: time.sleep(0.6); return win, None
    return None, "the device window did not open after double-clicking its icon"

def _term_text(win):
    return _lines(vision.read(pt.reg(win)), 6000)

def _tail(win, n=2):
    """The last n text lines of the window, lower-case (what the terminal is waiting for)."""
    items = sorted(vision.read(pt.reg(win)), key=lambda t: (t[2], t[1])); lines, cur, y0 = [], [], None
    for t, x, y in items:
        if y0 is None or abs(y - y0) > 14:
            if cur: lines.append(" ".join(w for _, w in sorted(cur)))
            cur, y0 = [], y
        cur.append((x, t))
    if cur: lines.append(" ".join(w for _, w in sorted(cur)))
    return " | ".join(lines[-n:]).lower()

def _focus_terminal(win):
    """Click INSIDE the black terminal, on the line of the last prompt, so the keys are typed there."""
    items = vision.read(pt.reg(win))
    ys = [y for t, x, y in items if "c:\\" in t.lower() or t.rstrip().endswith((">", "#")) or "[yes/no]" in t.lower() or "--more--" in t.lower()]
    y = max(ys) if ys else win.top + int(win.height * 0.6)
    pyautogui.click(win.left + win.width // 2, min(y, win.top + win.height - 20)); time.sleep(0.3)

def _prep_cli(win):
    """Fresh router/switch CLI: answer the boot questions (initial configuration dialog [yes/no], autoinstall, Press RETURN)."""
    pyautogui.press("enter"); time.sleep(0.8)
    for _ in range(6):
        _focus_terminal(win); t = _tail(win, 2)
        if "[yes/no]" in t or "initial configuration dialog" in t:
            pyautogui.write("no", interval=0.03); pyautogui.press("enter"); time.sleep(2.5); continue
        if "terminate autoinstall" in t:
            pyautogui.write("yes", interval=0.03); pyautogui.press("enter"); time.sleep(2.5); continue
        if "return to get started" in t:
            pyautogui.press("enter"); time.sleep(1.2); continue
        break

def _run_cmd(win, cmd):
    """Type one command in the terminal, check it really appeared, press Enter and wait until the output is complete."""
    low = cmd.lower(); first = low.split()[0]
    for _ in range(2):
        _focus_terminal(win); pyautogui.write(cmd, interval=0.02); time.sleep(0.5)
        if first in _term_text(win).lower(): break
    t0 = _term_text(win).lower()
    done = ("received =", "packets: sent") if low.startswith("ping") else ("trace complete",) if low.startswith("tracert") else ()
    n0 = [t0.count(k) for k in done]
    pyautogui.press("enter")
    slow = bool(done) or low.startswith("traceroute"); deadline = time.time() + (30 if slow else 8); more = 0
    while time.time() < deadline:
        time.sleep(1.2); t = _term_text(win).lower()
        if "--more--" in _tail(win, 2) and more < 8: pyautogui.press("space"); more += 1; continue
        if done and any(t.count(k) > n for k, n in zip(done, n0)): break
        if not slow: break

@tool
def device_commands(device: str, commands: list[str], hold_seconds: int = 0, screenshot_caption: str = "") -> str:
    """Window method (fallback): open a device window and type commands. Routers/switches: CLI tab. PCs: Desktop > Command Prompt
    (e.g. ['ping 192.168.2.10'] or ['tracert 192.168.3.2']). Returns the text shown, keeps the window visible hold_seconds, then closes it.
    screenshot_caption: if set, a screenshot of the window is saved for the final report (use it for evidence the TP asks for)."""
    control.current.checkpoint()
    win, err = _open_device(device)
    if not win: return f"ERROR: {err}"
    r = pt.reg(win)
    is_cli = bool(_click_label(win, ["cli"], exact=True))
    if not is_cli:
        if not _click_label(win, ["desktop"], exact=True): return "ERROR: no CLI or Desktop tab in the window. Text seen: " + _lines(vision.read(r), 400)
        win = _open_cmd_prompt(win)
        if not win: return "ERROR: could not open the Command Prompt (clicked above its caption). Text seen: " + _lines(vision.read(r), 400)
    win = next((w for w in pt.windows(device) if w.title.strip().lower() == device.lower()), win)
    if is_cli: _prep_cli(win)
    for cmd in commands:
        control.current.checkpoint(); _run_cmd(win, cmd)
    out = _term_text(win)[-2500:]
    try: pt.dump(f"device_{device}", pt.reg(win))
    except Exception: pass
    if screenshot_caption:
        try: report.shot(screenshot_caption, pt.reg(win))
        except Exception: pass
    time.sleep(hold_seconds)
    try: win.close()
    except Exception: pass
    return out

@tool
def ping_via_editor(source: str, target_ip: str) -> str:
    """Ping from a PC using a script in the Builder editor (no window clicking). Returns RECEIVED=n of 4
    (n>=3 means success) or ERROR: ... Prefer this over device_commands for pings."""
    control.current.checkpoint()
    n, err = pt.ping_editor(source, target_ip)
    return f"RECEIVED={n}" if n is not None else f"ERROR: {err}"

@tool
def cli_via_script(device: str, commands: list[str], wait_seconds: int = 25) -> str:
    """Run CLI commands on a device through the Builder script engine and READ the output (show commands on routers/switches,
    ping on PCs). No windows open. If it returns ERROR or text starting with __, use device_commands instead."""
    control.current.checkpoint()
    out = pt.script_cli(device, commands, wait_seconds)
    return out if out.strip() else "ERROR: no output captured"

@tool
def save_project(name: str) -> str:
    """Save the Packet Tracer project (Ctrl+S) with this file name."""
    control.current.checkpoint(); pt.save(name); return f"save requested as {name}"

@tool
def animate_packet(source: str, destination: str) -> str:
    """EXPERIMENTAL. Switch to Simulation mode, add a simple PDU from source to destination, play it so the packet
    animation is visible, then return to Realtime. Depends on Packet Tracer's toolbar; may fail on some versions."""
    control.current.checkpoint()
    p = pt.pt_window()
    if not p: return "ERROR: Packet Tracer window not found"
    pt.focus(p); R = pt.screen_region()
    sim = vision.find("simulation", R, exact=True)
    if not sim: return "ERROR: Simulation tab not visible"
    pyautogui.click(*sim); time.sleep(1.0)
    pyautogui.press("p"); time.sleep(0.4)
    for name in (source, destination):
        lab = vision.find(name, pt.reg(p), exact=True)
        if not lab: return f"ERROR: label '{name}' not visible"
        pyautogui.click(lab[0], lab[1] - 32); time.sleep(0.6)
    pyautogui.press("esc")
    play = vision.find("auto capture", R)
    if play: pyautogui.click(*play); time.sleep(9)
    rt = vision.find("realtime", R, exact=True)
    if rt: pyautogui.click(*rt)
    return "animation played" if play else "PDU added but play button not found"

ALL = [run_builder_js, screen_text, click_text, type_keys, device_commands, save_project, animate_packet]
