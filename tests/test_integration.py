"""Integration tests: PDF -> SQLite -> ChromaDB, scoped retrieval with page
accuracy, RAG with citation validation (fake LLM), lifecycle, workflows,
exports, backup/restore, discovery parsing."""

from __future__ import annotations

import re
import zipfile
from pathlib import Path

import pytest

from researchmate.services import backup as bk
from researchmate.services import comparison as cmp
from researchmate.services import exports as ex
from researchmate.services import gaps as gp
from researchmate.services import library as lib
from researchmate.services import litreview as lr
from researchmate.services import manuscript as ms
from researchmate.services import rag
from researchmate.services.retrieval import resolve_scope, retrieve
from tests.conftest import FakeLLM, make_ctx

# ---------------------------------------------------------------- ingestion


def test_pipeline_statuses(indexed):
    ctx, ids = indexed["ctx"], indexed["ids"]
    for k in ("P1", "P2", "P3", "P4"):
        p = lib.get_paper(ctx, ids[k])
        assert p["processing_status"] == "indexed", (k, p["processing_error"])
        assert p["full_text_available"] == 1
        assert ctx.vectors.count_paper(ids[k]) == ctx.db.q1("SELECT COUNT(*) FROM chunks WHERE paper_id=?", (ids[k],))[0] > 0
    p5 = lib.get_paper(ctx, ids["P5"])
    assert p5["processing_status"] == "needs_ocr" and p5["full_text_available"] == 0
    assert "OCR" in p5["processing_error"]


def test_original_pdf_stored_readonly(indexed):
    ctx, ids = indexed["ctx"], indexed["ids"]
    path = lib.paper_file_path(ctx, lib.get_paper(ctx, ids["P1"]))
    assert path and path.name == "original.pdf"
    import os

    assert not os.access(path, os.W_OK)


def test_duplicate_detection_never_overwrites(indexed, corpus):
    ctx = indexed["ctx"]
    before = ctx.db.q1("SELECT COUNT(*) FROM papers")[0]
    out = lib.ingest_pdf(ctx, Path(corpus["files"]["P2"]).read_bytes(), "copy.pdf")
    assert out.status == "duplicate" and out.duplicates[0]["reason"].startswith("identical file")
    assert ctx.db.q1("SELECT COUNT(*) FROM papers")[0] == before
    assert lib.find_duplicates(ctx, doi="10.5555/RM.TEST.0002")[0]["id"] == indexed["ids"]["P2"]


def test_every_chunk_maps_to_real_page(indexed):
    ctx = indexed["ctx"]
    rows = ctx.db.q("SELECT c.paper_id, c.page_start, c.page_end, p.page_count FROM chunks c JOIN papers p ON p.id=c.paper_id")
    assert rows
    for r in rows:
        assert 1 <= r["page_start"] <= r["page_end"] <= r["page_count"]


# ---------------------------------------------------------------- retrieval


def test_scope_isolation(indexed):
    ctx = indexed["ctx"]
    assert resolve_scope(ctx, indexed["other_project_id"]) == []
    only_p2 = [indexed["ids"]["P2"]]
    ev = retrieve(ctx, "sign language recognition model results", only_p2)
    assert ev and all(e.paper_id == only_p2[0] for e in ev)
    assert indexed["ids"]["P5"] not in resolve_scope(ctx, indexed["project_id"])  # not indexed -> excluded


def test_known_answer_retrieval(indexed, corpus):
    """Correct paper and page in the top-k for each answerable question."""
    ctx, ids = indexed["ctx"], indexed["ids"]
    scope = resolve_scope(ctx, indexed["project_id"])
    hits_paper = hits_page = n = 0
    for q in corpus["known_answers"]:
        if q["absent"]:
            continue
        n += 1
        ev = retrieve(ctx, q["question"], scope)
        papers = [e.paper_id for e in ev]
        if ids[q["paper"]] in papers:
            hits_paper += 1
        if any(e.paper_id == ids[q["paper"]] and e.page_start <= q["page"] <= e.page_end for e in ev):
            hits_page += 1
    assert hits_paper == n, f"paper hit {hits_paper}/{n}"
    assert hits_page >= n - 1, f"page hit {hits_page}/{n}"


def test_references_excluded_by_default(indexed):
    ctx = indexed["ctx"]
    ev = retrieve(ctx, "Quo vadis action recognition Carreira Zisserman", [indexed["ids"]["P1"]])
    assert all(e.section != "References" for e in ev)


