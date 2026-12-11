"""Academic Search, Reports & Exports, Settings."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import requests
import streamlit as st

from .. import APP_NAME, __version__
from ..db import SCHEMA_VERSION
from ..discovery import providers as dp
from ..logging_setup import clear_logs
from ..services import backup as bk
from ..services import exports as ex
from ..services import library as lib
from ..services import rag
from ..services.pdf_ingest import tesseract_available
from .common import ProgressUI, confirm_action, ctx, download_file, llm_status, project_selector


# ====================================================================== Academic search


def page_search():
    c = ctx()
    st.title("🌐 Academic Search")
    enabled = dp.enabled_providers(c)
    st.info("**Online feature.** Only your search terms are sent to the selected public providers (OpenAlex, Crossref, arXiv). No document text leaves your computer. Results are cached locally.")
    if not enabled:
        st.warning("Academic discovery is disabled. Enable it in **Settings → Academic discovery**.")
        return
    pid = project_selector(key="disc", label="Import into project")
    with st.form("disc"):
        mode = st.radio("Search by", ["Topic / title", "Author", "DOI"], horizontal=True)
        q = st.text_input("Search terms")
        cc = st.columns(3)
        y1 = cc[0].number_input("From year", 0, 2100, 0)
        y2 = cc[1].number_input("To year", 0, 2100, 0)
        oa = cc[2].checkbox("Open access only", help="Uses provider metadata; Crossref cannot confirm OA, so it returns nothing with this filter.")
        provs = st.multiselect("Providers", enabled, default=enabled)
        n = st.slider("Results per provider", 5, 25, 10)
        go = st.form_submit_button("Search", type="primary")
    if go and q.strip():
        kw = {"query": q if mode == "Topic / title" else "", "author": q if mode == "Author" else "", "doi": q if mode == "DOI" else "", "year_from": y1 or None, "year_to": y2 or None, "oa_only": oa, "n": n}
        with st.spinner("Searching providers…"):
            st.session_state["disc_results"] = dp.search(c, provs, **kw)
    results = st.session_state.get("disc_results") or {}
    for prov, r in results.items():
        st.subheader(f"{prov} — {len(r['records'])} results")
        if r["error"]:
            st.error(r["error"])
        if r["retrieved_at"]:
            st.caption(("Cached result, retrieved " if r["cached"] else "Retrieved ") + r["retrieved_at"])
        for i, rec in enumerate(r["records"]):
            with st.container(border=True):
                st.markdown(f"**{rec['title']}**")
                st.caption(f"{', '.join(rec['authors'][:6])}{' et al.' if len(rec['authors']) > 6 else ''} · {rec['year'] or 'n.d.'} · {rec['venue'] or 'venue n/a'}" + (f" · DOI {rec['doi']}" if rec["doi"] else ""))
                if rec["abstract"]:
                    with st.expander("Abstract"):
                        st.write(rec["abstract"])
                links = []
                if rec["url"]:
                    links.append(f"[Source page]({rec['url']})")
                if rec["oa_pdf_url"]:
                    links.append(f"[Open-access PDF (per {prov})]({rec['oa_pdf_url']})")
                st.markdown(" · ".join(links) + (" · ⚠ Full text not retrieved" if not rec["oa_pdf_url"] else ""))
                b = st.columns(2)
                if b[0].button("Import metadata", key=f"imp_{prov}_{i}"):
                    out = lib.add_metadata_only_paper(c, rec, pid)
                    st.session_state[f"imported_{prov}_{i}"] = out.paper_id
                    st.success(out.message)
                if rec["oa_pdf_url"] and b[1].button("Import + download open-access PDF", key=f"dl_{prov}_{i}"):
                    out = lib.add_metadata_only_paper(c, rec, pid)
                    try:
                        prog = ProgressUI("Downloading")
                        res = dp.download_open_access_pdf(c, rec, out.paper_id, progress=prog)
                        prog.done()
                        (st.success if res.status == "indexed" else st.warning)(f"{res.status}: {res.message}")
                    except dp.DiscoveryError as e:
                        st.error(f"{e} The metadata record was kept (marked metadata only).")


# ====================================================================== Reports


def page_reports():
    c = ctx()
    st.title("📦 Reports & Exports")
    pid = project_selector(key="rep")
    st.subheader("Quick exports")
    papers = lib.list_papers(c, project_id=pid)
    cc = st.columns(3)
    if cc[0].button("Paper metadata (CSV)", disabled=not papers):
        st.session_state["rep_last"] = str(ex.export_papers_csv(c, papers, pid))
    if cc[1].button("References (BibTeX)", disabled=not papers):
        st.session_state["rep_last"] = str(ex.export_bibtex(c, papers, pid))
    if cc[2].button("Research notes (Markdown)"):
        st.session_state["rep_last"] = str(ex.export_notes_md(c, pid))
    sessions = rag.list_sessions(c, pid)
    if sessions:
        sc = st.columns([3, 1, 1])
        sid = sc[0].selectbox("Chat transcript", [s["id"] for s in sessions], format_func=lambda i: next(s["title"] for s in sessions if s["id"] == i))
        if sc[1].button("Export MD"):
            st.session_state["rep_last"] = str(ex.export_report(c, ex.chat_report(c, sid), "md", "chat_transcript", pid))
        if sc[2].button("Export PDF"):
            st.session_state["rep_last"] = str(ex.export_report(c, ex.chat_report(c, sid), "pdf", "chat_transcript", pid))
    if st.session_state.get("rep_last"):
        download_file(st.session_state["rep_last"], key="rep_dl")

    st.subheader("Generated files")
    reps = ex.list_reports(c, pid)
    if not reps:
        st.info("Nothing exported yet. Comparison, literature review, gap analysis and manuscript review pages have their own export buttons.")
        return
    st.dataframe(pd.DataFrame([{"ID": r["id"], "Type": r["report_type"], "Title": r["title"], "Format": r["file_format"], "Created": r["created_at"], "Model": r["model_name"], "File exists": "✓" if r["exists"] else "missing"} for r in reps]), hide_index=True)
    rid = st.selectbox("Download a file", [r["id"] for r in reps if r["exists"]], format_func=lambda i: next(f"#{r['id']} {Path(r['file_path']).name}" for r in reps if r["id"] == i))
    if rid:
        download_file(next(r["file_path"] for r in reps if r["id"] == rid), key=f"repdl_{rid}")


# ====================================================================== Settings


def page_settings():
    c = ctx()
    s = c.settings
    st.title("⚙️ Settings")
    t_model, t_rag, t_ing, t_disc, t_data, t_about = st.tabs(["Local model", "Retrieval & embeddings", "Ingestion", "Academic discovery", "Data & backups", "About & logs"])

    with t_model:
        stt = llm_status(force=st.button("Re-check Ollama"))
        (st.success if stt.ok else st.error)(stt.message)
        models = stt.models
        with st.form("llm"):
            url = st.text_input("Ollama URL (local)", s.ollama_base_url)
            model = st.selectbox("Model", models, index=models.index(s.llm_model) if s.llm_model in models else 0) if models else st.text_input("Model name", s.llm_model)
            cc = st.columns(3)
            ctxn = cc[0].number_input("Context window (tokens)", 1024, 32768, int(s.llm_num_ctx), step=1024)
            temp = cc[1].number_input("Temperature", 0.0, 1.0, float(s.llm_temperature), step=0.05)
            tout = cc[2].number_input("Timeout (s)", 30, 3600, int(s.llm_timeout_s), step=30)
            if st.form_submit_button("Save model settings", type="primary"):
                if not url.startswith(("http://127.0.0.1", "http://localhost")):
                    st.warning("The Ollama URL is not local. Document text would be sent to that machine.")
                s.ollama_base_url, s.llm_model, s.llm_num_ctx, s.llm_temperature, s.llm_timeout_s = url, model, int(ctxn), float(temp), int(tout)
                s.save_overrides()
                llm_status(force=True)
                st.success("Saved.")
        st.markdown(
            "**Install a model** (run in a terminal): `ollama pull qwen2.5:3b` — recommended for 8 GB RAM. "
            "Smaller/faster: `ollama pull qwen2.5:1.5b`. Ollama `:cloud` models are refused because they run remotely."
        )
        if st.button("Unload model from memory"):
            c.llm.unload()
            st.info("Unload requested.")

    with t_rag:
        h = bk.index_health(c)
        st.caption(f"Embedding space: `{s.embedding_id}` · chunks {h['chunks']} · vectors {h['vectors']} · " + ("consistent ✓" if h["consistent"] else "⚠ mismatch — rebuild the index"))
        if h["papers_needing_reindex"]:
            st.warning(f"{h['papers_needing_reindex']} paper(s) were indexed with a different embedding model and are excluded from search until re-indexed.")
        with st.form("rag"):
            cc = st.columns(2)
            backend = cc[0].selectbox("Embedding backend", ["onnx", "sentence-transformers"], index=0 if s.embedding_backend == "onnx" else 1, help="onnx = all-MiniLM-L6-v2 via ONNX Runtime (no PyTorch). sentence-transformers requires `pip install sentence-transformers`.")
            emodel = cc[1].text_input("Embedding model", s.embedding_model)
            cc = st.columns(4)
            cw = cc[0].number_input("Chunk size (words)", 60, 400, int(s.chunk_words), help="MiniLM embeds at most 256 word-pieces (~190 words); larger chunks are truncated for the vector part.")
            co = cc[1].number_input("Overlap (words)", 0, 150, int(s.chunk_overlap_words))
            tk = cc[2].number_input("Top-k passages", 2, 15, int(s.top_k))
            ms_ = cc[3].number_input("Min. similarity", 0.0, 0.9, float(s.min_similarity), step=0.05)
            hyb = st.checkbox("Hybrid retrieval (vector + keyword BM25)", s.hybrid_retrieval)
            exr = st.checkbox("Exclude References sections from retrieval", s.exclude_references_from_retrieval)
            if st.form_submit_button("Save retrieval settings", type="primary"):
                changed_embed = (backend, emodel) != (s.embedding_backend, s.embedding_model)
                changed_chunks = (cw, co) != (s.chunk_words, s.chunk_overlap_words)
                s.embedding_backend, s.embedding_model, s.chunk_words, s.chunk_overlap_words = backend, emodel, int(cw), int(co)
                s.top_k, s.min_similarity, s.hybrid_retrieval, s.exclude_references_from_retrieval = int(tk), float(ms_), hyb, exr
                s.save_overrides()
                st.success("Saved.")
                if changed_embed:
                    st.warning("Embedding model changed: a new, separate vector collection is used. Rebuild the index below — vectors from different models are never mixed.")
                if changed_chunks:
                    st.info("Chunking changed: rebuild the index to apply it to existing papers.")
        if confirm_action("Rebuild index for all papers…", "rebuild", "Re-chunk and re-embed every paper with the current settings. Original PDFs are not touched. This may take a while."):
            prog = ProgressUI("Rebuilding")
            r = bk.rebuild_index(c, progress=prog)
            prog.done()
            st.success(f"Re-indexed {r['indexed']} of {r['papers']} papers ({r['failed']} failed).")

    with t_ing:
        tess = tesseract_available()
        with st.form("ing"):
            mb = st.number_input("Max upload size (MB)", 1, 1000, int(s.max_upload_mb))
            ocr = st.checkbox("Enable OCR for scanned pages (Tesseract)", s.ocr_enabled, disabled=not tess)
            lang = st.text_input("OCR language(s), e.g. eng or eng+ben", s.ocr_language)
            if st.form_submit_button("Save ingestion settings", type="primary"):
                s.max_upload_mb, s.ocr_enabled, s.ocr_language = int(mb), bool(ocr and tess), lang
                s.save_overrides()
                st.success("Saved. Use *Reprocess* on a paper to apply OCR.")
        if not tess:
            st.info("Tesseract is not installed, so OCR is unavailable. Install it (Windows: UB Mannheim build, free) and add it to PATH; then enable OCR here. Scanned PDFs are marked 'needs OCR' meanwhile.")

    with t_disc:
        with st.form("disc_set"):
            en = st.checkbox("Enable academic discovery (online)", s.discovery_enabled)
            cc = st.columns(3)
            oa = cc[0].checkbox("OpenAlex", s.provider_openalex)
            cr = cc[1].checkbox("Crossref", s.provider_crossref)
            ax = cc[2].checkbox("arXiv", s.provider_arxiv)
            em = st.text_input("Contact email for polite API use (optional, sent to providers)", s.contact_email)
            if st.form_submit_button("Save discovery settings", type="primary"):
                s.discovery_enabled, s.provider_openalex, s.provider_crossref, s.provider_arxiv, s.contact_email = en, oa, cr, ax, em.strip()
                s.save_overrides()
                st.success("Saved.")
        if st.button("Check connectivity"):
            try:
                requests.get("https://api.openalex.org/works?per-page=1", timeout=5)
                st.success("Online — providers reachable.")
            except requests.RequestException:
                st.warning("Offline or providers unreachable. Local features keep working.")
        st.caption("Semantic Scholar is not included: usable rate limits need an API key, which conflicts with the zero-setup, zero-cost goal.")

    with t_data:
        st.markdown(f"**Data directory:** `{s.data_dir}`  \nChange it by setting `RM_DATA_DIR` in `.env` and restarting (move the folder first to keep your library).")
        st.subheader("Backups")
        if st.button("Create backup now", type="primary"):
            with st.spinner("Creating backup…"):
                p = bk.create_backup(c)
            st.success(f"Backup created: {p.name}")
        backups = sorted(s.backups_dir.glob("researchmate_backup_*.zip"), reverse=True)
        for b in backups[:10]:
            cc = st.columns([4, 1])
            cc[0].write(f"📦 {b.name} · {b.stat().st_size / 1e6:.1f} MB")
            with cc[1]:
                download_file(b, "⬇", key=f"bk_{b.name}")
        st.subheader("Restore")
        pending = (s.data_dir / bk.PENDING).exists()
        if pending:
            st.warning("A validated restore is staged. **Restart ResearchMate** to apply it (current data will be kept in backups/pre_restore_*).")
            if st.button("Cancel staged restore"):
                bk.cancel_pending_restore(s)
                st.rerun()
        else:
            src = st.selectbox("Backup to restore", [None] + [b.name for b in backups], format_func=lambda x: "— choose —" if x is None else x)
            up = st.file_uploader("…or upload a backup ZIP", type=["zip"])
            target = None
            if up is not None:
                target = s.backups_dir / f"uploaded_{Path(up.name).name}"
                target.write_bytes(up.getvalue())
            elif src:
                target = s.backups_dir / src
            if target and confirm_action("Validate & stage restore…", "restore", f"Validate {target.name} and stage it. After restart, current data is moved to backups/pre_restore_* (not deleted) and replaced by the backup."):
                try:
                    m = bk.stage_restore(s, target)
                    st.success(f"Backup is valid (app {m['app_version']}, schema v{m['schema_version']}, {m['counts']['papers']} papers). Restart the app to apply.")
                except ValueError as e:
                    st.error(f"Backup rejected: {e}")

    with t_about:
        st.markdown(f"**{APP_NAME}** {__version__} · database schema v{SCHEMA_VERSION}")
        st.markdown("No paid services, no cloud models. LLM: Ollama (local). Embeddings: local. Storage: SQLite + ChromaDB on disk.")
        logf = s.logs_dir / "researchmate.log"
        if logf.exists():
            lines = logf.read_text(encoding="utf-8", errors="replace").splitlines()[-200:]
            st.text_area("Recent log (technical events only; no paper text or prompts)", "\n".join(lines), height=260)
            download_file(logf, "⬇ Export log for diagnostics", key="logdl")
        if confirm_action("Clear logs…", "clearlogs", "Delete the contents of the application log files?"):
            n = clear_logs(s.logs_dir)
            st.success(f"Cleared {n} log file(s).")
