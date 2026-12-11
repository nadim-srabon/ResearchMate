"""Dashboard, Research Projects, Paper Library, Research Chat."""

from __future__ import annotations


import pandas as pd
import streamlit as st

from ..services import library as lib
from ..services import rag
from ..services.retrieval import author_year
from .common import STATUS_BADGE, ProgressUI, confirm_action, ctx, indexed_papers, llm_status, project_selector, show_pdf_page


# ====================================================================== Dashboard


def page_dashboard():
    c = ctx()
    st.title("📚 ResearchMate AI")
    st.caption("Local-first research workspace · your papers, embeddings and model stay on this machine.")
    if c.restore_message:
        st.success(c.restore_message)
    s = lib.dashboard_stats(c)
    m = st.columns(4)
    m[0].metric("Papers", s["papers"])
    m[1].metric("Projects", s["projects"])
    m[2].metric("Indexed chunks", s["chunks"])
    m[3].metric("Reports", s["reports"])

    if s["papers"] == 0:
        st.info("**Get started:** 1) create a project in **Research Projects**, 2) upload PDFs in **Paper Library**, 3) ask questions in **Research Chat**.")
        st.page_link(PAGES["projects"], label="Create a project", icon="🗂️")
        st.page_link(PAGES["library"], label="Upload papers", icon="📄")
        return

    st.markdown("**Shortcuts**")
    sc = st.columns(4)
    sc[0].page_link(PAGES["library"], label="Upload papers", icon="📄")
    sc[1].page_link(PAGES["chat"], label="Ask a question", icon="💬")
    sc[2].page_link(PAGES["compare"], label="Compare papers", icon="📊")
    sc[3].page_link(PAGES["review"], label="Draft a review", icon="📝")

    if s["problems"]:
        st.subheader("Needs attention")
        for p in s["problems"]:
            st.warning(f"{STATUS_BADGE.get(p['processing_status'], p['processing_status'])} · **{p['title'] or '#'+str(p['id'])}** — {p['processing_error'] or 'processing not finished'}")

    col1, col2 = st.columns(2)
    with col1:
        st.subheader("Recently added papers")
        for p in s["recent_papers"]:
            st.write(f"{STATUS_BADGE.get(p['processing_status'], '')} · {p['title'] or '(untitled)'}  \n<small>{p['created_at']}</small>", unsafe_allow_html=True)
        st.subheader("Recent projects")
        for p in s["recent_projects"] or []:
            st.write(f"🗂️ {p['name']} · <small>updated {p['updated_at']}</small>", unsafe_allow_html=True)
        if not s["recent_projects"]:
            st.caption("No projects yet.")
    with col2:
        st.subheader("Recent reports")
        for r in s["recent_reports"] or []:
            st.write(f"📄 {r['report_type']} · {r['title'] or ''} <small>({r['created_at']})</small>", unsafe_allow_html=True)
        if not s["recent_reports"]:
            st.caption("No reports exported yet.")
        st.subheader("Recent activity")
        for a in s["activity"]:
            st.caption(f"{a['created_at']} · {a['message']}")


# ====================================================================== Projects