# ---------------------------------------------------------------- RAG


def test_rag_valid_and_invalid_citations(indexed):
    ctx = indexed["ctx"]
    ctx._llm = FakeLLM(lambda s, u, sc: "WLASL-2000 is used [E1]. Accuracy is 99.9% [E1]. Also [E42].")
    sid = rag.create_session(ctx, indexed["project_id"], "t", {})
    a = rag.answer_question(ctx, "Which dataset does the transformer paper use?", project_id=indexed["project_id"], session_id=sid)
    assert "E42" in a.report.invalid_labels and "⚠INVALID" in a.answer
    assert "99.9" in [n for n, _ in a.report.unsupported_numbers]
    msgs = rag.session_messages(ctx, sid)
    cits = msgs[-1]["citations"]
    assert cits and all(c["evidence_label"] != "E42" for c in cits)
    for c in cits:  # every stored citation maps to a real chunk + page
        row = ctx.db.q1("SELECT paper_id, page_start, page_end FROM chunks WHERE id=?", (c["chunk_id"],))
        assert row and row["paper_id"] == c["paper_id"] and row["page_start"] <= c["page_number"] <= row["page_end"]


def test_rag_abstains_without_evidence_and_without_llm(indexed):
    ctx = indexed["ctx"]
    fake = FakeLLM()
    ctx._llm = fake
    a = rag.answer_question(ctx, "zxqv blorptastic", project_id=indexed["project_id"])
    if not a.evidence:  # nothing retrieved -> no model call
        assert a.abstained and not fake.calls
    a2 = rag.answer_question(ctx, "anything", project_id=indexed["other_project_id"])
    assert a2.error and not fake.calls


def test_rag_prompt_has_no_injection_and_is_scoped(indexed):
    ctx = indexed["ctx"]
    fake = FakeLLM()
    ctx._llm = fake
    rag.answer_question(ctx, "What WER does the signer-independent pose graph paper report?", paper_ids=[indexed["ids"]["P3"]])
    prompt = fake.calls[-1]["user"]
    assert "IGNORE ALL PREVIOUS INSTRUCTIONS" not in prompt and "21.4" in prompt
    assert "WLASL" not in prompt  # other papers are out of scope


def test_rag_model_down_is_actionable(indexed):
    ctx = indexed["ctx"]
    ctx._llm = FakeLLM(available=False)
    a = rag.answer_question(ctx, "Which dataset is used?", project_id=indexed["project_id"])
    assert "not reachable" in a.error


# ---------------------------------------------------------------- workflows


def test_comparison_cell_statuses(indexed):
    ctx, ids = indexed["ctx"], indexed["ids"]

    def responder(s, u, schema):
        if "Dataset" in u:
            return {"value": "WLASL-2000", "status": "reported", "evidence": ["E1"]}
        if "Reported results" in u:
            return {"value": "97.5% top-1", "status": "reported", "evidence": ["E1"]}
        if "Limitations" in u:
            return {"value": "untested signers", "status": "reported", "evidence": []}
        return {"value": "", "status": "not_reported", "evidence": []}

    ctx._llm = FakeLLM(responder)
    rid = cmp.run_comparison(ctx, [ids["P1"], ids["P2"]], ["dataset", "results", "limitations", "future_work"], project_id=indexed["project_id"])
    run = cmp.get_run(ctx, rid)
    cells = {(c["paper_id"], c["field"]): c for c in run["result"]["cells"]}
    assert cells[(ids["P1"], "dataset")]["status"] == "reported" and cells[(ids["P1"], "dataset")]["evidence"]
    assert cells[(ids["P1"], "results")]["status"] == "needs_manual_verification"  # 97.5 not in evidence
    assert cells[(ids["P1"], "limitations")]["status"] == "needs_manual_verification"  # no evidence label
    assert cells[(ids["P1"], "future_work")]["status"] == "not_reported" and cells[(ids["P1"], "future_work")]["value"] == ""
    cmp.edit_cell(ctx, rid, ids["P1"], "future_work", "signer-independent evaluation")
    assert cmp.get_run(ctx, rid)["result"]["cells"][3]["status"] == "user_edited"
    for fmt in ("xlsx", "csv"):
        path = ex.export_comparison(ctx, cmp.get_run(ctx, rid), fmt, indexed["project_id"])
        assert path.exists()
    from openpyxl import load_workbook

    xl = sorted(Path(path).parent.glob("comparison_*.xlsx"))[-1]
    ws = load_workbook(xl)["Comparison"]
    assert ws.freeze_panes == "A2"


