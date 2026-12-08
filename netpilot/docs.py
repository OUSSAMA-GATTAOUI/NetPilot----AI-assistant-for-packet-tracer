import os, base64

def _docx_text(path):
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph
    d = docx.Document(path); out = []
    for el in d.element.body.iterchildren():
        tag = el.tag.split("}")[1]
        if tag == "p": out.append(Paragraph(el, d).text)
        elif tag == "tbl":
            for row in Table(el, d).rows: out.append(" | ".join(c.text.strip() for c in row.cells))
    return "\n".join(out)

def read(path, progress=None):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".pdf":
        import fitz
        out = []; doc = fitz.open(path)
        for n, p in enumerate(doc, 1):
            t = p.get_text()
            if len(t.strip()) < 30 and p.get_images():
                from . import vision
                if progress: progress(f"Reading scanned page {n}/{len(doc)} with OCR (can take a minute)...")
                t = vision.ocr_lines(base64.b64encode(p.get_pixmap(matrix=fitz.Matrix(1.5, 1.5)).tobytes("png")).decode())
            out.append(t)
        return "\n".join(out)
    if ext == ".docx": return _docx_text(path)
    return open(path, encoding="utf-8", errors="ignore").read()

def images(path, max_images=10):
    """Pages with figures (PDF) or embedded pictures (Word) as (mime, base64). Text-only pages are skipped."""
    ext = os.path.splitext(path)[1].lower(); out = []
    if ext == ".pdf":
        import fitz
        for page in fitz.open(path):
            if len(out) >= max_images: break
            if page.get_images() or len(page.get_drawings()) > 10:
                out.append(("image/png", base64.b64encode(page.get_pixmap(matrix=fitz.Matrix(1.5, 1.5)).tobytes("png")).decode()))
    elif ext == ".docx":
        import docx
        for rel in docx.Document(path).part.rels.values():
            if "image" in rel.reltype and len(out) < max_images and rel.target_part.content_type in ("image/png", "image/jpeg"):
                out.append((rel.target_part.content_type, base64.b64encode(rel.target_part.blob).decode()))
    return out
