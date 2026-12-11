"""Paper Comparison, Literature Review, Research Gap Analysis, Manuscript Reviewer."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from ..services import comparison as cmp
from ..services import exports as ex
from ..services import gaps as gp
from ..services import litreview as lr
from ..services import manuscript as ms
from ..services.pdf_ingest import IngestError
from .common import ProgressUI, ctx, download_file, paper_picker, project_selector, require_llm


def _run_picker(workflow: str, pid, key: str) -> int | None:
    runs = cmp.list_runs(ctx(), workflow, pid)
    if not runs:
        return None
    return st.selectbox("Previous results", [None] + [r["id"] for r in runs], format_func=lambda i: "— select —" if i is None else next(f"#{r['id']} · {r['title']} · {r['created_at']}" for r in runs if r["id"] == i), key=key)


def _export_buttons(report_builder, run: dict, report_type: str, formats: list[str], pid, key: str):
    cols = st.columns(len(formats))
    for i, fmt in enumerate(formats):
        if cols[i].button(f"Export {fmt.upper()}", key=f"{key}_{fmt}"):
            try:
                path = ex.export_report(ctx(), report_builder(run), fmt, report_type, pid)
                st.session_state[f"{key}_last"] = str(path)
            except Exception as e:
                st.error(f"Export failed: {e}")
    if st.session_state.get(f"{key}_last"):
        download_file(st.session_state[f"{key}_last"], key=f"{key}_dl")


# ====================================================================== Comparison


def page_comparison():
    c = ctx()
    st.title("📊 Paper Comparison")
    st.caption("Each cell is extracted from that paper's own passages and must cite evidence. Missing values are labelled, never guessed.")
    pid = project_selector(key="cmp")
    tab_new, tab_view = st.tabs(["New comparison", "Results"])
    with tab_new:
        papers = paper_picker(pid, "cmp_papers", "Papers to compare (2–20)", default_all=False, max_n=20)
        fields = st.multiselect("Fields", list(cmp.FIELDS), default=["dataset", "model", "metrics", "results", "limitations"], format_func=lambda f: cmp.FIELD_LABELS[f])
        topic = st.text_input("Optional topic to focus extraction (e.g. 'isolated sign recognition')")
        n_calls = len(papers) * len(fields)
        st.caption(f"{n_calls} local-model calls · roughly {max(1, n_calls * 25 // 60)}–{max(1, n_calls * 50 // 60)} min on CPU.")
        disabled = len(papers) < 2 or not fields
        if st.button("Run comparison", type="primary", disabled=disabled) and require_llm():
            prog = ProgressUI("Comparing")
            rid = cmp.run_comparison(c, papers, fields, topic, pid, progress=prog)
            prog.done()
            st.session_state["cmp_run"] = rid
            st.success(f"Comparison #{rid} ready — see the Results tab.")
    with tab_view:
        sel = _run_picker("comparison", pid, "cmp_prev") or st.session_state.get("cmp_run")
        if not sel:
            st.info("Run a comparison first.")
            return
        run = cmp.get_run(c, sel)
        if not run:
            return
        res = run["result"]
        st.caption(f"Model: {run['model_name']} · created {run['created_at']}")
        rows = cmp.to_rows(run)
        main_cols = ["Paper"] + [cmp.FIELD_LABELS[f] for f in res["fields"]]
        st.dataframe(pd.DataFrame(rows)[main_cols], hide_index=True)
        st.caption("Values in [brackets] are status labels: Not reported · Not found in extracted text · Needs manual verification.")

        st.subheader("Evidence & manual correction")
        pid_sel = st.selectbox("Paper", res["paper_ids"], format_func=lambda i: res["titles"].get(str(i), str(i)), key="cmp_edit_paper")
        for f in res["fields"]:
            cell = next((x for x in res["cells"] if x["paper_id"] == pid_sel and x["field"] == f), None)
            if not cell:
                continue
            with st.expander(f"{cmp.FIELD_LABELS[f]} — {cmp.STATUS_LABELS.get(cell['status'], cell['status'])}"):
                new = st.text_area("Value", cell["value"], key=f"cmpv_{sel}_{pid_sel}_{f}")
                if cell.get("note"):
                    st.caption(cell["note"])
                for e in cell.get("evidence", []):
                    st.markdown(f"**[{e['label']}] {e['page']}** — " + " ".join(e["excerpt"].split()))
                if new != cell["value"] and st.button("Save correction", key=f"cmps_{sel}_{pid_sel}_{f}"):
                    cmp.edit_cell(c, sel, pid_sel, f, new)
                    st.rerun()
        st.subheader("Export")
        cc = st.columns(3)
        for i, fmt in enumerate(("xlsx", "csv")):
            if cc[i].button(f"Export {fmt.upper()}", key=f"cmpx_{fmt}"):
                st.session_state["cmp_last"] = str(ex.export_comparison(c, run, fmt, pid))
        if cc[2].button("Export PDF report", key="cmpx_pdf"):
            st.session_state["cmp_last"] = str(ex.export_report(c, ex.comparison_report(run), "pdf", "comparison", pid))
        if st.session_state.get("cmp_last"):
            download_file(st.session_state["cmp_last"], key="cmp_dl")


# ====================================================================== Literature review


def _outline_to_text(outline):
    return "\n".join(f"{o['heading']} :: {o.get('focus', '')}" for o in outline)


def _text_to_outline(text):
    out = []
    for line in text.splitlines():
        if line.strip():
            h, _, f = line.partition("::")
            out.append({"heading": h.strip(), "focus": f.strip()})
    return out


def page_litreview():
    c = ctx()
    st.title("📝 Literature Review")
    st.caption("Drafts are synthesised by theme with claim-level citations validated against retrieved passages. Always edit and verify.")
    pid = project_selector(key="lr")
    tab_new, tab_view = st.tabs(["Draft", "Results"])
    with tab_new:
        topic = st.text_area("Topic or research question *", key="lr_topic")
        papers = paper_picker(pid, "lr_papers", "Source papers")
        cc = st.columns(3)
        words = cc[0].number_input("Target words per section", 80, 500, 180, step=20)
        style = cc[1].selectbox("Citation style", ["APA", "IEEE"], index=0 if c.settings.citation_style == "APA" else 1)
        if cc[2].button("Propose outline", disabled=not topic.strip() or not papers) and require_llm():
            with st.spinner("Asking the local model for a thematic outline…"):
                outline, note = lr.generate_outline(c, topic, papers)
            st.session_state["lr_outline"] = _outline_to_text(outline)
            st.info(note)
        txt = st.text_area("Outline — one section per line as `Heading :: focus` (edit freely)", st.session_state.get("lr_outline") or _outline_to_text(lr.DEFAULT_OUTLINE), height=160, key="lr_outline_box")
        outline = _text_to_outline(txt)
        st.caption(f"{len(outline)} sections → {len(outline)} local-model calls.")
        if st.button("Draft review", type="primary", disabled=not topic.strip() or not papers or not outline) and require_llm():
            prog = ProgressUI("Drafting")
            rid = lr.run_review(c, topic, papers, outline, pid, int(words), style, progress=prog)
            prog.done()
            st.session_state["lr_run"] = rid
            st.success(f"Draft #{rid} ready — see Results.")
    with tab_view:
        sel = _run_picker("literature_review", pid, "lr_prev") or st.session_state.get("lr_run")
        if not sel:
            st.info("Draft a review first.")
            return
        run = cmp.get_run(c, sel)
        res = run["result"]
        st.subheader(res["topic"])
        for s in res["sections"]:
            st.markdown(f"### {s['heading']}")
            st.markdown(s.get("text") or "")
            if s.get("error"):
                st.error(s["error"])
            if s.get("check"):
                (st.warning if s.get("flags") else st.caption)("Citation check: " + s["check"])
            with st.expander("Evidence for this section"):
                for e in s.get("evidence", []):
                    st.markdown(f"{'✅' if e['cited'] else '◻️'} **[{e['label']}] {e['title']}, {e['page']}** — " + " ".join(e["excerpt"].split())[:500])
        if res.get("references"):
            st.markdown("### References")
            for r in res["references"]:
                st.markdown(f"- {r}")
        st.subheader("Export")
        _export_buttons(ex.litreview_report, run, "literature_review", ["docx", "pdf", "md"], pid, "lrx")


# ====================================================================== Gaps


def page_gaps():
    c = ctx()
    st.title("🧭 Research Gap Analysis")
    st.warning("Results are **candidate gaps within the analysed corpus** — not claims of global novelty. Validate each with a wider literature search.")
    pid = project_selector(key="gap")
    tab_new, tab_view = st.tabs(["Analyse", "Results"])
    with tab_new:
        papers = paper_picker(pid, "gap_papers", "Papers to analyse (≥2)")
        rq = st.text_area("Research question (optional)", key="gap_rq")
        if st.button("Run gap analysis", type="primary", disabled=len(papers) < 2) and require_llm():
            prog = ProgressUI("Analysing")
            rid = gp.run_gap_analysis(c, papers, rq, pid, progress=prog)
            prog.done()
            st.session_state["gap_run"] = rid
            st.success(f"Analysis #{rid} ready — see Results.")
    with tab_view:
        sel = _run_picker("gap_analysis", pid, "gap_prev") or st.session_state.get("gap_run")
        if not sel:
            st.info("Run an analysis first.")
            return
        run = cmp.get_run(c, sel)
        res = run["result"]
        st.info(res["scope_note"])
        if res.get("error"):
            st.error(res["error"])
        for i, g in enumerate(res.get("gaps", []), 1):
            with st.container(border=True):
                st.markdown(f"**Gap {i}: {g['statement']}**")
                st.write(f"Why it may matter: {g['why_it_matters']}")
                st.caption(f"Confidence: {g['confidence']} · supported by {g['supporting_papers']} paper(s) · validate with: “{g['validation_search']}”")
                for e in g["supporting"]:
                    st.markdown(f"✅ **{e['title']}, {e['page']}** — " + " ".join(e["excerpt"].split())[:400])
                for e in g["counter"]:
                    st.markdown(f"↔️ counter-evidence **{e['title']}, {e['page']}** — " + " ".join(e["excerpt"].split())[:400])
                if g.get("invalid_labels"):
                    st.caption("Ignored invalid evidence labels: " + ", ".join(g["invalid_labels"]))
        if res.get("rejected"):
            with st.expander(f"Rejected suggestions without valid evidence ({len(res['rejected'])})"):
                for g in res["rejected"]:
                    st.write("• " + g["statement"])
        with st.expander("Coverage by dimension"):
            st.dataframe(pd.DataFrame([{"Dimension": k, "Papers with a matching passage": ", ".join(map(str, v)) or "none"} for k, v in res.get("coverage", {}).items()]), hide_index=True)
        st.subheader("Export")
        _export_buttons(ex.gap_report, run, "gap_analysis", ["docx", "pdf", "md"], pid, "gapx")


# ====================================================================== Manuscript


def page_manuscript():
    c = ctx()
    st.title("🔍 Manuscript Reviewer")
    st.caption("Automatic structure/consistency checks plus a local-model review per section. No plagiarism check, no acceptance prediction.")
    pid = project_selector(key="ms")
    tab_new, tab_view = st.tabs(["Review", "Results"])
    with tab_new:
        up = st.file_uploader("Manuscript (PDF or DOCX)", type=["pdf", "docx"], key="ms_file")
        criteria = st.multiselect("Review criteria", ["clarity", "contribution", "related work", "methodology", "reproducibility", "evaluation", "results", "figures/tables", "references", "writing"], default=["contribution", "methodology", "reproducibility", "evaluation", "writing"])
        scope = st.text_area("Target conference/journal scope or author requirements (optional)")
        use_model = st.toggle("Use the local model (slower; otherwise automatic checks only)", value=True)
        if st.button("Run review", type="primary", disabled=up is None):
            if use_model and not require_llm():
                st.stop()
            try:
                m = ms.load_manuscript(up.getvalue(), up.name, c.settings.max_upload_mb)
            except IngestError as e:
                st.error(str(e))
                st.stop()
            st.caption(f"Detected {len(m.sections)} sections: " + ", ".join(s.name for s in m.sections))
            prog = ProgressUI("Reviewing")
            rid = ms.run_review(c, m, criteria, scope, use_model, pid, progress=prog)
            prog.done()
            st.session_state["ms_run"] = rid
            st.success(f"Review #{rid} ready — see Results.")
    with tab_view:
        sel = _run_picker("manuscript_review", pid, "ms_prev") or st.session_state.get("ms_run")
        if not sel:
            st.info("Run a review first.")
            return
        run = cmp.get_run(c, sel)
        res = run["result"]
        st.subheader(res["title"])
        st.info(res["disclaimer"])
        if res.get("summary"):
            st.markdown("**Summary of the claimed contribution**  \n" + res["summary"])
        if res.get("strengths"):
            st.markdown("**Strengths**")
            for s in res["strengths"]:
                st.write("• " + s)
        for sev, label in (("major", "Major concerns"), ("minor", "Minor concerns")):
            fs = [f for f in res["findings"] if f["severity"] == sev]
            if fs:
                st.markdown(f"**{label} ({len(fs)})**")
                st.dataframe(pd.DataFrame([{"Area": f["category"], "Location": f["location"], "Observation": f["message"], "Suggestion": f["suggestion"], "Source": "automatic check" if f["source"] == "check" else "local model"} for f in fs]), hide_index=True)
        if res.get("questions"):
            st.markdown("**Questions for the authors**")
            for q in res["questions"]:
                st.write("• " + q)
        if res.get("errors"):
            st.warning("Some model steps failed: " + "; ".join(res["errors"]))
        st.subheader("Export")
        _export_buttons(ex.manuscript_report, run, "manuscript_review", ["docx", "pdf"], pid, "msx")