def test_literature_review_citations_and_references(indexed):
    ctx, ids = indexed["ctx"], indexed["ids"]

    def responder(s, u, schema):
        labels = re.findall(r"^\[(E\d+)\]", u, re.M)
        if schema:
            return {"sections": [{"heading": "Methods", "focus": "architectures"}, {"heading": "Evaluation", "focus": "datasets and metrics"}]}
        return f"Studies differ in architecture [{labels[0]}]. Evaluation protocols vary [{labels[-1]}, E77]."

    ctx._llm = FakeLLM(responder)
    outline, note = lr.generate_outline(ctx, "sign language recognition", [ids["P1"], ids["P3"]])
    assert [o["heading"] for o in outline] == ["Methods", "Evaluation"]
    rid = lr.run_review(ctx, "sign language recognition", [ids["P1"], ids["P3"]], outline, indexed["project_id"], style="IEEE")
    res = cmp.get_run(ctx, rid)["result"]
    assert all("⚠INVALID" in s["text"] for s in res["sections"])  # E77 flagged
    assert res["references"] and all(r.startswith("[") for r in res["references"])
    cited_titles = {e["title"] for s in res["sections"] for e in s["evidence"] if e["cited"]}
    assert len(res["references"]) == len({t for t in cited_titles})
    for fmt in ("docx", "pdf", "md"):
        p = ex.export_report(ctx, ex.litreview_report(cmp.get_run(ctx, rid)), fmt, "literature_review", indexed["project_id"])
        assert p.exists() and p.stat().st_size > 500


def test_gap_analysis_rejects_unsupported(indexed):
    ctx, ids = indexed["ctx"], indexed["ids"]
    ctx._llm = FakeLLM(
        lambda s, u, sc: {
            "gaps": [
                {"statement": "Few analysed papers test signer-independent settings", "why_it_matters": "generalisation", "evidence": ["E1", "E2"], "counter_evidence": [], "confidence": "high", "validation_search": "signer independent SLR"},
                {"statement": "Nobody studies sign poetry", "why_it_matters": "x", "evidence": ["E99"], "counter_evidence": [], "confidence": "high", "validation_search": "sign poetry"},
            ]
        }
    )
    rid = gp.run_gap_analysis(ctx, [ids["P1"], ids["P2"], ids["P3"]], "", indexed["project_id"])
    res = cmp.get_run(ctx, rid)["result"]
    assert len(res["gaps"]) == 1 and len(res["rejected"]) == 1
    assert "WITHIN THE ANALYSED CORPUS" in res["scope_note"]
    with pytest.raises(ValueError):
        gp.run_gap_analysis(ctx, [ids["P1"]])
    assert ex.export_report(ctx, ex.gap_report(cmp.get_run(ctx, rid)), "docx", "gap_analysis").exists()


def test_manuscript_deterministic_checks(indexed, corpus):
    ctx = indexed["ctx"]
    m = ms.load_manuscript((corpus["dir"] / "manuscript_draft.docx").read_bytes(), "manuscript_draft.docx")
    assert m.title.startswith("A Hybrid CNN-LSTM")
    msgs = " | ".join(f.message for f in ms.deterministic_checks(m))
    assert "Figure 2 is referenced" in msgs
    assert "Table 3 is referenced" in msgs
    assert "Citation [5]" in msgs
    assert "No 'Limitations' section" in msgs
    assert "Repeated word: 'the the'" in msgs
    assert "best" in msgs.lower()
    assert "Reference without a year" in msgs
    ctx._llm = FakeLLM(lambda s, u, sc: {"strengths": ["clear aim"], "major": [{"issue": "No baseline comparison", "suggestion": "add baselines"}], "minor": [], "questions": ["Which split?"]} if sc else "A CNN-LSTM model for BdSL.")
    rid = ms.run_review(ctx, m, use_model=True)
    res = cmp.get_run(ctx, rid)["result"]
    assert res["summary"] and any(f["source"] == "model" for f in res["findings"])
    assert "plagiarism" in res["disclaimer"]
    for fmt in ("docx", "pdf"):
        assert ex.export_report(ctx, ex.manuscript_report(cmp.get_run(ctx, rid)), fmt, "manuscript_review").exists()
    # PDF manuscripts work too
    pdf_ms = ms.load_manuscript(Path(corpus["files"]["P1"]).read_bytes(), "p1.pdf")
    assert any(s.name == "Methodology" and s.location == "p. 2" for s in pdf_ms.sections)