def page_projects():
    c = ctx()
    st.title("🗂️ Research Projects")
    with st.expander("➕ New project", expanded=not lib.list_projects(c)):
        with st.form("new_project", clear_on_submit=True):
            name = st.text_input("Project name *")
            desc = st.text_area("Description")
            rq = st.text_area("Research question")
            tags = st.text_input("Tags (comma separated)")
            if st.form_submit_button("Create project", type="primary"):
                try:
                    pid = lib.create_project(c, name, desc, rq, [t for t in tags.split(",") if t.strip()])
                    st.session_state["project_id"] = pid
                    st.success(f"Project '{name}' created.")
                    st.rerun()
                except ValueError as e:
                    st.error(str(e))

    show_archived = st.toggle("Show archived projects", value=False)
    projects = lib.list_projects(c, include_archived=show_archived)
    if not projects:
        st.info("No projects yet — create one above.")
        return
    ids = [p["id"] for p in projects]
    cur = st.session_state.get("project_id")
    pid = st.selectbox("Open project", ids, index=ids.index(cur) if cur in ids else 0, format_func=lambda i: next(f"{p['name']}{' (archived)' if p['archived'] else ''} — {p['paper_count']} papers" for p in projects if p["id"] == i))
    st.session_state["project_id"] = pid
    proj = lib.get_project(c, pid)

    t_over, t_papers, t_notes, t_danger = st.tabs(["Overview", "Papers", "Notes", "Archive / delete"])
    with t_over:
        with st.form(f"edit_proj_{pid}"):
            name = st.text_input("Name", proj["name"])
            desc = st.text_area("Description", proj["description"])
            rq = st.text_area("Research question", proj["research_question"])
            tags = st.text_input("Tags (comma separated)", ", ".join(proj["tags"]))
            if st.form_submit_button("Save changes"):
                try:
                    lib.update_project(c, pid, name=name, description=desc, research_question=rq)
                    lib.set_project_tags(c, pid, [t for t in tags.split(",") if t.strip()])
                    st.success("Saved.")
                    st.rerun()
                except ValueError as e:
                    st.error(str(e))
        papers = lib.list_papers(c, project_id=pid)
        by_status = pd.Series([p["processing_status"] for p in papers]).value_counts().to_dict() if papers else {}
        m = st.columns(4)
        m[0].metric("Papers", len(papers))
        m[1].metric("Indexed", by_status.get("indexed", 0))
        m[2].metric("Chat sessions", len(rag.list_sessions(c, pid)))
        m[3].metric("Reports", c.db.q1("SELECT COUNT(*) FROM reports WHERE project_id=?", (pid,))[0])
        st.markdown("**Actions**")
        a = st.columns(4)
        a[0].page_link(PAGES["library"], label="Add papers", icon="📄")
        a[1].page_link(PAGES["chat"], label="Open chat", icon="💬")
        a[2].page_link(PAGES["compare"], label="Compare papers", icon="📊")
        a[3].page_link(PAGES["review"], label="Generate review", icon="📝")
        st.markdown("**Recent activity**")
        for r in c.db.q("SELECT message, created_at FROM activity WHERE project_id=? ORDER BY id DESC LIMIT 8", (pid,)):
            st.caption(f"{r['created_at']} · {r['message']}")

    with t_papers:
        papers = lib.list_papers(c, project_id=pid)
        if papers:
            st.dataframe(pd.DataFrame([{"ID": p["id"], "Title": p["title"], "Year": p["publication_year"], "Status": STATUS_BADGE.get(p["processing_status"], p["processing_status"])} for p in papers]), hide_index=True)
            rm = st.multiselect("Remove from this project (papers stay in the library)", [p["id"] for p in papers], format_func=lambda i: next(p["title"] or str(i) for p in papers if p["id"] == i))
            if rm and st.button("Remove selected from project"):
                lib.unassign_papers(c, pid, rm)
                st.rerun()
        else:
            st.info("No papers in this project yet.")
        others = [p for p in lib.list_papers(c) if pid not in p.get("project_ids", []) and p["id"] not in {x["id"] for x in papers}]
        if others:
            add = st.multiselect("Add existing library papers", [p["id"] for p in others], format_func=lambda i: next(p["title"] or str(i) for p in others if p["id"] == i))
            if add and st.button("Add to project", type="primary"):
                lib.assign_papers(c, pid, add)
                st.rerun()

    with t_notes:
        note = st.text_area("New project note", key=f"pnote_{pid}")
        if st.button("Save note", disabled=not note.strip()):
            lib.add_note(c, note, project_id=pid)
            st.rerun()
        for n in lib.list_notes(c, project_id=pid):
            cc = st.columns([10, 1])
            cc[0].markdown(f"{n['content']}  \n<small>{n['created_at']}</small>", unsafe_allow_html=True)
            if cc[1].button("🗑", key=f"dn_{n['id']}", help="Delete note"):
                lib.delete_note(c, n["id"])
                st.rerun()

    with t_danger:
        if proj["archived"]:
            if st.button("Unarchive project"):
                lib.update_project(c, pid, archived=0)
                st.rerun()
        else:
            if st.button("Archive project (hide, keep everything)"):
                lib.delete_project(c, pid, "archive")
                st.rerun()
        imp = lib.delete_project_impact(c, pid)
        st.markdown(
            f"**Delete project** — this project has **{imp['papers_in_project']}** papers "
            f"(**{imp['papers_only_in_this_project']}** belong to no other project) and **{imp['chat_sessions']}** chat sessions."
        )
        mode = st.radio(
            "What should happen to its papers?",
            ["detach", "delete_papers"],
            format_func=lambda m: {"detach": "Keep papers in the library (delete only the project, its chats and notes)", "delete_papers": "Also delete papers that belong only to this project (records, text, vectors)"}[m],
        )
        del_files = mode == "delete_papers" and st.checkbox("Also permanently delete their original PDF files (otherwise moved to orphaned_files/)")
        if confirm_action("Delete project…", f"delproj_{pid}", f"Delete project '{proj['name']}' with mode '{mode}'" + (" and permanently delete original PDFs" if del_files else "") + "? This cannot be undone.", "primary"):
            res = lib.delete_project(c, pid, mode, delete_files=del_files)
            st.session_state["project_id"] = None
            st.success(f"Project deleted ({res.get('papers_deleted', 0)} papers deleted).")
            st.rerun()


