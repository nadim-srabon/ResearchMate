"""Projects, papers, tags, notes and the ingestion pipeline.

Ingestion: validate -> hash -> duplicate check -> store original (immutable)
-> extract pages -> quality/OCR -> metadata -> chunk -> embed -> index -> indexed.
A paper is only marked ``indexed`` if every stage succeeded.
"""

from __future__ import annotations

import json
import os
import shutil
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from ..context import AppContext
from ..logging_setup import get_logger, short
from . import pdf_ingest
from .chunking import chunk_pages
from .pdf_ingest import IngestError

log = get_logger("library")

STATUSES = ["uploaded", "extracting", "needs_ocr", "indexing", "indexed", "failed", "metadata_only"]
Progress = Callable[[str, float], None]


def _noop(msg: str, frac: float) -> None:  # pragma: no cover
    pass


# =========================================================================== projects


def create_project(ctx: AppContext, name: str, description: str = "", research_question: str = "", tags: list[str] | None = None) -> int:
    name = (name or "").strip()
    if not name:
        raise ValueError("Project name is required.")
    pid = ctx.db.x("INSERT INTO projects(name, description, research_question) VALUES (?,?,?)", (name, description.strip(), research_question.strip()))
    if tags:
        set_project_tags(ctx, pid, tags)
    ctx.db.log_activity("project", f"Created project '{name}'", project_id=pid)
    return pid


def update_project(ctx: AppContext, project_id: int, **fields) -> None:
    allowed = {"name", "description", "research_question", "archived"}
    sets = {k: v for k, v in fields.items() if k in allowed}
    if "name" in sets and not str(sets["name"]).strip():
        raise ValueError("Project name is required.")
    if sets:
        cols = ", ".join(f"{k}=?" for k in sets)
        ctx.db.x(f"UPDATE projects SET {cols}, updated_at=datetime('now') WHERE id=?", (*sets.values(), project_id))
        ctx.db.log_activity("project", f"Updated project #{project_id}: {', '.join(sets)}", project_id=project_id)


def list_projects(ctx: AppContext, include_archived: bool = False) -> list[dict]:
    rows = ctx.db.q(
        """SELECT p.*, (SELECT COUNT(*) FROM project_papers pp WHERE pp.project_id=p.id) AS paper_count
           FROM projects p WHERE (? OR archived=0) ORDER BY p.updated_at DESC, p.id DESC""",
        (1 if include_archived else 0,),
    )
    return [dict(r) for r in rows]


def get_project(ctx: AppContext, project_id: int) -> dict | None:
    r = ctx.db.q1("SELECT * FROM projects WHERE id=?", (project_id,))
    if not r:
        return None
    d = dict(r)
    d["tags"] = [t["name"] for t in ctx.db.q("SELECT t.name FROM tags t JOIN project_tags pt ON pt.tag_id=t.id WHERE pt.project_id=? ORDER BY t.name", (project_id,))]
    return d


def project_paper_ids(ctx: AppContext, project_id: int) -> list[int]:
    return [r[0] for r in ctx.db.q("SELECT paper_id FROM project_papers WHERE project_id=? ORDER BY paper_id", (project_id,))]


def delete_project_impact(ctx: AppContext, project_id: int) -> dict:
    """Describe what each delete mode would affect (shown before confirmation)."""
    pids = project_paper_ids(ctx, project_id)
    exclusive = [
        p for p in pids if ctx.db.q1("SELECT COUNT(*) FROM project_papers WHERE paper_id=? AND project_id<>?", (p, project_id))[0] == 0
    ]
    sessions = ctx.db.q1("SELECT COUNT(*) FROM chat_sessions WHERE project_id=?", (project_id,))[0]
    return {"papers_in_project": len(pids), "papers_only_in_this_project": len(exclusive), "exclusive_paper_ids": exclusive, "chat_sessions": sessions}


