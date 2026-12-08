import sys, html, threading, time
import pyautogui
from PySide6.QtCore import QObject, Signal, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QApplication, QWidget, QHBoxLayout, QVBoxLayout, QTextBrowser, QLineEdit,
    QPushButton, QListWidget, QLabel, QFileDialog, QGroupBox, QCheckBox, QFrame)
import re
from netpilot import control, executor, docs, pt_bridge, config, chat

CSS = """QWidget{background:#111a24;color:#e6edf3;font:13px 'Segoe UI'}
QFrame#panel{background:#182431;border:1px solid #273747;border-radius:12px}
QLabel{background:transparent}
QTextBrowser{background:#141f2a;border:0;border-radius:8px;padding:10px}
QLineEdit{background:#141f2a;border:1px solid #33475b;border-radius:8px;padding:10px 12px;selection-background-color:#37678a}
QLineEdit:focus{border:1px solid #69a9d1}
QListWidget{background:#141f2a;border:0;border-radius:8px;padding:6px}
QListWidget::item{padding:8px 7px;border-bottom:1px solid #243342}
QListWidget::item:selected{background:#20384b;color:#e6edf3}
QPushButton{background:#28394a;color:#e6edf3;border:1px solid #33495d;border-radius:7px;padding:6px 10px;min-height:32px}
QPushButton:hover{background:#344c61}
QPushButton:pressed{background:#203141}
QPushButton#pri{background:#e8a93a;color:#201807;border:0;font-weight:700;padding:9px 18px}
QPushButton#pri:hover{background:#f1b94f}
QGroupBox{background:#182431;border:1px solid #273747;border-radius:12px;margin-top:10px;padding:14px 12px 12px}
QGroupBox::title{subcontrol-origin:margin;left:12px;padding:0 6px;color:#a8bac9;font-weight:600}
QCheckBox{spacing:8px;color:#c5d1dc;padding:3px}
QCheckBox::indicator{width:15px;height:15px}
QCheckBox::indicator:unchecked{background:#141f2a;border:1px solid #52677b;border-radius:4px}
QCheckBox::indicator:checked{background:#4f9ac2;border:1px solid #4f9ac2;border-radius:4px}
QLabel#brand{font-size:21px;font-weight:700;color:#f1f5f8}
QLabel#muted{color:#93a6b6}
QLabel#status{background:#21392f;color:#9be0b5;border:1px solid #315742;border-radius:10px;padding:5px 10px;font-weight:600}
QLabel#chip{color:#9fc4dc;background:#1a2e3e;border:1px solid #2b465a;border-radius:7px;padding:7px 9px}
"""

class Bus(QObject):
    ev = Signal(str, str, object)

