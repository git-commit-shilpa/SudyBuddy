"""Build small but realistic PDF / PPTX / DOCX files in memory for tests."""

from __future__ import annotations

import io

from docx import Document
from pptx import Presentation

PAGES = [
    ("Photosynthesis overview",
     "Photosynthesis is the process by which green plants convert light energy into chemical energy. "
     "It takes place in the chloroplasts, which contain the pigment chlorophyll. The overall reaction "
     "uses carbon dioxide and water to produce glucose and oxygen."),
    ("Light reactions",
     "The light-dependent reactions occur in the thylakoid membranes of the chloroplast. Chlorophyll "
     "absorbs sunlight and splits water molecules, releasing oxygen. These reactions produce ATP and "
     "NADPH, which carry energy to the next stage."),
    ("Calvin cycle",
     "The Calvin cycle takes place in the stroma of the chloroplast. It uses ATP and NADPH from the "
     "light reactions to fix carbon dioxide into glucose. The enzyme RuBisCO catalyses the first step "
     "of carbon fixation."),
]


def make_pdf(pages: list[str], blank_pages: tuple[int, ...] = ()) -> bytes:
    """Hand-built minimal PDF with one text line per row on each page."""
    objs: list[bytes] = []

    def add(b: bytes) -> int:
        objs.append(b)
        return len(objs)

    add(b"<< /Type /Catalog /Pages 2 0 R >>")
    add(b"")  # pages placeholder
    font = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    kids = []
    for i, text in enumerate(pages, start=1):
        if i in blank_pages:
            stream = b""
        else:
            lines, line = [], ""
            for w in text.split():
                if len(line) + len(w) > 70:
                    lines.append(line)
                    line = ""
                line += w + " "
            lines.append(line)
            body = ["BT /F1 11 Tf 40 780 Td 14 TL"]
            for ln in lines:
                esc = ln.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
                body.append(f"({esc}) Tj T*")
            body.append("ET")
            stream = "\n".join(body).encode("latin-1", "replace")
        c = add(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
        p = add(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {c} 0 R "
            f"/Resources << /Font << /F1 {font} 0 R >> >> >>".encode()
        )
        kids.append(p)
    objs[1] = f"<< /Type /Pages /Kids [{' '.join(f'{k} 0 R' for k in kids)}] /Count {len(kids)} >>".encode()
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for i, o in enumerate(objs, start=1):
        offsets.append(out.tell())
        out.write(f"{i} 0 obj\n".encode() + o + b"\nendobj\n")
    xref = out.tell()
    out.write(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode())
    for off in offsets:
        out.write(f"{off:010d} 00000 n \n".encode())
    out.write(f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode())
    return out.getvalue()


def sample_pdf(blank: tuple[int, ...] = ()) -> bytes:
    return make_pdf([t for _, t in PAGES] + ["", ""][: len(blank)], blank_pages=blank)


def sample_pptx(with_blank: bool = False) -> bytes:
    prs = Presentation()
    for title, body in PAGES:
        s = prs.slides.add_slide(prs.slide_layouts[1])
        s.shapes.title.text = title
        s.placeholders[1].text = body
        s.notes_slide.notes_text_frame.text = f"Remember: {title.lower()} is examinable."
    if with_blank:
        prs.slides.add_slide(prs.slide_layouts[6])
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def sample_docx(headings: bool = True) -> bytes:
    d = Document()
    for title, body in PAGES:
        if headings:
            d.add_heading(title, level=1)
        d.add_paragraph(body)
    t = d.add_table(rows=1, cols=2)
    t.rows[0].cells[0].text = "ATP"
    t.rows[0].cells[1].text = "Energy currency of the cell"
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()
