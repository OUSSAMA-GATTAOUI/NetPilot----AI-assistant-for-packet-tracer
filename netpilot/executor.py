from . import planner, agent, state, control, config, datasheet, layout, verify, answers, templates, scripts, pt_bridge, session, editor, report, textparse, checker, diagram, dryrun, checklist, projects

def _parse(ans):
    for ln in reversed(ans.splitlines()):
        if "STEP_RESULT:" in ln:
            body = ln.split("STEP_RESULT:", 1)[1].strip(); return body.upper().startswith("SUCCESS"), body
    return False, "no STEP_RESULT line: " + ans[-200:]

def _sheet_from_json(doc):
    d = (doc or "").strip()
    if d.startswith("{"):
        try:
            s = datasheet.Sheet.model_validate_json(d); s.is_task = True; return s
        except Exception: return None

def save_lab(sheet):
    import re, time, json
    from .config import WORKSPACE
    d = WORKSPACE / "labs"; d.mkdir(exist_ok=True)
    name = config.slug(sheet.title or time.strftime("lab_%Y%m%d_%H%M"))
    (d / f"{name}.json").write_text(sheet.model_dump_json(indent=1, exclude={"analysis"}), encoding="utf-8")
    return name

LAST = {"request": "", "doc": "", "images": []}

def reread_with_ai():
    if not LAST["doc"] and not LAST["images"]: control.current.emit("say", "No document to re-read yet."); return
    run(LAST["request"], LAST["doc"], LAST["images"], force_ai=True)

def run(request: str, doc: str = "", images=(), force_ai=False):
    import copy
    c = control.current
    LAST.update(request=request, doc=doc, images=list(images))
    sheet = _sheet_from_json(doc)
    if sheet: c.emit("say", "Using the attached data sheet: no AI needed.")
    elif doc and config.PARSER and not force_ai:
        ps = textparse.parse(doc)
        if ps:
            tmp = copy.deepcopy(ps); templates.normalize(tmp); errs = [m for s_, m in checker.check(tmp) if s_ == "error"]
            if errs: c.emit("say", "My own text reader found problems (" + "; ".join(errs[:3]) + "), so I ask the AI.")
            else: sheet = ps; c.emit("say", "Read by the app's own rules: no AI request used. If something looks wrong, say: use the AI to read it again.")
    if not sheet:
        c.emit("say", "Reading the assignment (text, tables, diagrams)...")
        sheet = datasheet.extract(request, doc, list(images))
        if not sheet.is_task: c.emit("say", sheet.reply or "OK."); return
    run_sheet(sheet, request)

def run_sheet(sheet, request=""):
    """Build a lab from a data sheet. Uses no AI unless the sheet has 'extra' requirements."""
    c = control.current
    warns = templates.normalize(sheet)
    pos = layout.compute(sheet.devices, sheet.links)
    issues = checker.check(sheet)
    if issues: c.emit("say", checker.format(issues))
    try: c.emit("diagram", diagram.draw(sheet, pos), None)
    except Exception as e: c.emit("say", f"(diagram not drawn: {e})")
    steps = scripts.build(sheet, pos); n_script = len(steps)
    if sheet.extra:
        try:
            c.emit("say", "Planning the extra requirements...")
            for s in planner.make_plan(sheet, request).steps:
                steps.append({"title": s.title, "goal": s.goal, "check": s.check, "mode": "agent", "js": ""})
        except config.OfflineBlocked:
            c.emit("say", "Offline mode: these extra requirements need the AI and are skipped: " + "; ".join(sheet.extra))
    prev = session.load()
    if prev and prev.get("sheet"):
        clr = editor.clear_steps(datasheet.Sheet(**prev["sheet"])); steps = clr + steps; n_script += len(clr)
    for i, s in enumerate(steps): s["id"] = i + 1
    st = {"request": request[:4000], "sheet": sheet.model_dump(), "layout": pos, "plan": steps,
          "done": {}, "rows": None, "verified": False, "answered": False, "kind": "new", "doc": LAST["doc"][:30000]}
    report.reset()
    state.save(st); c.emit("sheet", datasheet.describe(sheet, pos, warns))
    c.emit("plan", f"{n_script} scripted steps (no AI requests), {len(steps) - n_script} agent steps", [s["title"] for s in steps])
    if c.learning:
        c.emit("say", "Commands that will be sent:\n" + dryrun.commands_text(sheet))
        c.paused = True; c.once = False; c.emit("say", "Review the data sheet, the checker and the diagram above. Press Step to start, or Stop to correct it.")
    _execute(st)

def run_edit(old, new, pos, mode, warns=()):
    """Apply only the difference between two data sheets (mode: edit | undo)."""
    c = control.current
    steps = editor.diff_steps(old, new, pos)
    if not steps:
        c.emit("say", "Nothing needs to change in Packet Tracer."); session.save(new.model_dump(), pos, mode); return
    for i, s in enumerate(steps): s["id"] = i + 1
    st = {"request": "edit", "sheet": new.model_dump(), "layout": {k: list(v) for k, v in pos.items()}, "plan": steps,
          "done": {}, "rows": None, "verified": False, "answered": True, "kind": mode}
    state.save(st); c.emit("sheet", datasheet.describe(new, pos, warns))
    c.emit("plan", f"{len(steps)} change steps", [s["title"] for s in steps])
    _execute(st)