def delete_project(ctx: AppContext, project_id: int, mode: str = "detach", delete_files: bool = False) -> dict:
    """mode: 'archive' | 'detach' (delete project, keep papers in library) |
    'delete_papers' (also delete papers that belong to no other project)."""
    if mode == "archive":
        update_project(ctx, project_id, archived=1)
        return {"archived": True}
    impact = delete_project_impact(ctx, project_id)
    name = (get_project(ctx, project_id) or {}).get("name", project_id)
    deleted_papers = 0
    if mode == "delete_papers":
        for pid in impact["exclusive_paper_ids"]:
            delete_paper(ctx, pid, delete_file=delete_files)
            deleted_papers += 1
    elif mode != "detach":
        raise ValueError("mode must be archive, detach or delete_papers")
    ctx.db.x("DELETE FROM projects WHERE id=?", (project_id,))
    ctx.db.log_activity("project", f"Deleted project '{name}' (mode={mode}, papers deleted={deleted_papers})")
    return {"deleted": True, "papers_deleted": deleted_papers}


def assign_papers(ctx: AppContext, project_id: int, paper_ids: list[int]) -> None:
    with ctx.db.tx() as c:
        for pid in paper_ids:
            c.execute("INSERT OR IGNORE INTO project_papers(project_id, paper_id) VALUES (?,?)", (project_id, pid))
        c.execute("UPDATE projects SET updated_at=datetime('now') WHERE id=?", (project_id,))


def unassign_papers(ctx: AppContext, project_id: int, paper_ids: list[int]) -> None:
    with ctx.db.tx() as c:
        for pid in paper_ids:
            c.execute("DELETE FROM project_papers WHERE project_id=? AND paper_id=?", (project_id, pid))


# =========================================================================== tags & notes


def _tag_id(c, name: str) -> int:
    c.execute("INSERT OR IGNORE INTO tags(name) VALUES (?)", (name,))
    return c.execute("SELECT id FROM tags WHERE name=?", (name,)).fetchone()[0]


def _clean_tags(tags: list[str]) -> list[str]:
    seen, out = set(), []
    for t in tags:
        t = " ".join(str(t).split())[:50]
        if t and t.lower() not in seen:
            seen.add(t.lower())
            out.append(t)
    return out


def set_paper_tags(ctx: AppContext, paper_id: int, tags: list[str]) -> None:
    with ctx.db.tx() as c:
        c.execute("DELETE FROM paper_tags WHERE paper_id=?", (paper_id,))
        for t in _clean_tags(tags):
            c.execute("INSERT OR IGNORE INTO paper_tags(paper_id, tag_id) VALUES (?,?)", (paper_id, _tag_id(c, t)))


def set_project_tags(ctx: AppContext, project_id: int, tags: list[str]) -> None:
    with ctx.db.tx() as c:
        c.execute("DELETE FROM project_tags WHERE project_id=?", (project_id,))
        for t in _clean_tags(tags):
            c.execute("INSERT OR IGNORE INTO project_tags(project_id, tag_id) VALUES (?,?)", (project_id, _tag_id(c, t)))


def all_tags(ctx: AppContext) -> list[str]:
    return [r[0] for r in ctx.db.q("SELECT name FROM tags ORDER BY name")]


def add_note(ctx: AppContext, content: str, paper_id: int | None = None, project_id: int | None = None) -> int:
    if not content.strip():
        raise ValueError("Note is empty.")
    return ctx.db.x("INSERT INTO notes(paper_id, project_id, content) VALUES (?,?,?)", (paper_id, project_id, content.strip()))


def list_notes(ctx: AppContext, paper_id: int | None = None, project_id: int | None = None) -> list[dict]:
    if paper_id is not None:
        rows = ctx.db.q("SELECT * FROM notes WHERE paper_id=? ORDER BY created_at DESC", (paper_id,))
    elif project_id is not None:
        rows = ctx.db.q("SELECT * FROM notes WHERE project_id=? ORDER BY created_at DESC", (project_id,))
    else:
        rows = ctx.db.q("SELECT * FROM notes ORDER BY created_at DESC")
    return [dict(r) for r in rows]


def delete_note(ctx: AppContext, note_id: int) -> None:
    ctx.db.x("DELETE FROM notes WHERE id=?", (note_id,))


# =========================================================================== papers


