"""SQLite access with a versioned, forward-only migration list.

The database is never dropped or recreated silently: each migration runs once,
inside a transaction, and ``schema_version`` records what has been applied.
"""

from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

MIGRATIONS: list[str] = [
    # ---- v1: core schema -------------------------------------------------
    """
    CREATE TABLE projects (
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL,
        description TEXT DEFAULT '',
        research_question TEXT DEFAULT '',
        archived INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL DEFAULT (datetime('now')),
        updated_at TEXT NOT NULL DEFAULT (datetime('now'))
    );

    CREATE TABLE papers (
        id INTEGER PRIMARY KEY,
        file_name TEXT,
        stored_file_path TEXT,
        file_hash TEXT,
        file_size INTEGER,
        page_count INTEGER,
        title TEXT,
        authors_json TEXT DEFAULT '[]',
        abstract TEXT DEFAULT '',
        publication_year INTEGER,
        venue TEXT DEFAULT '',
        doi TEXT,
        url TEXT DEFAULT '',
        keywords_json TEXT DEFAULT '[]',
        source_type TEXT NOT NULL DEFAULT 'upload',      -- upload | discovery
        source_provider TEXT DEFAULT '',
        full_text_available INTEGER NOT NULL DEFAULT 0,
        processing_status TEXT NOT NULL DEFAULT 'uploaded',
        processing_error TEXT DEFAULT '',
        extraction_quality TEXT DEFAULT '',             -- good | partial | poor | ocr
        metadata_source_json TEXT DEFAULT '{}',          -- per-field provenance
        metadata_reviewed INTEGER NOT NULL DEFAULT 0,
        duplicate_of INTEGER REFERENCES papers(id) ON DELETE SET NULL,
        embedding_id TEXT DEFAULT '',
        notes TEXT DEFAULT '',
        created_at TEXT NOT NULL DEFAULT (datetime('now')),
        updated_at TEXT NOT NULL DEFAULT (datetime('now'))
    );
    CREATE INDEX idx_papers_hash ON papers(file_hash);
    CREATE INDEX idx_papers_doi ON papers(doi);

    -- A paper may belong to several projects (enrichment over spec's single project_id).
    CREATE TABLE project_papers (
        project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
        paper_id INTEGER NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
        added_at TEXT NOT NULL DEFAULT (datetime('now')),
        PRIMARY KEY (project_id, paper_id)
    );

    CREATE TABLE paper_pages (
        id INTEGER PRIMARY KEY,
        paper_id INTEGER NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
        page_number INTEGER NOT NULL,                    -- 1-based, user facing
        extracted_text TEXT NOT NULL DEFAULT '',
        char_count INTEGER NOT NULL DEFAULT 0,
        has_images INTEGER NOT NULL DEFAULT 0,
        extraction_status TEXT NOT NULL DEFAULT 'ok',    -- ok | empty | ocr | ocr_failed
        is_ocr INTEGER NOT NULL DEFAULT 0,
        UNIQUE (paper_id, page_number)
    );

    CREATE TABLE chunks (
        id INTEGER PRIMARY KEY,
        paper_id INTEGER NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
        chunk_index INTEGER NOT NULL,
        page_start INTEGER NOT NULL,
        page_end INTEGER NOT NULL,
        section_name TEXT DEFAULT '',
        chunk_text TEXT NOT NULL,
        is_references INTEGER NOT NULL DEFAULT 0,
        is_ocr INTEGER NOT NULL DEFAULT 0,
        embedding_model TEXT DEFAULT '',
        vector_id TEXT
    );
    CREATE INDEX idx_chunks_paper ON chunks(paper_id);

    -- keyword index for hybrid retrieval (content table = chunks)
    CREATE VIRTUAL TABLE chunks_fts USING fts5(
        chunk_text, content='chunks', content_rowid='id', tokenize='porter unicode61'
    );

    CREATE TRIGGER chunks_ai AFTER INSERT ON chunks BEGIN
        INSERT INTO chunks_fts(rowid, chunk_text) VALUES (new.id, new.chunk_text);
    END;
    CREATE TRIGGER chunks_ad AFTER DELETE ON chunks BEGIN
        INSERT INTO chunks_fts(chunks_fts, rowid, chunk_text) VALUES ('delete', old.id, old.chunk_text);
    END;
    CREATE TRIGGER chunks_au AFTER UPDATE OF chunk_text ON chunks BEGIN
        INSERT INTO chunks_fts(chunks_fts, rowid, chunk_text) VALUES ('delete', old.id, old.chunk_text);
        INSERT INTO chunks_fts(rowid, chunk_text) VALUES (new.id, new.chunk_text);
    END;

    CREATE TABLE tags (
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL UNIQUE COLLATE NOCASE
    );
    CREATE TABLE paper_tags (
        paper_id INTEGER NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
        tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
        PRIMARY KEY (paper_id, tag_id)
    );
    CREATE TABLE project_tags (
        project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
        tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
        PRIMARY KEY (project_id, tag_id)
    );

    CREATE TABLE notes (
        id INTEGER PRIMARY KEY,
        paper_id INTEGER REFERENCES papers(id) ON DELETE CASCADE,
        project_id INTEGER REFERENCES projects(id) ON DELETE CASCADE,
        content TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT (datetime('now')),
        updated_at TEXT NOT NULL DEFAULT (datetime('now'))
    );

    CREATE TABLE chat_sessions (
        id INTEGER PRIMARY KEY,
        project_id INTEGER REFERENCES projects(id) ON DELETE CASCADE,
        title TEXT NOT NULL,
        scope_json TEXT DEFAULT '{}',
        created_at TEXT NOT NULL DEFAULT (datetime('now'))
    );
    CREATE TABLE chat_messages (
        id INTEGER PRIMARY KEY,
        session_id INTEGER NOT NULL REFERENCES chat_sessions(id) ON DELETE CASCADE,
        role TEXT NOT NULL,
        content TEXT NOT NULL,
        meta_json TEXT DEFAULT '{}',
        created_at TEXT NOT NULL DEFAULT (datetime('now'))
    );

    -- citations keep a snapshot (title/page/excerpt) so they stay readable
    -- even if a paper is later deleted (paper_id/chunk_id become NULL).
    CREATE TABLE citations (
        id INTEGER PRIMARY KEY,
        message_id INTEGER REFERENCES chat_messages(id) ON DELETE CASCADE,
        report_id INTEGER REFERENCES reports(id) ON DELETE CASCADE,
        evidence_label TEXT,
        paper_id INTEGER REFERENCES papers(id) ON DELETE SET NULL,
        chunk_id INTEGER REFERENCES chunks(id) ON DELETE SET NULL,
        page_number INTEGER,
        paper_title_snapshot TEXT,
        quoted_evidence TEXT
    );

    CREATE TABLE reports (
        id INTEGER PRIMARY KEY,
        project_id INTEGER REFERENCES projects(id) ON DELETE SET NULL,
        report_type TEXT NOT NULL,
        title TEXT DEFAULT '',
        file_path TEXT,
        file_format TEXT,
        model_name TEXT DEFAULT '',
        prompt_version TEXT DEFAULT '',
        created_at TEXT NOT NULL DEFAULT (datetime('now'))
    );

    -- persisted workflow results (comparison tables, reviews, gap analyses ...)
    CREATE TABLE workflow_runs (
        id INTEGER PRIMARY KEY,
        project_id INTEGER REFERENCES projects(id) ON DELETE SET NULL,
        workflow TEXT NOT NULL,
        title TEXT DEFAULT '',
        input_json TEXT DEFAULT '{}',
        result_json TEXT DEFAULT '{}',
        model_name TEXT DEFAULT '',
        prompt_version TEXT DEFAULT '',
        created_at TEXT NOT NULL DEFAULT (datetime('now')),
        updated_at TEXT NOT NULL DEFAULT (datetime('now'))
    );

    CREATE TABLE discovery_cache (
        id INTEGER PRIMARY KEY,
        provider TEXT NOT NULL,
        query_key TEXT NOT NULL,
        results_json TEXT NOT NULL,
        retrieved_at TEXT NOT NULL DEFAULT (datetime('now')),
        UNIQUE (provider, query_key)
    );

    CREATE TABLE activity (
        id INTEGER PRIMARY KEY,
        kind TEXT NOT NULL,
        message TEXT NOT NULL,
        project_id INTEGER,
        paper_id INTEGER,
        created_at TEXT NOT NULL DEFAULT (datetime('now'))
    );
    """,
]