def resume():
    st = state.load()
    if not st: control.current.emit("say", "Nothing to resume."); return
    control.current.emit("plan", "Resuming", [s["title"] for s in st["plan"]])
    for i, s in enumerate(st["plan"]):
        if str(s["id"]) in st["done"]: control.current.emit("step_ok", st["done"][str(s["id"])], i)
    _execute(st)

def _script(s, ctx):
    c = control.current; c.checkpoint()
    try: err = pt_bridge.run_js(s["js"])
    except control.Stopped: raise
    except Exception as e: return False, str(e)
    if not err: return True, "script ok"
    c.emit("say", f"Packet Tracer reported an error: {err}. Asking the agent to repair...")
    try: ans, _ = agent.run_agent(f"{ctx}\n\nA scripted step failed.\nStep: {s['title']}\nScript:\n{s['js']}\nPacket Tracer error: {err}\n"
                             "Fix the cause (model name, port, ...) and apply the corrected step, verify with screen_text, then end with STEP_RESULT.", repair=True)
    except config.OfflineBlocked: return False, f"Packet Tracer error: {err} (automatic repair needs the AI, offline mode is on)"
    return _parse(ans)

def _execute(st):
    c = control.current; sheet = datasheet.Sheet(**st["sheet"])
    ctx = f"DATA SHEET:\n{sheet.model_dump_json(exclude={'questions'})[:6000]}\n\nLAYOUT (use these exact x,y): " + \
          ", ".join(f"{n}=({x},{y})" for n, (x, y) in st["layout"].items())
    try:
        c.checkpoint()
        for i, s in enumerate(st["plan"]):
            if str(s["id"]) in st["done"]: continue
            if c.learning and i: c.paused = True; c.once = False; c.emit("say", f"Next: {s['title']}. {s['goal']}  (press Step)")
            c.checkpoint(); c.emit("step_start", s["title"], i)
            prior = "\n".join(f"- {k}: {v}" for k, v in st["done"].items()) or "none"
            if s.get("mode") == "script": ok, why = _script(s, ctx)
            else:
              task = f"{ctx}\n\nCompleted steps:\n{prior}\n\nCURRENT STEP {s['id']}: {s['title']}\nGoal: {s['goal']}\nCheck: {s['check']}"
              ok, why = False, ""
              for attempt in range(1 + config.MAX_RETRIES):
                  if attempt: c.emit("say", f"Retry {attempt}: diagnosing and repairing...")
                  ans, _ = agent.run_agent(task + (f"\n\nPrevious attempt failed: {why}" if attempt else ""), repair=attempt > 0,
                                           role="planner" if attempt == config.MAX_RETRIES else "agent")
                  ok, why = _parse(ans)
                  if ok: break
            if not ok:
                c.emit("step_fail", why, i); c.emit("say", f"Stopped. Step failed: {why}. Fix it, then press Resume plan."); return
            st["done"][str(s["id"])] = why; state.save(st); c.emit("step_ok", why, i)
        if not st["verified"] and st.get("kind", "new") != "new": st["verified"] = True
        if not st["verified"]:
            try:
                w = pt_bridge.pt_window()
                if w: pt_bridge.focus(w); report.shot("Network topology in Packet Tracer", pt_bridge.reg(w))
            except Exception: pass
            c.emit("say", "Testing the network..."); st["rows"] = verify.run(sheet)
            if config.EVIDENCE and st.get("kind", "new") == "new":
                try:
                    outs = verify.evidence(sheet)
                    st["checklist"] = checklist.run(sheet, st["rows"], outs); c.emit("table", "Final checklist", st["checklist"])
                except control.Stopped: raise
                except Exception as e: c.emit("say", f"Could not capture all evidence: {e}")
            st["verified"] = True; state.save(st)
        if (sheet.questions or report.items()) and not st["answered"] and st.get("kind", "new") == "new":
            answers.run(sheet, st["rows"], st.get("checklist")); st["answered"] = True; state.save(st)
        if st.get("kind", "new") == "new":
            try: c.emit("say", f"Lab saved as workspace\\labs\\{save_lab(sheet)}.json. Attach it later (or say 'load lab {save_lab(sheet)}') to rebuild it without any AI.")
            except Exception: pass
        if st.get("kind", "new") == "new":
            try: c.emit("say", "Project folder: " + projects.save(sheet, st.get("doc", ""), st.get("request", "")))
            except Exception as e: c.emit("say", f"(project folder not saved: {e})")
        session.save(st["sheet"], st["layout"], st.get("kind", "new"))
        c.emit("done", "Finished. Use Save project when you are happy with the result."); state.clear()
    except control.Stopped: c.emit("say", "Stopped by user. State saved: Resume plan continues.")
    except Exception as e: c.emit("error", f"{e}")