def paper_dict(row) -> dict:
    d = dict(row)
    d["authors"] = json.loads(d.pop("authors_json") or "[]")
    d["keywords"] = json.loads(d.pop("keywords_json") or "[]")
    d["metadata_source"] = json.loads(d.pop("metadata_source_json") or "{}")
    return d


def get_paper(ctx: AppContext, paper_id: int) -> dict | None:
    r = ctx.db.q1("SELECT * FROM papers WHERE id=?", (paper_id,))
    if not r:
        return None
    d = paper_dict(r)
    d["tags"] = [t[0] for t in ctx.db.q("SELECT t.name FROM tags t JOIN paper_tags pt ON pt.tag_id=t.id WHERE pt.paper_id=? ORDER BY t.name", (paper_id,))]
    d["project_ids"] = [t[0] for t in ctx.db.q("SELECT project_id FROM project_papers WHERE paper_id=?", (paper_id,))]
    return d


def list_papers(
    ctx: AppContext,
    project_id: int | None = None,
    search: str = "",
    year: int | None = None,
    tag: str | None = None,
    status: str | None = None,
) -> list[dict]:
    sql = "SELECT p.* FROM papers p WHERE 1=1"
    params: list = []
    if project_id:
        sql += " AND p.id IN (SELECT paper_id FROM project_papers WHERE project_id=?)"
        params.append(project_id)
    if search:
        sql += " AND (p.title LIKE ? OR p.authors_json LIKE ? OR p.abstract LIKE ? OR p.file_name LIKE ? OR p.doi LIKE ? OR p.keywords_json LIKE ?)"
        params += [f"%{search}%"] * 6
    if year:
        sql += " AND p.publication_year=?"
        params.append(year)
    if tag:
        sql += " AND p.id IN (SELECT pt.paper_id FROM paper_tags pt JOIN tags t ON t.id=pt.tag_id WHERE t.name=?)"
        params.append(tag)
    if status:
        sql += " AND p.processing_status=?"
        params.append(status)
    sql += " ORDER BY p.created_at DESC, p.id DESC"
    out = []
    for r in ctx.db.q(sql, params):
        d = paper_dict(r)
        d["tags"] = [t[0] for t in ctx.db.q("SELECT t.name FROM tags t JOIN paper_tags pt ON pt.tag_id=t.id WHERE pt.paper_id=?", (d["id"],))]
        out.append(d)
    return out


def update_paper_metadata(ctx: AppContext, paper_id: int, **fields) -> None:
    allowed = {"title", "authors", "abstract", "publication_year", "venue", "doi", "url", "keywords", "notes", "metadata_reviewed"}
    sets: dict = {}
    src = json.loads((ctx.db.q1("SELECT metadata_source_json FROM papers WHERE id=?", (paper_id,)) or ["{}"])[0] or "{}")
    for k, v in fields.items():
        if k not in allowed:
            continue
        if k == "authors":
            sets["authors_json"] = json.dumps([a.strip() for a in (v or []) if a and a.strip()])
            src["authors"] = "user"
        elif k == "keywords":
            sets["keywords_json"] = json.dumps([a.strip() for a in (v or []) if a and a.strip()])
            src["keywords"] = "user"
        elif k == "publication_year":
            sets[k] = int(v) if v not in (None, "", 0) else None
            src[k] = "user"
        elif k == "doi":
            sets[k] = (v or "").strip().lower() or None
            src[k] = "user"
        else:
            sets[k] = v
            if k in ("title", "abstract", "venue", "url"):
                src[k] = "user"
    if not sets:
        return
    sets["metadata_source_json"] = json.dumps(src)
    cols = ", ".join(f"{k}=?" for k in sets)
    ctx.db.x(f"UPDATE papers SET {cols}, updated_at=datetime('now') WHERE id=?", (*sets.values(), paper_id))