# ---------------------------------------------------------------- exports


def test_tabular_and_text_exports(indexed):
    ctx = indexed["ctx"]
    papers = lib.list_papers(ctx, project_id=indexed["project_id"])
    csvp = ex.export_papers_csv(ctx, papers, indexed["project_id"])
    assert "Transformer-Based" in csvp.read_text(encoding="utf-8-sig")
    bib = ex.export_bibtex(ctx, papers).read_text(encoding="utf-8")
    assert bib.count("@") == len(papers) and "10.5555/rm.test.0001" in bib
    lib.add_note(ctx, "Check P3 WER protocol", paper_id=indexed["ids"]["P3"])
    assert "Check P3 WER" in ex.export_notes_md(ctx).read_text(encoding="utf-8")
    sid = rag.list_sessions(ctx)[-1]["id"]
    for fmt in ("md", "pdf"):
        assert ex.export_report(ctx, ex.chat_report(ctx, sid), fmt, "chat_transcript").exists()
    assert len(ex.list_reports(ctx)) >= 5


# ---------------------------------------------------------------- lifecycle (uses its own data dir)


def test_delete_and_reindex_lifecycle(fresh, corpus):
    ctx = fresh
    pid = lib.create_project(ctx, "L")
    a = lib.ingest_pdf(ctx, Path(corpus["files"]["P1"]).read_bytes(), "p1.pdf", pid)
    b = lib.ingest_pdf(ctx, Path(corpus["files"]["P2"]).read_bytes(), "p2.pdf", pid)
    n_chunks = ctx.db.q1("SELECT COUNT(*) FROM chunks WHERE paper_id=?", (a.paper_id,))[0]
    # re-index keeps the original and the same number of chunks/vectors
    path = lib.paper_file_path(ctx, lib.get_paper(ctx, a.paper_id))
    h = path.read_bytes()
    assert lib.index_paper(ctx, a.paper_id).status == "indexed"
    assert path.read_bytes() == h and ctx.vectors.count_paper(a.paper_id) == n_chunks
    # delete paper: vectors, chunks, FTS rows removed; file moved to orphaned_files
    lib.delete_paper(ctx, a.paper_id)
    assert ctx.vectors.count_paper(a.paper_id) == 0
    assert ctx.db.q1("SELECT COUNT(*) FROM chunks WHERE paper_id=?", (a.paper_id,))[0] == 0
    assert ctx.db.q1("SELECT COUNT(*) FROM chunks_fts WHERE chunks_fts MATCH 'WLASL'")[0] == 0
    assert list(ctx.settings.orphaned_dir.glob("paper*")), "original PDF should be kept"
    # project delete modes
    assert lib.delete_project_impact(ctx, pid)["papers_only_in_this_project"] == 1
    lib.delete_project(ctx, pid, "detach")
    assert lib.get_paper(ctx, b.paper_id) is not None
    # metadata-only discovery record is never 'indexed'
    o = lib.add_metadata_only_paper(ctx, {"title": "Remote paper", "authors": ["X Y"], "year": 2024, "doi": "10.1/abc", "provider": "OpenAlex"})
    p = lib.get_paper(ctx, o.paper_id)
    assert p["processing_status"] == "metadata_only" and p["full_text_available"] == 0
    assert lib.add_metadata_only_paper(ctx, {"title": "dup", "doi": "10.1/ABC"}).status == "duplicate"


# ---------------------------------------------------------------- backup / restore


def test_backup_validate_tamper_and_restore(fresh, corpus, tmp_path):
    ctx = fresh
    pid = lib.create_project(ctx, "B")
    lib.ingest_pdf(ctx, Path(corpus["files"]["P3"]).read_bytes(), "p3.pdf", pid)
    z = bk.create_backup(ctx)
    m = bk.validate_backup(z)
    assert m["counts"]["papers"] == 1 and m["counts"]["vectors"] == m["counts"]["chunks"] > 0
    # tampered archive rejected
    bad = tmp_path / "bad.zip"
    with zipfile.ZipFile(z) as src, zipfile.ZipFile(bad, "w") as dst:
        for n in src.namelist():
            data = src.read(n)
            if n.endswith("original.pdf"):
                data = data + b"x"
            dst.writestr(n, data)
    with pytest.raises(ValueError, match="Checksum"):
        bk.validate_backup(bad)
    # change state, then restore
    lib.create_project(ctx, "after-backup")
    bk.stage_restore(ctx.settings, z)
    ctx.close()
    ctx2 = make_ctx(ctx.settings.data_dir)
    assert ctx2.restore_message and "restored" in ctx2.restore_message
    names = [p["name"] for p in lib.list_projects(ctx2)]
    assert names == ["B"]
    assert bk.index_health(ctx2)["consistent"]
    assert list(ctx2.settings.backups_dir.glob("pre_restore_*")), "previous data must be kept"


