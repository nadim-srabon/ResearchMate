"""Shared Streamlit helpers: cached context, scope selector, status badges,
page rendering, confirmations and progress."""

from __future__ import annotations

import time
from pathlib import Path

import pymupdf
import streamlit as st

from ..context import AppContext, make_context
from ..services import library as lib

STATUS_BADGE = {
    "indexed": "🟢 indexed",
    "metadata_only": "⚪ metadata only",
    "needs_ocr": "🟠 needs OCR",
    "failed": "🔴 failed",
    "uploaded": "🔵 uploaded",
    "extracting": "🔵 extracting",
    "indexing": "🔵 indexing",
}


@st.cache_resource(show_spinner=False)
def _ctx() -> AppContext:
    return make_context()


def ctx() -> AppContext:
    return _ctx()


def llm_status(force: bool = False):
    now = time.time()
    cached = st.session_state.get("_llm_status")
    if force or not cached or now - cached[0] > 20:
        st.session_state["_llm_status"] = (now, ctx().llm.status())
    return st.session_state["_llm_status"][1]


def sidebar_status() -> None:
    c = ctx()
    s = llm_status()
    with st.sidebar:
        st.caption("Local model")
        if s.ok:
            st.success(f"● {c.settings.llm_model}", icon=None)
        else:
            st.error(s.message)
        st.caption(f"Embeddings: {c.settings.embedding_id}")
        st.caption(f"Data: {c.settings.data_dir}")


def project_selector(key: str = "project_id", label: str = "Active project", allow_none: bool = True) -> int | None:
    projects = lib.list_projects(ctx())
    options = ([None] if allow_none else []) + [p["id"] for p in projects]
    names = {p["id"]: f"{p['name']} ({p['paper_count']} papers)" for p in projects}
    names[None] = "— All papers / none —"
    cur = st.session_state.get("project_id")
    idx = options.index(cur) if cur in options else 0
    if not options:
        st.info("No projects yet. Create one on the **Research Projects** page.")
        return None
    pid = st.selectbox(label, options, index=idx, format_func=lambda x: names.get(x, str(x)), key=f"sel_{key}")
    st.session_state["project_id"] = pid
    return pid


def indexed_papers(project_id: int | None) -> list[dict]:
    return [p for p in lib.list_papers(ctx(), project_id=project_id) if p["processing_status"] == "indexed"]


def paper_picker(project_id: int | None, key: str, label: str = "Papers", default_all: bool = True, max_n: int | None = None) -> list[int]:
    papers = indexed_papers(project_id)
    if not papers:
        st.warning("No indexed papers in this scope yet. Upload PDFs in the **Paper Library** and wait for indexing.")
        return []
    opts = [p["id"] for p in papers]
    label_of = {p["id"]: f"#{p['id']} · {(p['title'] or p['file_name'] or '')[:80]}" for p in papers}
    default = opts if default_all and (max_n is None or len(opts) <= max_n) else opts[: (max_n or 2)]
    return st.multiselect(label, opts, default=default, format_func=lambda x: label_of[x], key=key, max_selections=max_n)


@st.cache_data(show_spinner=False, max_entries=64)
def render_page_png(path: str, page_number: int, zoom: float = 1.4, mtime: float = 0.0) -> bytes:
    with pymupdf.open(path) as d:
        page_number = max(1, min(page_number, d.page_count))
        pix = d[page_number - 1].get_pixmap(matrix=pymupdf.Matrix(zoom, zoom))
        return pix.tobytes("png")


def show_pdf_page(paper: dict, page: int, key: str, highlight: str = "") -> None:
    path = lib.paper_file_path(ctx(), paper)
    if not path:
        st.info("The original PDF is not available for this record.")
        return
    n = paper.get("page_count") or 1
    page = st.number_input("Page", 1, max(1, n), int(page), key=f"pg_{key}")
    st.image(render_page_png(str(path), int(page), 1.4, path.stat().st_mtime), caption=f"{paper.get('title')} — page {page} of {n}", width="stretch")


def confirm_action(label: str, key: str, warning: str, button_type: str = "secondary") -> bool:
    """Two-step confirmation for destructive actions. Returns True once confirmed."""
    flag = f"confirm_{key}"
    if not st.session_state.get(flag):
        if st.button(label, key=f"btn_{key}", type=button_type):
            st.session_state[flag] = True
            st.rerun()
        return False
    st.warning(warning)
    c1, c2 = st.columns(2)
    if c1.button("Yes, confirm", key=f"yes_{key}", type="primary"):
        st.session_state[flag] = False
        return True
    if c2.button("Cancel", key=f"no_{key}"):
        st.session_state[flag] = False
        st.rerun()
    return False


class ProgressUI:
    def __init__(self, label: str):
        self.bar = st.progress(0.0, text=label)

    def __call__(self, msg: str, frac: float) -> None:
        self.bar.progress(min(max(frac, 0.0), 1.0), text=msg)

    def done(self):
        self.bar.empty()


def download_file(path: Path, label: str | None = None, key: str | None = None) -> None:
    path = Path(path)
    if not path.exists():
        st.error(f"File not found: {path}")
        return
    mime = {
        ".pdf": "application/pdf",
        ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ".csv": "text/csv",
        ".md": "text/markdown",
        ".bib": "application/x-bibtex",
        ".zip": "application/zip",
        ".json": "application/json",
    }.get(path.suffix.lower(), "application/octet-stream")
    st.download_button(label or f"⬇ Download {path.name}", path.read_bytes(), file_name=path.name, mime=mime, key=key or f"dl_{path}")
    st.caption(f"Saved locally: `{path}`")


def require_llm() -> bool:
    s = llm_status()
    if not s.ok:
        st.error(f"Local model unavailable — {s.message}  \nResearchMate never falls back to a cloud service. See **Settings**.")
        return False
    return True
