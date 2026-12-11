"""Backup and restore.

Backup = ZIP of: consistent SQLite snapshot (sqlite backup API), ChromaDB
vector store, original PDFs, generated reports, settings, plus manifest.json
(app/schema/embedding/model versions, counts and SHA-256 of every file).

Restore is two-phase so nothing is replaced while files are open:
1. ``stage_restore`` validates the archive (manifest, hashes, SQLite integrity,
   schema version) and extracts it to ``<data>/_restore_staging``.
2. ``apply_pending_restore`` (called at application start, before the database
   or vector store is opened) moves current data to ``backups/pre_restore_<ts>``
   and swaps the staged data in. Nothing is deleted.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import zipfile
from datetime import datetime
from pathlib import Path

from .. import __version__
from ..config import Settings
from ..context import AppContext
from ..db import SCHEMA_VERSION
from ..logging_setup import get_logger

log = get_logger("backup")
DATA_PARTS = ["database", "vector_store", "papers", "generated_reports", "exports"]
STAGING = "_restore_staging"
PENDING = "pending_restore.json"


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def create_backup(ctx: AppContext, include_reports: bool = True) -> Path:
    s = ctx.settings
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    tmp = s.backups_dir / f"_tmp_{ts}"
    tmp.mkdir(parents=True, exist_ok=True)
    try:
        # consistent DB snapshot
        (tmp / "database").mkdir()
        dst = sqlite3.connect(str(tmp / "database" / "researchmate.sqlite"))
        ctx.db.conn.backup(dst)
        dst.close()
        for part in ("vector_store", "papers") + (("generated_reports", "exports") if include_reports else ()):
            src = s.data_dir / part
            if src.exists():
                shutil.copytree(src, tmp / part, ignore=shutil.ignore_patterns("*.lock"))
        if s.settings_file.exists():
            shutil.copy2(s.settings_file, tmp / "settings.json")
        files = {}
        for p in sorted(tmp.rglob("*")):
            if p.is_file():
                files[p.relative_to(tmp).as_posix()] = _sha(p)
        db = ctx.db
        manifest = {
            "app": "ResearchMate AI",
            "app_version": __version__,
            "schema_version": SCHEMA_VERSION,
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "embedding_id": s.embedding_id,
            "llm_model": s.llm_model,
            "counts": {
                "projects": db.q1("SELECT COUNT(*) FROM projects")[0],
                "papers": db.q1("SELECT COUNT(*) FROM papers")[0],
                "chunks": db.q1("SELECT COUNT(*) FROM chunks")[0],
                "vectors": ctx.vectors.count(),
            },
            "files": files,
        }
        (tmp / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        out = s.backups_dir / f"researchmate_backup_{ts}.zip"
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for p in sorted(tmp.rglob("*")):
                if p.is_file():
                    z.write(p, p.relative_to(tmp).as_posix())
        ctx.db.log_activity("backup", f"Backup created: {out.name}")
        log.info("backup created %s (%d files)", out.name, len(files))
        return out
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def validate_backup(path: Path) -> dict:
    """Validate without extracting into live data. Returns the manifest or raises ValueError."""
    path = Path(path)
    if not zipfile.is_zipfile(path):
        raise ValueError("Not a ZIP archive.")
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        for n in names:
            if n.startswith("/") or ".." in Path(n).parts:
                raise ValueError(f"Unsafe path in archive: {n}")
        if "manifest.json" not in names:
            raise ValueError("manifest.json missing — not a ResearchMate backup.")
        m = json.loads(z.read("manifest.json"))
        if m.get("app") != "ResearchMate AI":
            raise ValueError("Archive is not a ResearchMate AI backup.")
        if int(m.get("schema_version", 0)) > SCHEMA_VERSION:
            raise ValueError(f"Backup schema v{m['schema_version']} is newer than this app (v{SCHEMA_VERSION}). Update the app first.")
        for rel, digest in m.get("files", {}).items():
            if rel not in names:
                raise ValueError(f"File listed in manifest is missing: {rel}")
            h = hashlib.sha256(z.read(rel)).hexdigest()
            if h != digest:
                raise ValueError(f"Checksum mismatch: {rel}")
        if "database/researchmate.sqlite" not in names:
            raise ValueError("Database missing from backup.")
    return m


def stage_restore(settings: Settings, path: Path) -> dict:
    m = validate_backup(path)
    staging = settings.data_dir / STAGING
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True)
    with zipfile.ZipFile(path) as z:
        z.extractall(staging)
    con = sqlite3.connect(str(staging / "database" / "researchmate.sqlite"))
    try:
        ok = con.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        con.close()
    if ok != "ok":
        shutil.rmtree(staging, ignore_errors=True)
        raise ValueError(f"Database in backup failed integrity check: {ok}")
    (settings.data_dir / PENDING).write_text(json.dumps({"backup": str(path), "staged_at": datetime.now().isoformat(timespec="seconds"), "manifest_counts": m.get("counts")}), encoding="utf-8")
    return m


def apply_pending_restore(settings: Settings) -> str | None:
    """Swap staged data in. Must run before DB/vector store are opened.

    Uses directory renames only (same volume, no partial copies). If any rename
    fails (e.g. a file is still open), everything already moved is rolled back
    and the restore stays pending for the next start."""
    import os

    pending = settings.data_dir / PENDING
    staging = settings.data_dir / STAGING
    if not pending.exists() or not staging.exists():
        return None
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    keep = settings.backups_dir / f"pre_restore_{ts}"
    keep.mkdir(parents=True, exist_ok=True)
    done: list[tuple[Path, Path]] = []  # (from, to) renames performed
    try:
        for part in DATA_PARTS:
            cur = settings.data_dir / part
            if cur.exists():
                os.rename(cur, keep / part)
                done.append((cur, keep / part))
            if (staging / part).exists():
                os.rename(staging / part, cur)
                done.append((staging / part, cur))
            else:
                cur.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        for src, dst in reversed(done):
            try:
                os.rename(dst, src)
            except OSError:
                log.error("restore rollback failed for %s", dst)
        msg = f"Restore could not be applied ({e.__class__.__name__}: a data file is in use). Close other ResearchMate windows and restart; the restore is still pending."
        log.warning(msg)
        return msg
    if (staging / "settings.json").exists():
        if settings.settings_file.exists():
            shutil.copy2(settings.settings_file, keep / "settings.json")
        shutil.copy2(staging / "settings.json", settings.settings_file)
    shutil.rmtree(staging, ignore_errors=True)
    pending.unlink(missing_ok=True)
    msg = f"Backup restored. Previous data kept in {keep}."
    log.info(msg)
    return msg


def cancel_pending_restore(settings: Settings) -> None:
    (settings.data_dir / PENDING).unlink(missing_ok=True)
    shutil.rmtree(settings.data_dir / STAGING, ignore_errors=True)


def index_health(ctx: AppContext) -> dict:
    """Compare chunk rows with vectors; used after restore or model change."""
    chunks = ctx.db.q1("SELECT COUNT(*) FROM chunks WHERE embedding_model=?", (ctx.settings.embedding_id,))[0]
    vectors = ctx.vectors.count()
    stale = ctx.db.q1("SELECT COUNT(*) FROM papers WHERE processing_status='indexed' AND embedding_id<>?", (ctx.settings.embedding_id,))[0]
    return {"chunks": chunks, "vectors": vectors, "consistent": chunks == vectors, "papers_needing_reindex": stale}


def rebuild_index(ctx: AppContext, progress=None) -> dict:
    """Re-chunk and re-embed every paper that has extracted pages. Original PDFs untouched."""
    from .library import index_paper

    ids = [r[0] for r in ctx.db.q("SELECT id FROM papers WHERE processing_status IN ('indexed','failed','indexing') AND id IN (SELECT paper_id FROM paper_pages WHERE char_count > 0) ORDER BY id")]
    ok = fail = 0
    for i, pid in enumerate(ids):
        if progress:
            progress(f"Re-indexing paper {pid}", i / max(1, len(ids)))
        o = index_paper(ctx, pid)
        ok += o.status == "indexed"
        fail += o.status != "indexed"
    return {"papers": len(ids), "indexed": ok, "failed": fail}
