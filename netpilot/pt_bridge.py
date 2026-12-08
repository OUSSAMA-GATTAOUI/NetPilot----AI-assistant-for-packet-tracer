import time, json, pyautogui, pygetwindow as gw, pyperclip
import re
from . import vision, config, control
pyautogui.FAILSAFE = True
_cache = {}
SMALL = 160000

def windows(part):
    return [w for w in gw.getAllWindows() if part.lower() in w.title.lower()
            and "netpilot" not in w.title.lower() and w.width > 0 and w.height > 0]
def find(part):
    ws = windows(part); return ws[0] if ws else None
def area(w): return w.width * w.height
def pt_window(): return find(config.PT["pt_title"])
def editor():
    ws = sorted(windows("builder"), key=area, reverse=True)
    return ws[0] if ws and area(ws[0]) >= SMALL else None
def error_dialog():
    for w in windows("builder"):
        if area(w) < SMALL: return w

def reg(w): return {"left": w.left, "top": w.top, "width": w.width, "height": w.height}
def screen_region():
    W, H = pyautogui.size(); return {"left": 0, "top": 0, "width": W, "height": H}

def focus(w):
    if w.isMinimized: w.restore()
    try: w.activate()
    except Exception: pass
    time.sleep(0.4)

def status():
    return {"pt": pt_window() is not None, "editor": editor() is not None}

def dump(name, region):
    """Save a screenshot + OCR text to workspace/debug so failures can be diagnosed."""
    import mss
    from PIL import Image
    d = config.WORKSPACE / "debug"; d.mkdir(exist_ok=True)
    r = vision.clamp(region)
    with mss.mss() as m: shot = m.grab(r)
    Image.frombytes("RGB", shot.size, shot.rgb).save(d / f"{name}.png")
    (d / f"{name}.txt").write_text("\n".join(f"{t} @({x},{y})" for t, x, y in vision.read(region)), encoding="utf-8")

def wait_editor(seconds):
    t0 = time.time()
    while time.time() - t0 < seconds:
        ed = editor()
        if ed: return ed
        time.sleep(0.4)
    return None

def open_editor(wait_manual=90):
    """Open Extensions > Builder Code Editor: OCR click, then keyboard (Alt+X), then wait for the user."""
    pt = pt_window()
    if not pt: return None
    focus(pt)
    area = {"left": pt.left, "top": pt.top, "width": pt.width, "height": min(pt.height, 700)}
    for method in ("ocr", "keys"):
        try:
            if method == "ocr":
                top = vision.find("extensions", {"left": pt.left, "top": pt.top, "width": pt.width, "height": min(160, pt.height)})
                if not top: dump("menubar", {"left": pt.left, "top": pt.top, "width": pt.width, "height": min(160, pt.height)}); continue
                pyautogui.click(*top)
            else:
                pyautogui.hotkey("alt", "x")
            time.sleep(0.9)
            item = vision.find("builder", area) or vision.find("code editor", area)
            if not item:
                sub = vision.find("scripting", area)
                if sub:
                    pyautogui.click(*sub); time.sleep(0.9)
                    item = vision.find("builder", area) or vision.find("code editor", area)
            if item:
                pyautogui.click(*item)
                ed = wait_editor(10)
                if ed: return ed
            dump("menu_" + method, area); pyautogui.press("esc"); time.sleep(0.3)
        except Exception:
            pass
    control.current.emit("say", "I could not open the Builder editor myself (debug screenshots saved in workspace/debug). "
                                "Please open it: Extensions > Builder Code Editor. I continue as soon as it appears.")
    return wait_editor(wait_manual)

def locate_editor(ed):
    key = (ed.left, ed.top, ed.width, ed.height)
    if key in _cache: return _cache[key]
    run = vision.find("run", reg(ed), exact=True)
    if not run:
        run = next(((x, y) for t, x, y in vision.read(reg(ed)) if t.lower().startswith("run") and len(t) <= 8), None)
    if not run: raise RuntimeError("Cannot see the Run button in the Builder window")
    cx = ed.left + ed.width // 2
    cy = ed.top + int(ed.height * (0.35 if run[1] > ed.top + ed.height / 2 else 0.65))
    _cache[key] = ((cx, cy), run); return _cache[key]

def check_error():
    d = error_dialog()
    if not d: return None
    txt = " ".join(t for t, _, _ in vision.read(reg(d)))
    if not txt.strip(): return None
    ok = vision.find("ok", reg(d), exact=True)
    if ok: pyautogui.click(*ok)
    else:
        try: d.close()
        except Exception: pass
    time.sleep(0.5); return txt