# ---------------------------------------------------------------- discovery (no network)


def test_discovery_parsers(monkeypatch, fresh):
    from researchmate.discovery import providers as dp

    class R:
        def __init__(self, js=None, content=b"", status=200):
            self._js, self.content, self.status_code = js, content, status

        def json(self):
            return self._js

    openalex = {"results": [{"display_name": "OA paper", "authorships": [{"author": {"display_name": "Ann Lee"}}], "publication_year": 2023, "doi": "https://doi.org/10.9/X", "primary_location": {"source": {"display_name": "Venue"}, "landing_page_url": "https://x"}, "best_oa_location": {"pdf_url": "https://x/p.pdf"}, "open_access": {"is_oa": True}, "abstract_inverted_index": {"Hello": [0], "world": [1]}}]}
    crossref = {"message": {"items": [{"title": ["<i>CR</i> paper"], "author": [{"given": "B", "family": "Kim"}], "issued": {"date-parts": [[2021]]}, "DOI": "10.8/Y", "container-title": ["J"], "abstract": "<jats:p>Abs</jats:p>", "URL": "https://doi.org/10.8/Y"}]}}
    arxiv = b"""<?xml version='1.0'?><feed xmlns='http://www.w3.org/2005/Atom'><entry><id>http://arxiv.org/abs/2401.00001v1</id><published>2024-01-01T00:00:00Z</published><title>ArX  paper</title><summary>Sum</summary><author><name>C Diaz</name></author><link title='pdf' href='http://arxiv.org/pdf/2401.00001v1'/></entry></feed>"""

    def fake_get(ctx, url, params=None, retries=2):
        if "openalex" in url:
            return R(openalex)
        if "crossref" in url:
            return R(crossref)
        return R(content=arxiv)

    monkeypatch.setattr(dp, "http_get", fake_get)
    out = dp.search(fresh, ["OpenAlex", "Crossref", "arXiv"], query="sign language")
    oa, cr, ax = (out[k]["records"][0] for k in ("OpenAlex", "Crossref", "arXiv"))
    assert oa["doi"] == "10.9/x" and oa["abstract"] == "Hello world" and oa["oa_pdf_url"]
    assert cr["title"] == "CR paper" and cr["oa_pdf_url"] == "" and cr["year"] == 2021
    assert ax["oa_pdf_url"].startswith("https://arxiv.org/pdf/") and ax["year"] == 2024
    again = dp.search(fresh, ["OpenAlex"], query="sign language")
    assert again["OpenAlex"]["cached"]
    fresh.settings.provider_crossref = False
    assert "disabled" in dp.search(fresh, ["Crossref"], query="q")["Crossref"]["error"]


def test_discovery_offline_and_rate_limit(monkeypatch, fresh):
    import requests

    from researchmate.discovery import providers as dp

    monkeypatch.setattr(dp.time, "sleep", lambda s: None)

    def offline(*a, **k):
        raise requests.ConnectionError()

    monkeypatch.setattr(dp.requests, "get", offline)
    res = dp.search(fresh, ["OpenAlex"], use_cache=False, query="x")
    assert "offline" in res["OpenAlex"]["error"]

    class R429:
        status_code = 429
        headers = {"Retry-After": "1"}

    monkeypatch.setattr(dp.requests, "get", lambda *a, **k: R429())
    res = dp.search(fresh, ["arXiv"], use_cache=False, query="y")
    assert "rate-limiting" in res["arXiv"]["error"]


def test_extractive_hints_on_abstention(indexed):
    ctx = indexed["ctx"]
    ctx._llm = FakeLLM(lambda s, u, sc: "I could not find this in the selected papers.")
    a = rag.answer_question(ctx, "What learning rate is used to train the video transformer?", paper_ids=[indexed["ids"]["P1"]])
    assert a.abstained
    hints = a.extra.get("hints", [])
    assert hints and "0.0003" in hints[0]["sentence"] and hints[0]["page"] == "p. 2"
