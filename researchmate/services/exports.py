"""Exports: one neutral report model rendered to Markdown, DOCX and PDF, plus
CSV / XLSX / BibTeX / JSON. Every file is verified readable after writing and
recorded in the ``reports`` table."""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from .. import APP_NAME, __version__
from ..context import AppContext
from ..logging_setup import get_logger
from .citation_style import to_bibtex

log = get_logger("exports")
AI_NOTE = (
    "AI-assisted draft generated locally by ResearchMate AI. It is not publication-ready: verify every claim, number and "
    "citation against the original sources before use, and follow your institution's/venue's policy on AI assistance."
)


@dataclass
class Block:
    kind: str  # heading | para | bullets | table | quote | note
    text: str = ""
    items: list[str] = field(default_factory=list)
    rows: list[list[str]] = field(default_factory=list)  # first row = header
    level: int = 2


@dataclass
class Report:
    title: str
    subtitle: str = ""
    blocks: list[Block] = field(default_factory=list)
    references: list[str] = field(default_factory=list)
    appendix: list[Block] = field(default_factory=list)
    note: str = AI_NOTE
    model: str = ""

    def h(self, text, level=2):
        self.blocks.append(Block("heading", text, level=level))

    def p(self, text):
        self.blocks.append(Block("para", text))

    def bullets(self, items):
        if items:
            self.blocks.append(Block("bullets", items=list(items)))

    def table(self, rows):
        if rows and len(rows) > 1:
            self.blocks.append(Block("table", rows=[[str(c) for c in r] for r in rows]))


def _stamp() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def _slug(s: str) -> str:
    return re.sub(r"[^a-zA-Z0-9]+", "_", s).strip("_")[:60] or "report"


def out_path(ctx: AppContext, project_id: int | None, name: str, ext: str) -> Path:
    base = ctx.settings.reports_dir / (str(project_id) if project_id else "general")
    base.mkdir(parents=True, exist_ok=True)
    return base / f"{_slug(name)}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.{ext}"


def _record(ctx: AppContext, project_id, report_type, title, path: Path, fmt, model="", prompt_version="") -> int:
    rid = ctx.db.x(
        "INSERT INTO reports(project_id, report_type, title, file_path, file_format, model_name, prompt_version) VALUES (?,?,?,?,?,?,?)",
        (project_id, report_type, title, str(path), fmt, model, prompt_version),
    )
    ctx.db.log_activity("export", f"Exported {report_type} as {fmt.upper()}: {path.name}", project_id=project_id)
    return rid


def verify_file(path: Path) -> None:
    """Re-open the file to prove it is readable. Raises on failure."""
    if not path.exists() or path.stat().st_size == 0:
        raise IOError(f"Export failed: {path} is missing or empty.")
    ext = path.suffix.lower()
    if ext == ".docx":
        from docx import Document

        Document(str(path))
    elif ext == ".pdf":
        import pymupdf

        with pymupdf.open(str(path)) as d:
            if d.page_count < 1 or not d[0].get_text().strip():
                raise IOError("Exported PDF has no readable text.")
    elif ext == ".xlsx":
        from openpyxl import load_workbook

        load_workbook(str(path), read_only=True).close()
    elif ext in (".csv", ".md", ".bib", ".json", ".txt"):
        path.read_text(encoding="utf-8")


# ------------------------------------------------------------------ renderers