def find_duplicates(ctx: AppContext, file_hash: str | None = None, doi: str | None = None, exclude_id: int | None = None) -> list[dict]:
    rows = []
    if file_hash:
        rows += ctx.db.q("SELECT id, title, file_name, 'identical file (SHA-256)' AS reason FROM papers WHERE file_hash=? AND id IS NOT ?", (file_hash, exclude_id))
    if doi:
        rows += ctx.db.q("SELECT id, title, file_name, 'same DOI' AS reason FROM papers WHERE lower(doi)=lower(?) AND id IS NOT ?", (doi, exclude_id))
    seen, out = set(), []
    for r in rows:
        if r["id"] not in seen:
            seen.add(r["id"])
            out.append(dict(r))
    return out


@dataclass
class IngestOutcome:
    status: str  # indexed | duplicate | failed | needs_ocr | rejected
    paper_id: int | None = None
    message: str = ""
    duplicates: list | None = None


def _make_readonly(path: Path) -> None:
    try:
        os.chmod(path, stat.S_IREAD | stat.S_IRGRP | stat.S_IROTH)
    except OSError:
        pass


def ingest_pdf(
    ctx: AppContext,
    data: bytes,
    file_name: str,
    project_id: int | None = None,
    allow_duplicate: bool = False,
    progress: Progress | None = None,
    source_type: str = "upload",
    source_provider: str = "",
    existing_paper_id: int | None = None,
) -> IngestOutcome:
    """Full pipeline for one PDF. ``existing_paper_id`` attaches full text to a
    metadata-only record (academic discovery)."""
    progress = progress or _noop
    s = ctx.settings
    file_name = pdf_ingest.sanitize_filename(file_name)
    progress("Validating", 0.02)
    try:
        doc = pdf_ingest.validate_pdf_bytes(data, s.max_upload_mb)
    except IngestError as e:
        log.info("rejected upload %s: %s", short(file_name, 60), e)
        return IngestOutcome("rejected", message=str(e))

    file_hash = pdf_ingest.sha256_bytes(data)
    dups = find_duplicates(ctx, file_hash=file_hash, exclude_id=existing_paper_id)
    if dups and not allow_duplicate:
        doc.close()
        return IngestOutcome("duplicate", paper_id=dups[0]["id"], message="This file is already in the library.", duplicates=dups)

    # --- create / update record and store the immutable original
    if existing_paper_id:
        paper_id = existing_paper_id
        ctx.db.x(
            "UPDATE papers SET file_name=?, file_hash=?, file_size=?, page_count=?, processing_status='uploaded', updated_at=datetime('now') WHERE id=?",
            (file_name, file_hash, len(data), doc.page_count, paper_id),
        )
    else:
        paper_id = ctx.db.x(
            "INSERT INTO papers(file_name, file_hash, file_size, page_count, source_type, source_provider, processing_status, duplicate_of) VALUES (?,?,?,?,?,?, 'uploaded', ?)",
            (file_name, file_hash, len(data), doc.page_count, source_type, source_provider, dups[0]["id"] if dups else None),
        )
    if project_id:
        assign_papers(ctx, project_id, [paper_id])
    dest_dir = s.papers_dir / str(paper_id)
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / "original.pdf"
    try:
        if not dest.exists():
            dest.write_bytes(data)
            _make_readonly(dest)
    except OSError as e:
        doc.close()
        _fail(ctx, paper_id, f"Could not save the file (disk full or no permission?): {e}")
        return IngestOutcome("failed", paper_id, f"Could not save the file: {e}")
    ctx.db.x("UPDATE papers SET stored_file_path=? WHERE id=?", (str(dest.relative_to(s.data_dir)), paper_id))
    ctx.db.log_activity("paper", f"Uploaded '{file_name}'", project_id=project_id, paper_id=paper_id)

    try:
        return _process(ctx, paper_id, doc, progress)
    finally:
        doc.close()


def _fail(ctx: AppContext, paper_id: int, message: str) -> None:
    ctx.db.x("UPDATE papers SET processing_status='failed', processing_error=?, updated_at=datetime('now') WHERE id=?", (message, paper_id))
    ctx.db.log_activity("error", f"Paper #{paper_id} failed: {message[:200]}", paper_id=paper_id)
    log.warning("paper %s failed: %s", paper_id, message[:300])