class Main(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("NetPilot AI"); self.bus = Bus(); self.bus.ev.connect(self.on_event)
        self.ctrl = control.Control(lambda k, t, d=None: self.bus.ev.emit(k, t, d)); control.set_current(self.ctrl)
        self.doc = None; self.busy = False; self.queue = []; self.reading = False
        self.build(); self.setStyleSheet(CSS); self.resize(1100, 740)
        self.set_header_status("Ready")
        self.bubble("ai", f"Hi. Model: {config.MODEL}. Open Packet Tracer, then tell me what to build, or attach your TP (PDF, Word, txt). I open the Builder editor myself.")
        self.refresh()

    def build(self):
        L = QVBoxLayout(self); L.setContentsMargins(22, 18, 22, 20); L.setSpacing(16)
        header = QHBoxLayout(); header.setSpacing(12)
        brand = QLabel("NetPilot")
        brand.setObjectName("brand")
        subtitle = QLabel("Packet Tracer assistant")
        subtitle.setObjectName("muted")
        identity = QVBoxLayout(); identity.setSpacing(1); identity.addWidget(brand); identity.addWidget(subtitle)
        header.addLayout(identity); header.addStretch(1)
        self.header_status = QLabel("Ready")
        self.header_status.setObjectName("status")
        header.addWidget(self.header_status, 0, Qt.AlignmentFlag.AlignVCenter)
        L.addLayout(header)

        content = QHBoxLayout(); content.setSpacing(16)
        left_panel = QFrame(); left_panel.setObjectName("panel")
        left = QVBoxLayout(left_panel); left.setContentsMargins(16, 15, 16, 15); left.setSpacing(12)
        right = QVBoxLayout(); right.setSpacing(12)
        self.chat = QTextBrowser(); self.inp = QLineEdit(); self.inp.setPlaceholderText("Ask for a network, a fix, or anything about Packet Tracer...")
        self.chat.setOpenExternalLinks(False)
        self.chat.setFrameShape(QFrame.Shape.NoFrame)
        self.inp.returnPressed.connect(self.send)
        att = QPushButton("Attach TP"); att.clicked.connect(self.attach)
        snd = QPushButton("Send"); snd.setObjectName("pri"); snd.clicked.connect(self.send)
        self.chip = QLabel(""); self.chip.setObjectName("chip"); self.chip.setWordWrap(True); self.chip.hide()
        chat_heading = QLabel("Chat")
        chat_heading.setStyleSheet("font-size:15px;font-weight:600;color:#eaf1f6")
        chat_hint = QLabel("Describe what you want to build, or ask about your network.")
        chat_hint.setObjectName("muted")
        left.addWidget(chat_heading); left.addWidget(chat_hint); left.addWidget(self.chat, 1)
        left.addWidget(self.chip)
        row = QHBoxLayout(); row.setSpacing(8)
        for w, s in ((att, 0), (self.inp, 1), (snd, 0)): row.addWidget(w, s)
        left.addLayout(row)

        g1 = QGroupBox("Plan"); v1 = QVBoxLayout(g1); self.lst = QListWidget(); self.stat = QLabel("Idle"); self.stat.setWordWrap(True)
        self.stat.setObjectName("muted")
        self.ai_label = QLabel("AI requests this task: 0"); self.ai_label.setStyleSheet("color:#c9a0ff;font-weight:600")
        self.offline = QCheckBox("Offline mode (never call an external AI)"); self.offline.setChecked(config.OFFLINE)
        self.offline.stateChanged.connect(lambda s: setattr(config, "OFFLINE", bool(s)))
        self.learn = QCheckBox("Learning mode (confirm each step)"); self.learn.stateChanged.connect(lambda s: setattr(self.ctrl, "learning", bool(s)))
        b = QHBoxLayout(); self.bp = QPushButton("Pause"); self.bs = QPushButton("Step"); self.bx = QPushButton("Stop"); self.br = QPushButton("Resume plan")
        self.bp.clicked.connect(self.pause); self.bs.clicked.connect(lambda: setattr(self.ctrl, "once", True))
        self.bx.clicked.connect(self.halt); self.br.clicked.connect(self.resume)
        for x in (self.bp, self.bs, self.bx, self.br): b.addWidget(x)
        for w in (self.stat, self.ai_label, self.lst, self.learn, self.offline): v1.addWidget(w)
        v1.addLayout(b)
        g2 = QGroupBox("Live actions"); v2 = QVBoxLayout(g2); self.act = QTextBrowser(); v2.addWidget(self.act)
        self.act.setFrameShape(QFrame.Shape.NoFrame)
        g3 = QGroupBox("Packet Tracer"); v3 = QVBoxLayout(g3); self.conn = QLabel("")
        self.conn.setObjectName("muted")
        v3.addWidget(self.conn)
        for t, f in (("Test vision", self.test_vision), ("Dock windows side by side", self.dock), ("Refresh", self.refresh)):
            x = QPushButton(t); x.clicked.connect(f); v3.addWidget(x)
        right.addWidget(g1, 2); right.addWidget(g2, 2); right.addWidget(g3)
        content.addWidget(left_panel, 7); content.addLayout(right, 4)
        L.addLayout(content, 1)

    def bubble(self, role, text):
        who, col = ("You", "#203b50") if role == "user" else ("NetPilot", "#1b2b38")
        self.chat.append(
            f"<div style='background:{col};border:1px solid #2b4052;border-radius:9px;"
            f"padding:10px 12px;margin:6px 2px;color:#e6edf3'>"
            f"<span style='font-weight:600;color:#a9c7dc'>{who}</span><br>"
            f"<span>{html.escape(text).replace(chr(10), '<br>')}</span></div>"
        )

    def set_header_status(self, text):
        colors = {
            "Ready": ("#21392f", "#9be0b5", "#315742"),
            "Working": ("#1e3445", "#a9d8f2", "#31536b"),
            "Paused": ("#41351f", "#f0cf87", "#67552c"),
            "Stopping": ("#41351f", "#f0cf87", "#67552c"),
            "Error": ("#432a2a", "#ffaaa1", "#70403d"),
        }
        background, foreground, border = colors.get(text, colors["Ready"])
        self.header_status.setText(text)
        self.header_status.setStyleSheet(
            f"background:{background};color:{foreground};border:1px solid {border};"
            "border-radius:10px;padding:5px 10px;font-weight:600"
        )

    def on_event(self, kind, text, data):
        if kind == "idle":
            if self.header_status.text() != "Error": self.set_header_status("Ready")
        elif kind == "plan":
            self.lst.clear(); self.lst.addItems([f"o  {t}" for t in data]); self.bubble("ai", f"Plan: {text}\n" + "\n".join(f"{i+1}. {t}" for i, t in enumerate(data)))
        elif kind == "say": self.bubble("ai", text); self.stat.setText(text)
        elif kind in ("tool", "result"): self.act.append(("<span style='color:#f2b134'>> " if kind == "tool" else "<span style='color:#8da2b3'>&nbsp;&nbsp;") + html.escape(text) + "</span>")
        elif kind in ("step_start", "step_ok", "step_fail"):
            it = self.lst.item(data)
            if it: it.setText({"step_start": ">> ", "step_ok": "ok ", "step_fail": "!! "}[kind] + it.text()[3:])
            self.stat.setText(text if kind == "step_start" else self.stat.text())
        elif kind == "chip":
            self.chip.setText(text)
            self.chip.setVisible(bool(text))
        elif kind == "diagram":
            from pathlib import Path
            self.chat.append(f"<div style='background:#1b2b38;border:1px solid #2b4052;border-radius:9px;padding:10px;margin:6px 2px'><b>Diagram of the network to build</b><br><img src='{Path(text).as_uri()}' width='680'></div>")
        elif kind == "ai":
            self.ai_label.setText(f"AI requests this task: {data}")
            self.act.append("<span style='color:#c9a0ff'>AI: " + html.escape(text) + "</span>")
        elif kind == "ai_summary":
            self.ai_label.setText(("AI requests this task: 0 (none)" if "none" in text.split(".")[0] else self.ai_label.text())); self.bubble("ai", text)
        elif kind == "attached":
            self.reading = False
            if isinstance(data, Exception): self.chip.setText(""); self.chip.hide(); self.bubble("ai", f"Could not read {text}: {data}")
            else:
                self.doc = (text, data[0], data[1]); self.chip.setText(f"Attached: {text} ({len(data[0])} characters, {len(data[1])} figure pages)")
                self.chip.show()
                if len(data[0].strip()) < 50 and not data[1]: self.bubble("ai", "I could not extract any text from this file.")
        elif kind == "sheet": self.bubble("ai", text)
        elif kind == "file": self.bubble("ai", f"Answers saved: {text}")
        elif kind == "table":
            rows = "".join("<tr>" + "".join(f"<td style='padding:3px 10px;border:1px solid #2a3d50;color:{'#7ee2a8' if v=='PASS' else '#ff8a7c' if v=='FAIL' else '#e6edf3'}'>{html.escape(v)}</td>" for v in r) + "</tr>" for r in data)
            self.chat.append(f"<div style='background:#1b2b38;border:1px solid #2b4052;border-radius:9px;padding:10px;margin:6px 2px'><b>{html.escape(text)}</b><table style='border-collapse:collapse;margin-top:4px'>{rows}</table></div>")
        elif kind in ("done", "error"):
            self.bubble("ai", text if kind == "done" else "Error: " + text)
            self.stat.setText(text)
            if kind == "error": self.set_header_status("Error")

    def attach(self):
        p, _ = QFileDialog.getOpenFileName(self, "Attach TP", "", "Documents (*.pdf *.docx *.txt *.json)")
        if not p: return
        name = p.replace("\\", "/").split("/")[-1]; self.reading = True; self.chip.setText(f"Reading {name} ..."); self.chip.show()
        def go():
            try:
                txt = docs.read(p, progress=lambda m: self.bus.ev.emit("chip", m, None)); imgs = docs.images(p)
                self.bus.ev.emit("attached", name, (txt, imgs))
            except Exception as e: self.bus.ev.emit("attached", name, e)
        threading.Thread(target=go, daemon=True).start()

    def send(self):
        text = self.inp.text().strip()
        if self.reading: self.bubble("ai", "Still reading the document, please wait a moment."); return
        if not text and not self.doc: return
        self.inp.clear(); self.bubble("user", text + (f"\n[attached {self.doc[0]}]" if self.doc else ""))
        d, imgs = (self.doc[1], self.doc[2]) if self.doc else ("", [])
        self.doc = None; self.chip.setText(""); self.chip.hide()
        if self.busy:
            low = text.lower()
            if re.search(r"\b(stop|cancel|abort|halt|annule|arr[eê]te)\b", low): self.halt(); self.bubble("ai", "Stopping now."); return
            if re.search(r"\b(pause|wait|attends)\b", low):
                self.ctrl.paused = True; self.bp.setText("Resume"); self.set_header_status("Paused")
                self.bubble("ai", "Paused. Say 'continue' to go on."); return
            if re.search(r"\b(continue|resume|go on|reprends)\b", low):
                self.ctrl.paused = False; self.ctrl.once = True; self.bp.setText("Pause")
                self.set_header_status("Working"); return
            self.queue.append((text, d, imgs)); self.bubble("ai", "Noted, I will do that as soon as the current work is finished (say 'stop' to interrupt)."); return
        self.ai_label.setText("AI requests this task: 0"); self.start(lambda: chat.handle(text, d, imgs))

    def resume(self): self.start(executor.resume)

    def start(self, fn):
        self.busy = True; self.ctrl.stop = False; self.ctrl.paused = False; self.ctrl.once = False
        self.set_header_status("Working")
        def go():
            try:
                fn()
                while self.queue and not self.ctrl.stop:
                    t, d, im = self.queue.pop(0); chat.handle(t, d, im)
            except Exception as e: self.bus.ev.emit("error", str(e), None)
            self.queue.clear(); self.busy = False; self.bus.ev.emit("idle", "", None)
        threading.Thread(target=go, daemon=True).start()

    def pause(self):
        self.ctrl.paused = not self.ctrl.paused
        self.bp.setText("Resume" if self.ctrl.paused else "Pause")
        self.set_header_status("Paused" if self.ctrl.paused else ("Working" if self.busy else "Ready"))
    def halt(self):
        self.ctrl.stop = True; self.ctrl.once = True; self.queue.clear()
        if self.busy: self.set_header_status("Stopping")

    def refresh(self):
        s = pt_bridge.status(); f = lambda ok: "OK" if ok else "missing"
        self.conn.setText(f"Packet Tracer: {f(s['pt'])}\nBuilder window: {f(s['editor'])} (auto-opened when needed)")

    def test_vision(self):
        def go():
            try:
                self.bus.ev.emit("say", "Testing vision...", None)
                ed = pt_bridge.editor() or pt_bridge.open_editor()
                if not ed: self.bus.ev.emit("say", "Cannot find or open the Builder window", None); return
                tp, run = pt_bridge.locate_editor(ed)
                self.bus.ev.emit("say", f"Vision OK. Text area {tp}, Run button {run}", None); pyautogui.moveTo(*run, duration=0.6)
            except Exception as e: self.bus.ev.emit("say", f"Vision failed: {e}", None)
        threading.Thread(target=go, daemon=True).start()

    def test_channels(self):
        def go():
            try:
                self.bus.ev.emit("say", "Testing how the editor can send results back (takes ~15 s)...", None)
                self.bus.ev.emit("say", pt_bridge.probe_channels(), None)
            except Exception as e: self.bus.ev.emit("say", f"Channel test failed: {e}", None)
        threading.Thread(target=go, daemon=True).start()

    def dock(self):
        sc = QGuiApplication.primaryScreen(); g = sc.availableGeometry(); dpr = sc.devicePixelRatio(); w = int(g.width() * 0.62)
        pt_bridge.dock_pt(0, 0, int(w * dpr), int(g.height() * dpr)); self.setGeometry(w, g.y(), g.width() - w, g.height())

def run():
    app = QApplication(sys.argv); w = Main(); w.show(); sys.exit(app.exec())