def to_markdown(r: Report) -> str:
    L = [f"# {r.title}", ""]
    if r.subtitle:
        L += [f"_{r.subtitle}_", ""]
    L += [f"Generated {_stamp()} by {APP_NAME} {__version__}" + (f" · model: {r.model}" if r.model else ""), "", f"> {r.note}", ""]

    def render(blocks):
        for b in blocks:
            if b.kind == "heading":
                L.extend(["#" * min(6, b.level) + " " + b.text, ""])
            elif b.kind == "para":
                L.extend([b.text, ""])
            elif b.kind == "note":
                L.extend([f"> {b.text}", ""])
            elif b.kind == "quote":
                L.extend(["> " + b.text.replace("\n", "\n> "), ""])
            elif b.kind == "bullets":
                L.extend([f"- {i}" for i in b.items] + [""])
            elif b.kind == "table":
                esc = lambda c: str(c).replace("|", "\\|").replace("\n", "<br>")
                L.append("| " + " | ".join(esc(c) for c in b.rows[0]) + " |")
                L.append("|" + "---|" * len(b.rows[0]))
                for row in b.rows[1:]:
                    L.append("| " + " | ".join(esc(c) for c in row) + " |")
                L.append("")

    render(r.blocks)
    if r.references:
        L += ["## References", ""] + [f"- {x}" for x in r.references] + [""]
    if r.appendix:
        L += ["## Appendix — source evidence", ""]
        render(r.appendix)
    return "\n".join(L)


def to_docx(r: Report, path: Path) -> None:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt, RGBColor

    d = Document()
    st = d.styles["Normal"]
    st.font.name = "Calibri"
    st.font.size = Pt(11)
    d.add_heading(r.title, 0)
    if r.subtitle:
        d.add_paragraph(r.subtitle).italic = True
    meta = d.add_paragraph(f"Generated {_stamp()} by {APP_NAME} {__version__}" + (f" · model: {r.model}" if r.model else ""))
    meta.runs[0].font.size = Pt(9)
    note = d.add_paragraph()
    run = note.add_run(r.note)
    run.italic = True
    run.font.size = Pt(9)
    run.font.color.rgb = RGBColor(0x80, 0x30, 0x30)

    def render(blocks):
        for b in blocks:
            if b.kind == "heading":
                d.add_heading(b.text, min(b.level, 4) if b.level > 1 else 1)
            elif b.kind == "para":
                d.add_paragraph(b.text)
            elif b.kind in ("note", "quote"):
                d.add_paragraph(b.text, style="Intense Quote" if b.kind == "note" else "Quote")
            elif b.kind == "bullets":
                for i in b.items:
                    d.add_paragraph(i, style="List Bullet")
            elif b.kind == "table":
                t = d.add_table(rows=len(b.rows), cols=len(b.rows[0]))
                t.style = "Light Grid Accent 1"
                for ri, row in enumerate(b.rows):
                    for ci, c in enumerate(row):
                        cell = t.cell(ri, ci)
                        cell.text = str(c)
                        for p in cell.paragraphs:
                            for rr in p.runs:
                                rr.font.size = Pt(8.5)
                                rr.bold = ri == 0
                d.add_paragraph()

    render(r.blocks)
    if r.references:
        d.add_heading("References", 1)
        for x in r.references:
            p = d.add_paragraph(x)
            p.paragraph_format.left_indent = Pt(18)
            p.paragraph_format.first_line_indent = Pt(-18)
    if r.appendix:
        d.add_page_break()
        d.add_heading("Appendix — source evidence", 1)
        render(r.appendix)
    for s in d.sections:
        fp = s.footer.paragraphs[0]
        fp.text = f"{APP_NAME} · {r.title[:60]} · AI-assisted draft — verify before use"
        fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
        fp.runs[0].font.size = Pt(8)
    d.save(str(path))