# ====================================================================== Library


def _upload_section(c, pid):
    st.subheader("Upload PDFs")
    files = st.file_uploader("Choose one or more PDF files", type=["pdf"], accept_multiple_files=True, key=f"upl_{st.session_state.get('upl_n', 0)}")
    st.caption(f"Limit {c.settings.max_upload_mb} MB per file · files are stored read-only in your data folder · processing runs locally.")
    if files and st.button(f"Process {len(files)} file(s)", type="primary"):
        pending_dups = []
        for f in files:
            st.markdown(f"**{f.name}**")
            prog = ProgressUI("Starting")
            out = lib.ingest_pdf(c, f.getvalue(), f.name, project_id=pid, progress=prog)
            prog.done()
            if out.status == "indexed":
                st.success(f"✅ {out.message}")
            elif out.status == "duplicate":
                st.warning(f"⚠️ Duplicate: {out.duplicates[0]['reason']} — matches #{out.duplicates[0]['id']} '{out.duplicates[0]['title']}'. Nothing was overwritten.")
                pending_dups.append((f.name, f.getvalue()))
                if pid:
                    lib.assign_papers(c, pid, [out.paper_id])
            elif out.status == "needs_ocr":
                st.warning(f"🟠 {out.message}")
            else:
                st.error(f"❌ {out.message}")
        st.session_state["pending_dups"] = pending_dups
        st.session_state["upl_n"] = st.session_state.get("upl_n", 0) + 1
    dups = st.session_state.get("pending_dups") or []
    if dups:
        st.info("Duplicates were skipped. Import them anyway as separate versions?")
        if st.button("Import duplicates as separate versions"):
            for name, data in dups:
                out = lib.ingest_pdf(c, data, name, project_id=pid, allow_duplicate=True)
                st.write(f"{name}: {out.status} — {out.message}")
            st.session_state["pending_dups"] = []
        if st.button("Skip duplicates"):
            st.session_state["pending_dups"] = []
            st.rerun()