def run_js(js):
    """Paste JS in Builder Code Editor and run it. Returns error text or None."""
    check_error()
    ed = editor() or open_editor()
    if not ed: raise RuntimeError("Builder Code Editor could not be found or opened")
    focus(ed)
    text_pt, run_pt = locate_editor(ed)
    pyperclip.copy(js)
    pyautogui.click(*text_pt); pyautogui.hotkey("ctrl", "a"); pyautogui.hotkey("ctrl", "v")
    time.sleep(0.2); pyautogui.click(*run_pt)
    time.sleep(config.PT["step_delay"] + 0.7)
    return check_error()

PING_JS = r"""try{var cl=ipc.network().getDevice("%SRC%").getCommandLine();var out="";var n=0;
cl.registerEvent("outputWritten",null,function(s,a){out+=a.newOutput;});
cl.registerEvent("commandEnded",null,function(s,a){
 if(n==0){n=1;out="";cl.enterCommand("ping %IP%");return;}
 var m=/Received = (\d+)/.exec(out);throw new Error("NPRESULT "+(m?m[1]:"0"));});
cl.enterCommand("ping %IP%");}catch(e){throw new Error("NPERR "+e);}"""

def ping_editor(src, ip, timeout=30):
    """Ping from a PC through a script in the Builder editor. The script reports through the Builder error dialog
    (the only output channel the editor has), which we read with OCR. Returns (received, error)."""
    check_error()
    ed = editor() or open_editor()
    if not ed: return None, "Builder editor not available"
    focus(ed); text_pt, run_pt = locate_editor(ed)
    pyperclip.copy(PING_JS.replace("%SRC%", src).replace("%IP%", ip))
    pyautogui.click(*text_pt); pyautogui.hotkey("ctrl", "a"); pyautogui.hotkey("ctrl", "v")
    time.sleep(0.2); pyautogui.click(*run_pt)
    t0 = time.time()
    while time.time() - t0 < timeout:
        txt = check_error()
        if txt:
            m = re.search(r"NPRESULT\s*(\d+)", txt)
            if m: return int(m.group(1)), None
            return None, txt
        time.sleep(0.7)
    return None, "no result shown by the editor script"

def save(name):
    w = pt_window()
    if not w: raise RuntimeError("Packet Tracer window not found")
    focus(w); pyautogui.hotkey("ctrl", "s"); time.sleep(1.5)
    pyautogui.write(name, interval=0.03); pyautogui.press("enter")

def dock_pt(left, top, width, height):
    w = pt_window()
    if w:
        if w.isMaximized: w.restore()
        w.moveTo(left, top); w.resizeTo(width, height)


def _read_out(p):
    try: return p.read_text(encoding="utf-8", errors="ignore") if p.exists() else ""
    except Exception: return ""

def script_cli(device, commands, timeout=25):
    """Run CLI commands on a device from a Builder script; the script writes the output to a file we read back."""
    p = config.WORKSPACE / "cli_out.txt"
    if p.exists(): p.unlink()
    path = json.dumps(str(p).replace(chr(92), "/"))
    js = ("(function(){var P=" + path + ";var fm=ipc.systemFileManager();var buf='';fm.writeTextToFile(P,'');"
          "try{var cli=ipc.network().getDevice(" + json.dumps(device) + ").getCommandLine();"
          "if(!cli){fm.writeTextToFile(P,'__NO_CLI__');return;}"
          "cli.registerEvent('outputWritten',null,function(s,a){buf+=a.newOutput;fm.writeTextToFile(P,buf);});"
          "var c=" + json.dumps(commands) + ";for(var i=0;i<c.length;i++){cli.enterCommand(c[i]);}"
          "}catch(e){fm.writeTextToFile(P,'__ERR__ '+e);}})();")
    err = run_js(js)
    if err: return "__ERR__ " + err
    t0 = time.time(); last = ""; stable = time.time()
    while time.time() - t0 < timeout:
        time.sleep(0.5); txt = _read_out(p)
        if txt.startswith("__"): return txt
        if txt != last: last, stable = txt, time.time()
        if txt and "Received =" in txt and time.time() - stable > 1.0: break
        if txt and time.time() - stable > 4.0: break
    return last

def probe_channels():
    """Which ways can a Builder script send results back? Returns a human-readable report."""
    lines = []
    err = run_js('throw new Error("NPPROBE 42");')
    lines.append("Dialog channel (error text read by OCR): " + ("OK" if err and "NPPROBE" in err else f"NOT working (saw: {err})"))
    p = config.WORKSPACE / "probe.txt"
    if p.exists(): p.unlink()
    err = run_js(f'ipc.systemFileManager().writeTextToFile({json.dumps(str(p).replace(chr(92), "/"))},"PROBE_OK");')
    time.sleep(1.5)
    ok = "PROBE_OK" in _read_out(p)
    lines.append("File channel (script writes a file): " + ("OK" if ok else f"NOT working ({err or 'no file written'})"))
    return "\n".join(lines)