def _pdf_font() -> tuple[str, str]:
    """Use a Unicode TrueType font when available (Windows Arial / DejaVu)."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    cands = [
        ("RM-Regular", "RM-Bold", Path("C:/Windows/Fonts/arial.ttf"), Path("C:/Windows/Fonts/arialbd.ttf")),
        ("RM-Regular", "RM-Bold", Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")),
        ("RM-Regular", "RM-Bold", Path("/Library/Fonts/Arial Unicode.ttf"), Path("/Library/Fonts/Arial Unicode.ttf")),
    ]
    for reg, bold, rp, bp in cands:
        if rp.exists() and bp.exists():
            try:
                if reg not in pdfmetrics.getRegisteredFontNames():
                    pdfmetrics.registerFont(TTFont(reg, str(rp)))
                    pdfmetrics.registerFont(TTFont(bold, str(bp)))
                return reg, bold
            except Exception:
                pass
    return "Helvetica", "Helvetica-Bold"


def to_pdf(r: Report, path: Path) -> None:
    from xml.sax.saxutils import escape

    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.platypus import LongTable, PageBreak, Paragraph, SimpleDocTemplate, Spacer, TableStyle

    reg, bold = _pdf_font()
    ss = getSampleStyleSheet()
    body = ParagraphStyle("b", parent=ss["BodyText"], fontName=reg, fontSize=10, leading=13.5)
    small = ParagraphStyle("s", parent=body, fontSize=8, leading=10)
    cellst = ParagraphStyle("c", parent=body, fontSize=7.5, leading=9.5)
    note = ParagraphStyle("n", parent=body, fontSize=8.5, textColor=colors.HexColor("#803030"), leftIndent=8, borderPadding=4)
    hs = {1: ParagraphStyle("h1", parent=ss["Heading1"], fontName=bold, fontSize=15), 2: ParagraphStyle("h2", parent=ss["Heading2"], fontName=bold, fontSize=12.5), 3: ParagraphStyle("h3", parent=ss["Heading3"], fontName=bold, fontSize=11)}
    title = ParagraphStyle("t", parent=ss["Title"], fontName=bold, fontSize=18)

    def P(t, st=body):
        return Paragraph(escape(str(t)).replace("\n", "<br/>"), st)

    story = [P(r.title, title)]
    if r.subtitle:
        story.append(P(r.subtitle, small))
    story += [P(f"Generated {_stamp()} by {APP_NAME} {__version__}" + (f" · model: {r.model}" if r.model else ""), small), Spacer(1, 6), P(r.note, note), Spacer(1, 10)]
    width = A4[0] - 4 * cm

    def render(blocks):
        for b in blocks:
            if b.kind == "heading":
                story.append(P(b.text, hs.get(min(b.level, 3), hs[3])))
            elif b.kind == "para":
                story.append(P(b.text))
                story.append(Spacer(1, 4))
            elif b.kind in ("note", "quote"):
                story.append(P(b.text, note if b.kind == "note" else small))
                story.append(Spacer(1, 4))
            elif b.kind == "bullets":
                for i in b.items:
                    story.append(P("• " + i))
                story.append(Spacer(1, 4))
            elif b.kind == "table":
                ncol = len(b.rows[0])
                data = [[P(c, cellst) for c in row] for row in b.rows]
                t = LongTable(data, colWidths=[width / ncol] * ncol, repeatRows=1)
                t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.grey), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E8EEF7")), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
                story.append(t)
                story.append(Spacer(1, 8))

    render(r.blocks)
    if r.references:
        story.append(P("References", hs[2]))
        for x in r.references:
            story.append(P(x, ParagraphStyle("ref", parent=body, leftIndent=14, firstLineIndent=-14)))
    if r.appendix:
        story.append(PageBreak())
        story.append(P("Appendix — source evidence", hs[2]))
        render(r.appendix)

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont(reg, 8)
        canvas.drawCentredString(A4[0] / 2, 1.2 * cm, f"{APP_NAME} · AI-assisted draft — verify before use · page {doc.page}")
        canvas.restoreState()

    SimpleDocTemplate(str(path), pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm, topMargin=2 * cm, bottomMargin=2 * cm, title=r.title, author=APP_NAME).build(story, onFirstPage=footer, onLaterPages=footer)


def export_report(ctx: AppContext, r: Report, fmt: str, report_type: str, project_id: int | None = None, prompt_version: str = "") -> Path:
    fmt = fmt.lower()
    path = out_path(ctx, project_id, f"{report_type}_{r.title}", fmt)
    if fmt == "md":
        path.write_text(to_markdown(r), encoding="utf-8")
    elif fmt == "docx":
        to_docx(r, path)
    elif fmt == "pdf":
        to_pdf(r, path)
    else:
        raise ValueError(f"Unsupported format {fmt}")
    verify_file(path)
    _record(ctx, project_id, report_type, r.title, path, fmt, r.model, prompt_version)
    return path


# ------------------------------------------------------------------ report builders


def chat_report(ctx: AppContext, session_id: int) -> Report:
    from .rag import session_messages

    s = ctx.db.q1("SELECT * FROM chat_sessions WHERE id=?", (session_id,))
    msgs = session_messages(ctx, session_id)
    r = Report(f"Research chat — {s['title'] if s else session_id}", "Chat transcript with validated evidence citations")
    for m in msgs:
        if m["role"] == "user":
            r.h("Q: " + m["content"], 2)
        else:
            r.p(m["content"])
            meta = m.get("meta", {})
            r.model = meta.get("model") or r.model
            if meta.get("citation_summary"):
                r.blocks.append(Block("note", "Citation check: " + meta["citation_summary"]))
            if m["citations"]:
                r.bullets([f"[{c['evidence_label']}] {c['paper_title_snapshot']}, p. {c['page_number']} — “{' '.join(c['quoted_evidence'].split())[:300]}…”" for c in m["citations"]])
    return r


def comparison_report(run: dict) -> Report:
    from .comparison import to_rows

    rows = to_rows(run)
    res = run["result"]
    r = Report(run.get("title") or "Paper comparison", "Evidence-linked comparison table", model=run.get("model_name", ""))
    from .comparison import FIELD_LABELS

    header = ["Paper"] + [FIELD_LABELS.get(f, f) for f in res["fields"]]
    table = [header] + [[row["Paper"]] + [f"{row.get(FIELD_LABELS.get(f, f), '')} ({row.get(FIELD_LABELS.get(f, f) + ' — pages', '')})".replace(" ()", "") for f in res["fields"]] for row in rows]
    r.table(table)
    ev = []
    for c in res["cells"]:
        for e in c.get("evidence", []):
            ev.append(f"{res['titles'].get(str(c['paper_id']), c['paper_id'])} — {FIELD_LABELS.get(c['field'], c['field'])}, {e['page']}: “{' '.join(e['excerpt'].split())[:300]}…”")
    r.appendix.append(Block("bullets", items=ev))
    return r


def litreview_report(run: dict) -> Report:
    res = run["result"]
    r = Report(f"Literature review draft: {res['topic']}", f"Citation style: {res['style']} · {len(res['paper_ids'])} source papers", model=run.get("model_name", ""))
    for s in res["sections"]:
        r.h(s["heading"], 2)
        r.p(s.get("text") or s.get("text_raw") or "")
        flags = []
        if s.get("unsupported_numbers"):
            flags.append("numbers to verify: " + ", ".join(s["unsupported_numbers"]))
        if s.get("uncited_sentences"):
            flags.append(f"{len(s['uncited_sentences'])} sentence(s) without citation")
        if s.get("error"):
            flags.append("error: " + s["error"])
        if flags:
            r.blocks.append(Block("note", "Verification flags — " + "; ".join(flags)))
    r.references = res.get("references", [])
    for s in res["sections"]:
        items = [f"[{e['label']}] {e['title']}, {e['page']}: “{' '.join(e['excerpt'].split())[:280]}…”" for e in s.get("evidence", []) if e.get("cited")]
        if items:
            r.appendix.append(Block("heading", s["heading"], level=3))
            r.appendix.append(Block("bullets", items=items))
    return r


def gap_report(run: dict) -> Report:
    res = run["result"]
    r = Report("Candidate research gaps (within the analysed corpus)", res.get("research_question") or "", model=run.get("model_name", ""))
    r.blocks.append(Block("note", res["scope_note"]))
    if res.get("error"):
        r.blocks.append(Block("note", "Error: " + res["error"]))
    for i, g in enumerate(res.get("gaps", []), 1):
        r.h(f"Gap {i}: {g['statement']}", 2)
        r.p(f"Why it may matter: {g['why_it_matters']}")
        r.p(f"Confidence: {g['confidence']} (supported by {g['supporting_papers']} paper(s)). Suggested validation search: “{g['validation_search']}”")
        r.bullets([f"Supporting — {e['title']}, {e['page']}: “{' '.join(e['excerpt'].split())[:250]}…”" for e in g["supporting"]])
        r.bullets([f"Counter-evidence — {e['title']}, {e['page']}: “{' '.join(e['excerpt'].split())[:250]}…”" for e in g["counter"]])
    if res.get("rejected"):
        r.h("Rejected suggestions (no valid evidence)", 2)
        r.bullets([g["statement"] for g in res["rejected"]])
    cov = res.get("coverage", {})
    if cov:
        r.h("Coverage by dimension", 2)
        r.table([["Dimension", "Papers with a matching passage"]] + [[k, ", ".join(str(x) for x in v) or "none"] for k, v in cov.items()])
    return r


def manuscript_report(run: dict) -> Report:
    res = run["result"]
    r = Report(f"Manuscript review: {res['title']}", "Reviewer-style report", model=run.get("model_name", ""))
    r.blocks.append(Block("note", res["disclaimer"]))
    if res.get("venue_scope"):
        r.p("Target venue scope/requirements considered: " + res["venue_scope"])
    if res.get("summary"):
        r.h("Summary of the claimed contribution", 2)
        r.p(res["summary"])
    if res.get("strengths"):
        r.h("Strengths", 2)
        r.bullets(res["strengths"])
    for sev, label in (("major", "Major concerns"), ("minor", "Minor concerns")):
        fs = [f for f in res["findings"] if f["severity"] == sev]
        if fs:
            r.h(label, 2)
            r.table([["Area", "Location", "Observation", "Suggestion", "Source"]] + [[f["category"], f["location"], f["message"], f["suggestion"], "automatic check" if f["source"] == "check" else "local model"] for f in fs])
    if res.get("questions"):
        r.h("Questions for the authors", 2)
        r.bullets(res["questions"])
    r.h("Revision checklist", 2)
    r.bullets(["☐ " + c for c in res["checklist"]])
    if res.get("errors"):
        r.blocks.append(Block("note", "Some model steps failed: " + "; ".join(res["errors"])))
    return r


# ------------------------------------------------------------------ tabular / bib


def export_papers_csv(ctx: AppContext, papers: list[dict], project_id: int | None = None) -> Path:
    path = out_path(ctx, project_id, "paper_metadata", "csv")
    cols = ["id", "title", "authors", "publication_year", "venue", "doi", "url", "keywords", "tags", "file_name", "source_type", "full_text_available", "processing_status", "extraction_quality", "metadata_reviewed", "created_at"]
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for p in papers:
            w.writerow(["; ".join(p.get(c) or []) if c in ("authors", "keywords", "tags") else p.get(c, "") for c in cols])
    verify_file(path)
    _record(ctx, project_id, "paper_metadata", "Paper metadata", path, "csv")
    return path


def export_bibtex(ctx: AppContext, papers: list[dict], project_id: int | None = None) -> Path:
    path = out_path(ctx, project_id, "references", "bib")
    path.write_text(to_bibtex(papers), encoding="utf-8")
    verify_file(path)
    _record(ctx, project_id, "bibtex", "References", path, "bib")
    return path


def export_comparison(ctx: AppContext, run: dict, fmt: str, project_id: int | None = None) -> Path:
    from .comparison import FIELD_LABELS, STATUS_LABELS

    res = run["result"]
    long_rows = [["Paper ID", "Paper", "Field", "Value", "Status", "Source pages", "Evidence excerpt", "Note"]]
    for c in res["cells"]:
        long_rows.append(
            [
                c["paper_id"],
                res["titles"].get(str(c["paper_id"]), ""),
                FIELD_LABELS.get(c["field"], c["field"]),
                c["value"] if c["value"] else f"[{STATUS_LABELS.get(c['status'], c['status'])}]",
                STATUS_LABELS.get(c["status"], c["status"]),
                "; ".join(e["page"] for e in c.get("evidence", [])),
                " | ".join(" ".join(e["excerpt"].split())[:300] for e in c.get("evidence", [])),
                c.get("note", ""),
            ]
        )
    path = out_path(ctx, project_id, "comparison", fmt)
    if fmt == "csv":
        with path.open("w", newline="", encoding="utf-8-sig") as f:
            csv.writer(f).writerows(long_rows)
    elif fmt == "xlsx":
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font, PatternFill

        wb = Workbook()
        ws = wb.active
        ws.title = "Comparison"
        header = ["Paper"] + [FIELD_LABELS.get(f, f) for f in res["fields"]]
        ws.append(header)
        miss = PatternFill("solid", fgColor="FFF2CC")
        for pid in res["paper_ids"]:
            row = [res["titles"].get(str(pid), str(pid))]
            for f in res["fields"]:
                c = next((c for c in res["cells"] if c["paper_id"] == pid and c["field"] == f), None)
                if not c:
                    row.append("")
                    continue
                pages = "; ".join(e["page"] for e in c.get("evidence", []))
                row.append((c["value"] + (f" ({pages})" if pages else "")) if c["value"] else f"[{STATUS_LABELS.get(c['status'], c['status'])}]")
            ws.append(row)
        for r_ in ws.iter_rows(min_row=2):
            for cell in r_:
                cell.alignment = Alignment(wrap_text=True, vertical="top")
                if isinstance(cell.value, str) and cell.value.startswith("["):
                    cell.fill = miss
        ws2 = wb.create_sheet("Evidence")
        for r_ in long_rows:
            ws2.append(r_)
        for sh in (ws, ws2):
            sh.freeze_panes = "A2"
            for c in sh[1]:
                c.font = Font(bold=True)
            for col in sh.columns:
                sh.column_dimensions[col[0].column_letter].width = 32
        ws3 = wb.create_sheet("About")
        ws3.append(["Generated", _stamp()])
        ws3.append(["Model", run.get("model_name", "")])
        ws3.append(["Note", AI_NOTE])
        ws3.append(["Legend", "Values in [brackets] are status labels, not data: missing or uncertain values are never guessed."])
        wb.save(str(path))
    else:
        raise ValueError("fmt must be csv or xlsx")
    verify_file(path)
    _record(ctx, project_id, "comparison", run.get("title") or "Comparison", path, fmt, run.get("model_name", ""))
    return path


def export_notes_md(ctx: AppContext, project_id: int | None = None) -> Path:
    from .library import get_paper, get_project, list_notes

    L = ["# Research notes", "", f"Exported {_stamp()}", ""]
    if project_id:
        proj = get_project(ctx, project_id) or {}
        L += [f"## Project: {proj.get('name', project_id)}", ""]
        for n in list_notes(ctx, project_id=project_id):
            L += [f"- ({n['created_at']}) {n['content']}"]
        pids = [r[0] for r in ctx.db.q("SELECT paper_id FROM project_papers WHERE project_id=?", (project_id,))]
    else:
        pids = [r[0] for r in ctx.db.q("SELECT id FROM papers")]
    for pid in pids:
        p = get_paper(ctx, pid) or {}
        notes = list_notes(ctx, paper_id=pid)
        if notes or p.get("notes"):
            L += ["", f"## {p.get('title', pid)}", ""]
            if p.get("notes"):
                L += [p["notes"], ""]
            L += [f"- ({n['created_at']}) {n['content']}" for n in notes]
    path = out_path(ctx, project_id, "notes", "md")
    path.write_text("\n".join(L) + "\n", encoding="utf-8")
    verify_file(path)
    _record(ctx, project_id, "notes", "Research notes", path, "md")
    return path


def list_reports(ctx: AppContext, project_id: int | None = None) -> list[dict]:
    if project_id:
        rows = ctx.db.q("SELECT * FROM reports WHERE project_id=? ORDER BY id DESC", (project_id,))
    else:
        rows = ctx.db.q("SELECT * FROM reports ORDER BY id DESC")
    out = []
    for r in rows:
        d = dict(r)
        d["exists"] = Path(d["file_path"]).exists() if d["file_path"] else False
        out.append(d)
    return out