def _detail(c, paper_id: int):
    p = lib.get_paper(c, paper_id)
    if not p:
        return
    st.subheader(p["title"] or p["file_name"] or f"Paper #{paper_id}")
    st.caption(f"{STATUS_BADGE.get(p['processing_status'], p['processing_status'])} · extraction quality: {p['extraction_quality'] or 'n/a'} · pages: {p['page_count'] or 'n/a'} · source: {p['source_type']}{' (' + p['source_provider'] + ')' if p['source_provider'] else ''}")
    if p["processing_error"]:
        st.error(p["processing_error"])
    if p.get("duplicate_of"):
        st.warning(f"Possible duplicate of paper #{p['duplicate_of']} (kept as separate version).")
    if not p["metadata_reviewed"] and p["source_type"] == "upload":
        st.info("Metadata was extracted automatically — please review and correct it, then tick *Metadata reviewed*.")

    t_meta, t_view, t_text, t_notes, t_actions = st.tabs(["Metadata", "View PDF", "Extracted text", "Notes", "Actions"])
    with t_meta:
        src = p.get("metadata_source") or {}
        with st.form(f"meta_{paper_id}"):
            title = st.text_input("Title", p["title"] or "", help=f"Source: {src.get('title', 'unknown')}")
            authors = st.text_area("Authors (one per line)", "\n".join(p["authors"]), help=f"Source: {src.get('authors', 'not detected')}")
            cc = st.columns(3)
            year = cc[0].number_input("Year", 0, 2100, int(p["publication_year"] or 0), help=f"Source: {src.get('publication_year', 'not detected')} (0 = unknown)")
            doi = cc[1].text_input("DOI", p["doi"] or "", help=f"Source: {src.get('doi', 'not detected')}")
            venue = cc[2].text_input("Venue", p["venue"] or "")
            url = st.text_input("URL", p["url"] or "")
            abstract = st.text_area("Abstract", p["abstract"] or "", height=150, help=f"Source: {src.get('abstract', 'not detected')}")
            kw = st.text_input("Keywords (comma separated)", ", ".join(p["keywords"]))
            tags = st.text_input("Tags (comma separated)", ", ".join(p["tags"]))
            reviewed = st.checkbox("Metadata reviewed", value=bool(p["metadata_reviewed"]))
            if st.form_submit_button("Save metadata", type="primary"):
                lib.update_paper_metadata(c, paper_id, title=title, authors=authors.splitlines(), publication_year=year or None, doi=doi, venue=venue, url=url, abstract=abstract, keywords=[k for k in kw.split(",")], metadata_reviewed=int(reviewed))
                lib.set_paper_tags(c, paper_id, [t for t in tags.split(",") if t.strip()])
                st.success("Saved.")
                st.rerun()
        missing = [k for k in ("title", "authors", "publication_year", "doi", "abstract") if not p.get(k)]
        if missing:
            st.caption("Not detected: " + ", ".join(missing) + " — fill in manually if known (never guessed).")
    with t_view:
        path = lib.paper_file_path(c, p)
        if path:
            show_pdf_page(p, st.session_state.get(f"goto_{paper_id}", 1), key=f"lib_{paper_id}")
            st.download_button("⬇ Download original PDF", path.read_bytes(), file_name=p["file_name"] or "paper.pdf", mime="application/pdf", key=f"dlo_{paper_id}")
        else:
            st.info("No full-text PDF stored for this record (metadata only).")
    with t_text:
        pages = c.db.q("SELECT page_number, extracted_text, extraction_status, is_ocr, char_count FROM paper_pages WHERE paper_id=? ORDER BY page_number", (paper_id,))
        if not pages:
            st.info("No extracted text.")
        for r in pages:
            label = f"Page {r['page_number']} · {r['char_count']} chars" + (" · OCR (lower confidence)" if r["is_ocr"] else "") + (f" · {r['extraction_status']}" if r["extraction_status"] != "ok" else "")
            with st.expander(label):
                st.text(r["extracted_text"] or "(empty)")
        chunks = c.db.q("SELECT chunk_index, page_start, page_end, section_name, is_references, length(chunk_text) n FROM chunks WHERE paper_id=? ORDER BY chunk_index", (paper_id,))
        if chunks:
            with st.expander(f"Chunks ({len(chunks)})"):
                st.dataframe(pd.DataFrame([dict(r) for r in chunks]), hide_index=True)
    with t_notes:
        note = st.text_area("New note", key=f"note_{paper_id}")
        if st.button("Save note", key=f"savenote_{paper_id}", disabled=not note.strip()):
            lib.add_note(c, note, paper_id=paper_id)
            st.rerun()
        for n in lib.list_notes(c, paper_id=paper_id):
            cc = st.columns([10, 1])
            cc[0].markdown(f"{n['content']}  \n<small>{n['created_at']}</small>", unsafe_allow_html=True)
            if cc[1].button("🗑", key=f"dpn_{n['id']}"):
                lib.delete_note(c, n["id"])
                st.rerun()
    with t_actions:
        projects = lib.list_projects(c)
        if projects:
            cur = p.get("project_ids", [])
            sel = st.multiselect("Projects", [x["id"] for x in projects], default=[x for x in cur if x in [y["id"] for y in projects]], format_func=lambda i: next(x["name"] for x in projects if x["id"] == i), key=f"pp_{paper_id}")
            if st.button("Update project membership", key=f"upm_{paper_id}"):
                for x in set(cur) - set(sel):
                    lib.unassign_papers(c, x, [paper_id])
                for x in set(sel) - set(cur):
                    lib.assign_papers(c, x, [paper_id])
                st.rerun()
        can_reprocess = bool(lib.paper_file_path(c, p))
        if st.button("🔄 Reprocess (re-extract & re-index)", disabled=not can_reprocess, help=None if can_reprocess else "No stored PDF", key=f"rep_{paper_id}"):
            prog = ProgressUI("Reprocessing")
            out = lib.reprocess_paper(c, paper_id, progress=prog)
            prog.done()
            (st.success if out.status == "indexed" else st.warning)(out.message)
        st.divider()
        del_file = st.checkbox("Also permanently delete the original PDF (otherwise it is moved to orphaned_files/)", key=f"delf_{paper_id}")
        if confirm_action("Delete paper…", f"delpaper_{paper_id}", "This removes the paper record, extracted text, chunks, vectors and tags. Saved chats keep their citation text. " + ("The original PDF will be PERMANENTLY deleted." if del_file else "The original PDF is kept in orphaned_files/."), "primary"):
            lib.delete_paper(c, paper_id, delete_file=del_file)
            st.session_state.pop("lib_selected", None)
            st.success("Paper deleted.")
            st.rerun()