SCHEMA_VERSION = len(MIGRATIONS)

_local = threading.local()


def connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    # isolation_level=None -> autocommit; multi-statement work uses explicit BEGIN/COMMIT.
    conn = sqlite3.connect(str(db_path), timeout=30, check_same_thread=False, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA synchronous = NORMAL")
    return conn


def current_version(conn: sqlite3.Connection) -> int:
    conn.execute("CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL, applied_at TEXT DEFAULT (datetime('now')))")
    row = conn.execute("SELECT MAX(version) FROM schema_version").fetchone()
    return int(row[0] or 0)


def migrate(conn: sqlite3.Connection) -> int:
    """Apply pending migrations. Returns the resulting schema version."""
    version = current_version(conn)
    if version > SCHEMA_VERSION:
        raise RuntimeError(
            f"Database schema v{version} is newer than this application (v{SCHEMA_VERSION}). "
            "Update ResearchMate AI instead of downgrading the database."
        )
    for i in range(version, SCHEMA_VERSION):
        script = MIGRATIONS[i]
        try:
            conn.execute("BEGIN")
            for stmt in _split_sql(script):
                conn.execute(stmt)
            conn.execute("INSERT INTO schema_version(version) VALUES (?)", (i + 1,))
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
    return SCHEMA_VERSION


def _split_sql(script: str) -> list[str]:
    """Split a script into complete statements (trigger bodies contain ';')."""
    out: list[str] = []
    buf = ""
    for line in script.splitlines(keepends=True):
        buf += line
        if sqlite3.complete_statement(buf):
            if buf.strip():
                out.append(buf.strip())
            buf = ""
    if buf.strip():
        out.append(buf.strip())
    return out


class Database:
    """Thin wrapper: one connection per thread, explicit transactions."""

    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        conn = connect(self.db_path)
        migrate(conn)
        conn.close()

    @property
    def conn(self) -> sqlite3.Connection:
        key = str(self.db_path)
        cache = getattr(_local, "conns", None)
        if cache is None:
            cache = _local.conns = {}
        c = cache.get(key)
        if c is None:
            c = cache[key] = connect(self.db_path)
        return c

    def close(self) -> None:
        cache = getattr(_local, "conns", {}) or {}
        c = cache.pop(str(self.db_path), None)
        if c is not None:
            c.close()

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        c = self.conn
        c.execute("BEGIN")
        try:
            yield c
            c.execute("COMMIT")
        except Exception:
            c.execute("ROLLBACK")
            raise

    def q(self, sql: str, params: tuple | list | dict = ()) -> list[sqlite3.Row]:
        return self.conn.execute(sql, params).fetchall()

    def q1(self, sql: str, params: tuple | list | dict = ()) -> sqlite3.Row | None:
        return self.conn.execute(sql, params).fetchone()

    def x(self, sql: str, params: tuple | list | dict = ()) -> int:
        cur = self.conn.execute(sql, params)
        return cur.lastrowid

    def log_activity(self, kind: str, message: str, project_id: int | None = None, paper_id: int | None = None) -> None:
        self.x(
            "INSERT INTO activity(kind, message, project_id, paper_id) VALUES (?,?,?,?)",
            (kind, message, project_id, paper_id),
        )
