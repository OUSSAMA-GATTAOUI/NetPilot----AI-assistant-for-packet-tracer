import re
from docx import Document
from docx.shared import Inches, Pt
from langchain_core.messages import SystemMessage, HumanMessage
from . import config, agent, control, report, dryrun

L = {"fr": {"diagram": "Schéma du réseau", "summary": "Plan d'adressage", "cmds": "Commandes utilisées", "q": "Questions", "shots": "Captures d'écran",
            "check": "Liste de vérification finale", "dev": ("Équipement", "Interface", "Adresse IP", "Masque", "Passerelle"), "title": "Compte-rendu de TP"},
     "en": {"diagram": "Network diagram", "summary": "Addressing table", "cmds": "Commands used", "q": "Questions", "shots": "Screenshots",
            "check": "Final checklist", "dev": ("Device", "Interface", "IP address", "Mask", "Gateway"), "title": "Lab report"}}

def _lang(sheet):
    t = " ".join([sheet.title] + [q.text for q in sheet.questions] + sheet.requirements + sheet.assumptions).lower()
    return "fr" if len(re.findall(r"[éèêàçù]|\b(le|la|les|des|sur|pour|est-ce|routeur|réseau|vérifi\w*|exécutez|indiquez)\b", t)) >= 2 else "en"

def run(sheet, rows, checklist=None):
    c = control.current; out = []; lg = _lang(sheet); T = L[lg]
    for q in sheet.questions:
        c.checkpoint()
        if config.OFFLINE: out.append((q, "(not answered: offline mode)")); continue
        c.emit("say", f"Answering {q.id}...")
        if q.kind == "observation":
            ans, _ = agent.run_agent(f"Question: {q.text}\nRun the needed show commands with device_commands (set screenshot_caption to a short caption such as 'Q3 show vlan brief on SW1' so the screenshot goes into the report), read the output, and end with a line: ANSWER: <concise answer, in the language of the question>.")
            ans = ans.split("ANSWER:")[-1].strip()
        else:
            msgs = [SystemMessage("You are a networking teacher. Answer concisely and precisely, in the language of the question."),
                    HumanMessage(f"Network data sheet:\n{sheet.model_dump_json()[:6000]}\nTest results: {rows}\n\nQuestion {q.id}: {q.text}")]
            ans = config.with_fallback("planner", lambda p, mo: config.llm_for(p, mo).invoke(msgs), why="answer a TP question").content
        out.append((q, str(ans)))
    d = Document(); d.add_heading(sheet.title or T["title"], 1)
    pic = config.WORKSPACE / "diagram.png"
    if pic.exists(): d.add_heading(T["diagram"], 2); d.add_picture(str(pic), width=Inches(6.4))
    d.add_heading(T["summary"], 2)
    t = d.add_table(rows=1, cols=5); t.style = "Table Grid"
    for k, h in enumerate(T["dev"]): t.rows[0].cells[k].text = h
    for a in sheet.addressing:
        cells = t.add_row().cells
        for k, v in enumerate((a.device, a.interface, a.ip, a.mask, a.gateway)): cells[k].text = v or ""
    d.add_heading(T["cmds"], 2)
    for line in dryrun.commands_text(sheet).splitlines():
        r = d.add_paragraph().add_run(line); r.font.name = "Courier New"; r.font.size = Pt(8)
    if out:
        d.add_heading(T["q"], 2)
        for q, a in out: d.add_paragraph().add_run(f"{q.id}. {q.text}").bold = True; d.add_paragraph(a)
    shots = report.items()
    if shots:
        d.add_heading(T["shots"], 2)
        for sh in shots:
            try: d.add_picture(sh["path"], width=Inches(6.0)); r = d.add_paragraph().add_run(sh["caption"]); r.italic = True
            except Exception: pass
    table = checklist or rows
    if table:
        d.add_heading(T["check"], 2); t = d.add_table(rows=0, cols=2); t.style = "Table Grid"
        for r in table:
            cells = t.add_row().cells; cells[0].text, cells[1].text = r
    p = config.WORKSPACE / "answers.docx"; d.save(p); c.emit("file", str(p)); return p