def page_library():
    c = ctx()
    st.title("📄 Paper Library")
    pid = project_selector(key="lib")
    with st.expander("⬆ Upload", expanded=not lib.list_papers(c)):
        _upload_section(c, pid)

    f = st.columns([3, 1, 2, 2])
    search = f[0].text_input("Search title / authors / abstract / DOI", key="lib_search")
    years = sorted({p["publication_year"] for p in lib.list_papers(c) if p["publication_year"]}, reverse=True)
    year = f[1].selectbox("Year", [None] + years, format_func=lambda y: "Any" if y is None else str(y))
    tags = lib.all_tags(c)
    tag = f[2].selectbox("Tag", [None] + tags, format_func=lambda t: "Any" if t is None else t)
    status = f[3].selectbox("Status", [None] + lib.STATUSES, format_func=lambda s: "Any" if s is None else STATUS_BADGE.get(s, s))
    papers = lib.list_papers(c, project_id=pid, search=search, year=year, tag=tag, status=status)
    if not papers:
        st.info("No papers match. Upload PDFs above" + (" or choose another project." if pid else "."))
        return
    df = pd.DataFrame(
        [
            {
                "ID": p["id"],
                "Title": p["title"] or p["file_name"],
                "Authors": author_year(p["authors"], p["publication_year"]) if p["authors"] else "—",
                "Year": p["publication_year"],
                "DOI": p["doi"] or "",
                "Tags": ", ".join(p["tags"]),
                "Status": STATUS_BADGE.get(p["processing_status"], p["processing_status"]),
                "Reviewed": "✓" if p["metadata_reviewed"] else "",
            }
            for p in papers
        ]
    )
    ev = st.dataframe(df, hide_index=True, on_select="rerun", selection_mode="single-row", key="lib_table")
    rows = ev.selection.rows if ev and ev.selection else []
    if rows:
        st.session_state["lib_selected"] = int(df.iloc[rows[0]]["ID"])
    sel = st.session_state.get("lib_selected")
    if sel and any(p["id"] == sel for p in papers):
        st.divider()
        _detail(c, sel)
    else:
        st.caption("Select a row to view, edit or open a paper.")


# ====================================================================== Chat


def _render_evidence(c, evidence: list[dict], cited_labels: set[str], msg_key: str):
    for e in evidence:
        is_cited = e["label"] in cited_labels
        pages = f"p. {e['page_start']}" if e["page_start"] == e["page_end"] else f"pp. {e['page_start']}–{e['page_end']}"
        head = f"{'✅' if is_cited else '◻️'} [{e['label']}] {e['paper_title'][:90]} — {author_year(e['authors'], e['year'])}, {pages}"
        with st.expander(head + (f" · § {e['section']}" if e.get("section") else ""), expanded=False):
            meta = []
            if e.get("similarity") is not None:
                meta.append(f"semantic similarity {e['similarity']:.2f}")
            if e.get("keyword_rank"):
                meta.append(f"keyword rank {e['keyword_rank']}")
            if e.get("is_ocr"):
                meta.append("OCR text (lower confidence)")
            if e.get("injection_redacted"):
                meta.append("⚠ contained text resembling instructions to AI — redacted before prompting")
            st.caption(" · ".join(meta) + ("" if is_cited else " · retrieved but not cited"))
            st.markdown("> " + " ".join(e["text"].split()))
            if st.button("Open page", key=f"open_{msg_key}_{e['label']}"):
                st.session_state["chat_view"] = (e["paper_id"], e["page_start"])
                st.rerun()


def _render_hints(hints):
    if hints:
        st.info(
            "The model did not find an answer, but these evidence sentences match your question's keywords "
            "(possibly relevant — **not** a verified answer):\n\n"
            + "\n".join(f"- “{h['sentence']}” — [{h['label']}] {h['title'][:60]}, {h['page']}" for h in hints)
        )


