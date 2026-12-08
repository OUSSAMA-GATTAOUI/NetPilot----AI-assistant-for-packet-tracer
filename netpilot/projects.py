"""One folder per TP: workspace/projects/<name>/ with the data sheet, commands, diagram, screenshots and report. Also feeds the training dataset."""
import shutil, re, json, time
from . import config, dryrun, report

def save(sheet, doc_text="", request=""):
    name = config.slug(sheet.title or time.strftime("lab_%Y%m%d_%H%M"))
    d = config.WORKSPACE / "projects" / name; d.mkdir(parents=True, exist_ok=True)
    (d / "sheet.json").write_text(sheet.model_dump_json(indent=1, exclude={"analysis"}), encoding="utf-8")
    (d / "commands.txt").write_text(dryrun.commands_text(sheet), encoding="utf-8")
    for f in ("diagram.png", "answers.docx"):
        if (config.WORKSPACE / f).exists(): shutil.copy(config.WORKSPACE / f, d / f)
    if report.D.exists():
        (d / "shots").mkdir(exist_ok=True)
        for f in report.D.glob("*.png"): shutil.copy(f, d / "shots" / f.name)
    ds = config.WORKSPACE / "dataset"; ds.mkdir(exist_ok=True)
    rec = {"name": name, "request": request, "document": doc_text[:30000], "sheet": json.loads(sheet.model_dump_json(exclude={"analysis"}))}
    with open(ds / "pairs.jsonl", "a", encoding="utf-8") as fh: fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    shots = sorted(report.D.glob("*topology*.png")) if report.D.exists() else []
    if shots: (ds / "images").mkdir(exist_ok=True); shutil.copy(shots[0], ds / "images" / f"{name}.png"); (ds / "images" / f"{name}.json").write_text(json.dumps(rec["sheet"]), encoding="utf-8")
    return str(d)