def _process(ctx: AppContext, paper_id: int, doc, progress: Progress) -> IngestOutcome:
    s = ctx.settings
    try:
        progress("Extracting text page by page", 0.1)
        ctx.db.x("UPDATE papers SET processing_status='extracting', processing_error='' WHERE id=?", (paper_id,))
        ex = pdf_ingest.extract_pages(doc, ocr=s.ocr_enabled, ocr_language=s.ocr_language)
        with ctx.db.tx() as c:
            c.execute("DELETE FROM paper_pages WHERE paper_id=?", (paper_id,))
            for p in ex.pages:
                c.execute(
                    "INSERT INTO paper_pages(paper_id, page_number, extracted_text, char_count, has_images, extraction_status, is_ocr) VALUES (?,?,?,?,?,?,?)",
                    (paper_id, p.page_number, p.text, p.char_count, int(p.has_images), p.status, int(p.is_ocr)),
                )
            c.execute("UPDATE papers SET extraction_quality=?, page_count=? WHERE id=?", (ex.quality, len(ex.pages), paper_id))

        # --- metadata (only fills fields the user has not already set)
        progress("Extracting candidate metadata", 0.3)
        meta, src = pdf_ingest.extract_metadata(ex)
        cur = get_paper(ctx, paper_id) or {}
        fill = {}
        for k in ("title", "abstract", "publication_year", "doi", "venue"):
            if meta.get(k) and not cur.get(k):
                fill[k] = meta[k]
        for k in ("authors", "keywords"):
            if meta.get(k) and not cur.get(k):
                fill[k] = meta[k]
        if not cur.get("title") and not fill.get("title"):
            fill["title"] = Path(cur.get("file_name") or "Untitled").stem.replace("_", " ")
            src["title"] = "file name (no title detected)"
        if fill:
            update_paper_metadata(ctx, paper_id, **fill)
            merged = {**(cur.get("metadata_source") or {}), **{k: v for k, v in src.items() if k in fill}}
            ctx.db.x("UPDATE papers SET metadata_source_json=? WHERE id=?", (json.dumps(merged), paper_id))
        if fill.get("doi"):
            dd = find_duplicates(ctx, doi=fill["doi"], exclude_id=paper_id)
            if dd:
                ctx.db.x("UPDATE papers SET duplicate_of=? WHERE id=? AND duplicate_of IS NULL", (dd[0]["id"], paper_id))

        if ex.quality == "poor" or ex.needs_ocr:
            msg = "Little or no text could be extracted — this looks like a scanned PDF. "
            msg += "Enable OCR in Settings (requires Tesseract) and reprocess." if not s.ocr_enabled else "OCR did not produce usable text; check Tesseract language data."
            ctx.db.x("UPDATE papers SET processing_status='needs_ocr', processing_error=?, full_text_available=0 WHERE id=?", (msg, paper_id))
            return IngestOutcome("needs_ocr", paper_id, msg)

        return index_paper(ctx, paper_id, progress)
    except Exception as e:  # any stage failure -> failed (never 'indexed')
        log.exception("processing paper %s", paper_id)
        _fail(ctx, paper_id, f"{type(e).__name__}: {e}")
        return IngestOutcome("failed", paper_id, f"Processing failed: {type(e).__name__}: {e}")