def page_chat():
    c = ctx()
    st.title("💬 Research Chat")
    left, right = st.columns([3, 2])
    with left:
        pid = project_selector(key="chat")
        papers = indexed_papers(pid)
        subset = st.multiselect(
            "Limit to specific papers (optional)", [p["id"] for p in papers], format_func=lambda i: next(f"#{i} · {(p['title'] or '')[:70]}" for p in papers if p["id"] == i), key="chat_subset"
        )
        scope_ids = subset or [p["id"] for p in papers]
        if not scope_ids:
            st.warning("No indexed papers in this scope. Upload papers or choose another project.")
        else:
            st.info(f"🔎 **Scope:** the assistant can read **{len(scope_ids)}** indexed paper(s): " + "; ".join(f"#{p['id']} {(p['title'] or '')[:40]}" for p in papers if p["id"] in scope_ids)[:600])

        sessions = rag.list_sessions(c, pid)
        sc = st.columns([3, 1])
        sid = sc[0].selectbox("Chat session", [None] + [s["id"] for s in sessions], format_func=lambda i: "➕ New session" if i is None else next(s["title"] for s in sessions if s["id"] == i), key="chat_session")
        if sid and sc[1].button("🗑 Delete", help="Delete this chat session"):
            rag.delete_session(c, sid)
            st.rerun()

        if sid:
            for m in rag.session_messages(c, sid):
                with st.chat_message(m["role"]):
                    st.markdown(m["content"])
                    if m["role"] == "assistant":
                        meta = m.get("meta", {})
                        if meta.get("citation_summary"):
                            (st.warning if (meta.get("invalid_labels") or meta.get("unsupported_numbers")) else st.caption)(f"Citation check: {meta['citation_summary']}")
                        _render_hints(meta.get("hints"))
                        for cit in m["citations"]:
                            with st.expander(f"[{cit['evidence_label']}] {cit['paper_title_snapshot'][:80]}, p. {cit['page_number']}"):
                                st.markdown("> " + " ".join((cit["quoted_evidence"] or "").split()))
                                if cit["paper_id"] and st.button("Open page", key=f"oc_{cit['id']}"):
                                    st.session_state["chat_view"] = (cit["paper_id"], cit["page_number"])
                                    st.rerun()

        status = llm_status()
        q = st.chat_input("Ask about the selected papers…", disabled=not scope_ids or not status.ok)
        if not status.ok:
            st.error(f"Local model unavailable: {status.message}")
        if q:
            if not sid:
                sid = rag.create_session(c, pid, q[:60], {"project_id": pid, "paper_ids": subset})
                st.session_state["pending_session"] = sid
            with st.chat_message("user"):
                st.markdown(q)
            with st.chat_message("assistant"):
                with st.spinner("Retrieving evidence and asking the local model… (CPU inference can take 30–90 s)"):
                    ans = rag.answer_question(c, q, project_id=pid, paper_ids=subset or None, session_id=sid, history=rag.session_history(c, sid))
                if ans.error:
                    st.error(ans.error)
                else:
                    st.markdown(ans.answer)
                    (st.warning if not ans.report.ok else st.caption)(f"Citation check: {ans.report.summary()} · {ans.seconds:.0f}s · {ans.model or 'no model call'}")
                    if ans.report.unsupported_numbers:
                        st.warning("Numbers not found in the cited evidence (verify manually): " + ", ".join(n for n, _ in ans.report.unsupported_numbers))
                    _render_hints(ans.extra.get("hints"))
                    st.session_state["last_answer"] = {"evidence": [e.to_dict() for e in ans.evidence], "cited": ans.report.valid_labels, "id": ans.message_id}
            if st.session_state.get("pending_session"):
                st.session_state["chat_session"] = st.session_state.pop("pending_session")
                st.rerun()

    with right:
        la = st.session_state.get("last_answer")
        view = st.session_state.get("chat_view")
        if view:
            p = lib.get_paper(c, view[0])
            if p:
                st.subheader("Source page")
                show_pdf_page(p, view[1], key=f"chatview_{view[0]}_{view[1]}")
                if st.button("Close page view"):
                    st.session_state.pop("chat_view")
                    st.rerun()
        if la:
            st.subheader("Retrieved evidence (last answer)")
            st.caption("✅ cited in the answer · ◻️ retrieved but not cited. Page numbers are PDF pages.")
            _render_evidence(c, la["evidence"], set(la["cited"]), str(la["id"]))
        elif not view:
            st.caption("Evidence for the latest answer appears here. Every citation links to a real paper, page and passage.")


PAGES: dict = {}