def index_paper(ctx: AppContext, paper_id: int, progress: Progress | None = None) -> IngestOutcome:
    """(Re)chunk, embed and index a paper from its stored page text."""
    progress = progress or _noop
    s = ctx.settings
    try:
        ctx.db.x("UPDATE papers SET processing_status='indexing' WHERE id=?", (paper_id,))
        pages = ctx.db.q("SELECT page_number, extracted_text, is_ocr FROM paper_pages WHERE paper_id=? ORDER BY page_number", (paper_id,))
        if not pages:
            raise IngestError("No extracted pages — reprocess the PDF.")
        progress("Chunking (section- and page-aware)", 0.45)
        chunks = chunk_pages(
            [(r["page_number"], r["extracted_text"]) for r in pages],
            s.chunk_words,
            s.chunk_overlap_words,
            ocr_pages={r["page_number"] for r in pages if r["is_ocr"]},
        )
        if not chunks:
            raise IngestError("Text extraction produced no usable chunks.")

        # remove previous index for this paper (re-index), keep original PDF
        ctx.vectors.delete_paper(paper_id)
        with ctx.db.tx() as c:
            c.execute("DELETE FROM chunks WHERE paper_id=?", (paper_id,))
            ids = []
            for ch in chunks:
                cur = c.execute(
                    "INSERT INTO chunks(paper_id, chunk_index, page_start, page_end, section_name, chunk_text, is_references, is_ocr, embedding_model) VALUES (?,?,?,?,?,?,?,?,?)",
                    (paper_id, ch.chunk_index, ch.page_start, ch.page_end, ch.section_name, ch.text, int(ch.is_references), int(ch.is_ocr), s.embedding_id),
                )
                ids.append(cur.lastrowid)
            c.executemany("UPDATE chunks SET vector_id=? WHERE id=?", [(f"c{i}", i) for i in ids])

        progress(f"Embedding {len(chunks)} chunks locally", 0.6)
        vecs = ctx.embedder.embed([ch.text for ch in chunks])
        progress("Writing vectors to ChromaDB", 0.9)
        ctx.vectors.add(
            ids=[f"c{i}" for i in ids],
            embeddings=vecs,
            metadatas=[
                {
                    "chunk_id": i,
                    "paper_id": int(paper_id),
                    "page_start": ch.page_start,
                    "page_end": ch.page_end,
                    "section_name": ch.section_name[:100],
                    "is_references": bool(ch.is_references),
                    "embedding_id": s.embedding_id,
                }
                for i, ch in zip(ids, chunks)
            ],
        )
        stored = ctx.vectors.count_paper(paper_id)
        if stored != len(ids):
            raise RuntimeError(f"Vector count mismatch ({stored} stored, {len(ids)} expected).")
        ctx.db.x(
            "UPDATE papers SET processing_status='indexed', processing_error='', full_text_available=1, embedding_id=?, updated_at=datetime('now') WHERE id=?",
            (s.embedding_id, paper_id),
        )
        ctx.db.log_activity("paper", f"Indexed paper #{paper_id} ({len(chunks)} chunks)", paper_id=paper_id)
        progress("Indexed", 1.0)
        return IngestOutcome("indexed", paper_id, f"Indexed {len(chunks)} chunks from {len(pages)} pages.")
    except Exception as e:
        log.exception("indexing paper %s", paper_id)
        _fail(ctx, paper_id, f"Indexing failed: {type(e).__name__}: {e}")
        return IngestOutcome("failed", paper_id, f"Indexing failed: {type(e).__name__}: {e}")


def reprocess_paper(ctx: AppContext, paper_id: int, progress: Progress | None = None) -> IngestOutcome:
    """Re-extract from the stored original (e.g. after enabling OCR)."""
    import pymupdf

    p = get_paper(ctx, paper_id)
    if not p or not p.get("stored_file_path"):
        return IngestOutcome("failed", paper_id, "No stored PDF for this paper.")
    path = ctx.settings.data_dir / p["stored_file_path"]
    if not path.exists():
        _fail(ctx, paper_id, "Original PDF file is missing from the data directory.")
        return IngestOutcome("failed", paper_id, "Original PDF file is missing.")
    doc = pymupdf.open(str(path))
    try:
        return _process(ctx, paper_id, doc, progress or _noop)
    finally:
        doc.close()


def paper_file_path(ctx: AppContext, paper: dict) -> Path | None:
    if not paper.get("stored_file_path"):
        return None
    p = (ctx.settings.data_dir / paper["stored_file_path"]).resolve()
    # path traversal guard: stored path must stay inside the data dir
    if ctx.settings.data_dir.resolve() not in p.parents:
        return None
    return p if p.exists() else None


def delete_paper(ctx: AppContext, paper_id: int, delete_file: bool = False) -> None:
    """Delete a paper's records, chunks, vectors, pages and tags.

    Citations in saved chats/reports keep their text snapshot (paper link set NULL).
    The original PDF is moved to ``orphaned_files/`` unless ``delete_file`` is True.
    """
    p = get_paper(ctx, paper_id)
    if not p:
        return
    ctx.vectors.delete_paper(paper_id)
    with ctx.db.tx() as c:
        c.execute("DELETE FROM papers WHERE id=?", (paper_id,))
    folder = ctx.settings.papers_dir / str(paper_id)
    if folder.exists():
        if delete_file:
            for f in folder.glob("*"):
                os.chmod(f, stat.S_IWRITE | stat.S_IREAD)
            shutil.rmtree(folder, ignore_errors=True)
        else:
            ctx.settings.orphaned_dir.mkdir(parents=True, exist_ok=True)
            target = ctx.settings.orphaned_dir / f"paper{paper_id}_{p.get('file_name') or 'original.pdf'}"
            src = folder / "original.pdf"
            if src.exists():
                shutil.move(str(src), str(target))
            shutil.rmtree(folder, ignore_errors=True)
    ctx.db.log_activity("paper", f"Deleted paper '{short(p.get('title') or '', 60)}' (file {'deleted' if delete_file else 'kept in orphaned_files'})")


def add_metadata_only_paper(ctx: AppContext, record: dict, project_id: int | None = None) -> IngestOutcome:
    """Import a discovery record as metadata only (never labelled as indexed)."""
    doi = (record.get("doi") or "").lower() or None
    if doi:
        d = find_duplicates(ctx, doi=doi)
        if d:
            if project_id:
                assign_papers(ctx, project_id, [d[0]["id"]])
            return IngestOutcome("duplicate", d[0]["id"], "A paper with this DOI is already in the library.", d)
    pid = ctx.db.x(
        """INSERT INTO papers(title, authors_json, abstract, publication_year, venue, doi, url, source_type, source_provider,
                              full_text_available, processing_status, metadata_source_json)
           VALUES (?,?,?,?,?,?,?, 'discovery', ?, 0, 'metadata_only', ?)""",
        (
            record.get("title") or "Untitled",
            json.dumps(record.get("authors") or []),
            record.get("abstract") or "",
            record.get("year"),
            record.get("venue") or "",
            doi,
            record.get("url") or "",
            record.get("provider") or "",
            json.dumps({k: record.get("provider", "provider") for k in ("title", "authors", "abstract", "publication_year", "venue", "doi")}),
        ),
    )
    if project_id:
        assign_papers(ctx, project_id, [pid])
    ctx.db.log_activity("discovery", f"Imported metadata: {short(record.get('title') or '', 70)}", project_id=project_id, paper_id=pid)
    return IngestOutcome("metadata_only", pid, "Metadata imported (no full text).")


# =========================================================================== stats


def dashboard_stats(ctx: AppContext) -> dict:
    db = ctx.db
    by_status = {r[0]: r[1] for r in db.q("SELECT processing_status, COUNT(*) FROM papers GROUP BY processing_status")}
    return {
        "papers": db.q1("SELECT COUNT(*) FROM papers")[0],
        "projects": db.q1("SELECT COUNT(*) FROM projects WHERE archived=0")[0],
        "chunks": db.q1("SELECT COUNT(*) FROM chunks")[0],
        "reports": db.q1("SELECT COUNT(*) FROM reports")[0],
        "by_status": by_status,
        "recent_papers": [dict(r) for r in db.q("SELECT id, title, processing_status, created_at FROM papers ORDER BY created_at DESC, id DESC LIMIT 6")],
        "recent_projects": [dict(r) for r in db.q("SELECT id, name, updated_at FROM projects WHERE archived=0 ORDER BY updated_at DESC LIMIT 5")],
        "recent_reports": [dict(r) for r in db.q("SELECT id, report_type, title, file_path, created_at FROM reports ORDER BY created_at DESC LIMIT 6")],
        "problems": [dict(r) for r in db.q("SELECT id, title, processing_status, processing_error FROM papers WHERE processing_status IN ('failed','needs_ocr','extracting','indexing','uploaded') ORDER BY updated_at DESC")],
        "activity": [dict(r) for r in db.q("SELECT kind, message, created_at FROM activity ORDER BY id DESC LIMIT 12")],
    }
