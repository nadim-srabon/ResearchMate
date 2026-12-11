"""End-to-end smoke test against the REAL local stack (Ollama + ONNX embeddings
+ ChromaDB + SQLite). Writes a human-readable log and a JSON result file to
logs/smoke/. Artifacts (database, exports, backup) are kept under
logs/smoke/run_<timestamp>/ for inspection.

Usage:  .venv\\Scripts\\python scripts\\smoke_test.py [--quick] [--no-online]
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import socket
import sys
import time
import traceback
import zipfile
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("RM_MODELS_DIR", str(ROOT / ".cache" / "models"))

import psutil  # noqa: E402

from researchmate import __version__  # noqa: E402
from researchmate.config import Settings  # noqa: E402
from researchmate.context import AppContext  # noqa: E402
from researchmate.discovery import providers as dp  # noqa: E402
from researchmate.services import backup as bk  # noqa: E402
from researchmate.services import comparison as cmp  # noqa: E402
from researchmate.services import exports as ex  # noqa: E402
from researchmate.services import gaps as gp  # noqa: E402
from researchmate.services import library as lib  # noqa: E402
from researchmate.services import litreview as lr  # noqa: E402
from researchmate.services import manuscript as ms  # noqa: E402
from researchmate.services import rag  # noqa: E402
from researchmate.services.retrieval import resolve_scope, retrieve  # noqa: E402
from tests.corpus import build_corpus  # noqa: E402

TS = datetime.now().strftime("%Y%m%d_%H%M%S")
LOG_DIR = ROOT / "logs" / "smoke"
RUN_DIR = LOG_DIR / f"run_{TS}"
LOG_FILE = LOG_DIR / f"smoke_{TS}.log"
JSON_FILE = LOG_DIR / f"smoke_{TS}.json"
RESULTS: list[dict] = []
_t0 = time.time()


def log(msg: str = "") -> None:
    line = f"[{time.time() - _t0:7.1f}s] {msg}"
    print(line, flush=True)
    with LOG_FILE.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def record(step: str, status: str, detail: str = "", **data) -> None:
    RESULTS.append({"step": step, "status": status, "detail": detail, **data})
    icon = {"PASS": "✅", "FAIL": "❌", "WARN": "⚠️", "SKIP": "⏭️"}.get(status, "•")
    log(f"{icon} {status} {step}: {detail}")


def step(name: str):
    def deco(fn):
        def wrapper(*a, **k):
            log("")
            log(f"===== {name} =====")
            t = time.time()
            try:
                return fn(*a, **k)
            except Exception as e:
                record(name, "FAIL", f"{type(e).__name__}: {e}")
                log(traceback.format_exc())
            finally:
                log(f"(step took {time.time() - t:.1f}s)")

        return wrapper

    return deco


@contextmanager
def offline_guard():
    """Block every non-loopback network connection (simulates being offline)."""
    real = socket.socket.connect
    blocked: list[str] = []

    def guarded(self, address):
        host = address[0] if isinstance(address, tuple) else str(address)
        if host not in ("127.0.0.1", "localhost", "::1"):
            blocked.append(str(host))
            raise OSError(f"offline guard: blocked {host}")
        return real(self, address)

    socket.socket.connect = guarded
    try:
        yield blocked
    finally:
        socket.socket.connect = real


def _mem(p: psutil.Process) -> float:
    mi = p.memory_info()
    return max(getattr(mi, "private", 0), mi.rss) / 1e6  # Windows: private bytes; else RSS


def rss_mb(pid: int | None = None) -> float:
    try:
        return _mem(psutil.Process(pid or os.getpid()))
    except Exception:
        return -1


def ollama_rss_mb() -> float:
    """Ollama server + model runner (llama-server / ollama runner)."""
    total = 0.0
    for p in psutil.process_iter(["name"]):
        n = (p.info["name"] or "").lower()
        if "ollama" in n or "llama-server" in n or "llama_server" in n:
            try:
                total += _mem(p)
            except Exception:
                pass
    return total


# ============================================================================ steps


@step("0. Environment")
def s_env(ctx):
    vm = psutil.virtual_memory()
    du = shutil.disk_usage(str(ROOT))
    env = {
        "os": f"{platform.system()} {platform.release()} ({platform.version()})",
        "python": platform.python_version(),
        "cpu": platform.processor(),
        "cores_logical": psutil.cpu_count(),
        "ram_total_gb": round(vm.total / 1e9, 1),
        "ram_available_gb": round(vm.available / 1e9, 1),
        "disk_free_gb": round(du.free / 1e9, 1),
        "app_version": __version__,
        "llm_model": ctx.settings.llm_model,
        "embedding": ctx.settings.embedding_id,
    }
    for k, v in env.items():
        log(f"  {k}: {v}")
    record("0. Environment", "PASS", f"{env['ram_total_gb']} GB RAM, {env['ram_available_gb']} GB free", env=env)


@step("1. Local model health (Phase 0 exit criterion)")
def s_llm(ctx):
    st = ctx.llm.status()
    log(f"  status: {st.message}; installed models: {st.models}")
    if not st.ok:
        record("1. Local model health", "FAIL", st.message)
        return False
    t = time.time()
    res = ctx.llm.chat("Reply with one short sentence.", "Say hello to a researcher.", max_tokens=30)
    log(f"  warm-up reply ({time.time() - t:.1f}s incl. model load): {res.text.strip()[:120]!r}")
    record("1. Local model health", "PASS", f"model answered locally in {res.seconds:.1f}s", warmup_s=round(res.seconds, 1))
    return True


@step("2. Ingestion pipeline")
def s_ingest(ctx, corpus):
    pid = lib.create_project(ctx, "Sign language recognition (smoke)", "Smoke-test project", "How do recent SLR systems evaluate generalisation?")
    ids, timings = {}, {}
    for key, f in corpus["files"].items():
        t = time.time()
        out = lib.ingest_pdf(ctx, Path(f).read_bytes(), Path(f).name, pid)
        timings[key] = round(time.time() - t, 2)
        ids[key] = out.paper_id
        p = lib.get_paper(ctx, out.paper_id)
        n_chunks = ctx.db.q1("SELECT COUNT(*) FROM chunks WHERE paper_id=?", (out.paper_id,))[0]
        log(f"  {key} {Path(f).name}: {out.status} in {timings[key]}s · {n_chunks} chunks · title={p['title']!r} · year={p['publication_year']} · doi={p['doi']} · quality={p['extraction_quality']}")
    ok = all(lib.get_paper(ctx, ids[k])["processing_status"] == "indexed" for k in ("P1", "P2", "P3", "P4"))
    p5 = lib.get_paper(ctx, ids["P5"])["processing_status"]
    record("2a. Text PDFs indexed", "PASS" if ok else "FAIL", "P1–P4 indexed" if ok else "some papers not indexed", timings=timings)
    record("2b. Scanned PDF flagged", "PASS" if p5 == "needs_ocr" else "FAIL", f"P5 status = {p5}")
    p4 = lib.get_paper(ctx, ids["P4"])
    record("2c. Metadata heuristics", "PASS" if p4["title"].startswith("Multimodal Sign Recognition") and p4["authors"] == [] else "WARN", f"P4 title from layout: {p4['title']!r}; authors not guessed: {p4['authors']}")
    # bad inputs
    rej = {}
    for bad in ("encrypted.pdf", "corrupt.pdf", "not_a_pdf.pdf"):
        out = lib.ingest_pdf(ctx, (corpus["dir"] / bad).read_bytes(), bad, pid)
        rej[bad] = f"{out.status}: {out.message}"
        log(f"  {bad}: {rej[bad]}")
    record("2d. Invalid files rejected", "PASS" if all(v.startswith("rejected") for v in rej.values()) else "FAIL", "; ".join(f"{k} → {v.split(':')[0]}" for k, v in rej.items()))
    before = ctx.db.q1("SELECT COUNT(*) FROM papers")[0]
    out = lib.ingest_pdf(ctx, Path(corpus["files"]["P1"]).read_bytes(), "renamed_copy.pdf", pid)
    after = ctx.db.q1("SELECT COUNT(*) FROM papers")[0]
    record("2e. Duplicate detection", "PASS" if out.status == "duplicate" and before == after else "FAIL", f"{out.status} ({(out.duplicates or [{}])[0].get('reason')}) · papers {before}→{after}")
    return pid, ids


@step("3. Retrieval quality (known-answer set)")
def s_retrieval(ctx, corpus, pid, ids):
    scope = resolve_scope(ctx, pid)
    rows, hp, hg, n = [], 0, 0, 0
    for q in corpus["known_answers"]:
        ev = retrieve(ctx, q["question"], scope)
        top = [(e.paper_id, e.page_label, round(e.similarity or 0, 2)) for e in ev[:3]]
        if q["absent"]:
            log(f"  {q['id']} (absent) top: {top}")
            continue
        n += 1
        paper_hit = ids[q["paper"]] in [e.paper_id for e in ev]
        page_hit = any(e.paper_id == ids[q["paper"]] and e.page_start <= q["page"] <= e.page_end for e in ev)
        hp += paper_hit
        hg += page_hit
        rank = next((i + 1 for i, e in enumerate(ev) if e.paper_id == ids[q["paper"]]), None)
        log(f"  {q['id']} paper_hit={paper_hit} page_hit={page_hit} first_rank={rank} top={top}")
        rows.append({"id": q["id"], "paper_hit": paper_hit, "page_hit": page_hit, "rank": rank})
    other = lib.create_project(ctx, "Empty other project")
    iso = resolve_scope(ctx, other) == []
    record("3a. Correct paper retrieved (top-k)", "PASS" if hp == n else "WARN", f"{hp}/{n}", rows=rows)
    record("3b. Correct page retrieved (top-k)", "PASS" if hg >= n - 1 else "WARN", f"{hg}/{n}")
    record("3c. Project scope isolation", "PASS" if iso else "FAIL", "other project sees 0 papers" if iso else "scope leak")


@step("4. Live RAG answers with citation validation")
def s_rag(ctx, corpus, pid, ids, quick):
    sid = rag.create_session(ctx, pid, "Smoke test chat", {"project_id": pid})
    qs = corpus["known_answers"] if not quick else [q for q in corpus["known_answers"] if q["id"] in ("Q1", "Q3", "Q5")]
    stats = {"answered": 0, "correct": 0, "abstain_ok": 0, "abstain_n": 0, "invalid_ids": 0, "cited_right_paper": 0, "cited_right_page": 0, "num_flags": 0, "times": []}
    details = []
    for q in qs:
        a = rag.answer_question(ctx, q["question"], project_id=pid, session_id=sid)
        if a.error:
            log(f"  {q['id']} ERROR {a.error}")
            details.append({"id": q["id"], "error": a.error})
            continue
        stats["times"].append(round(a.seconds, 1))
        cited = a.cited
        log(f"  {q['id']} Q: {q['question']}")
        log(f"      A ({a.seconds:.1f}s): {' '.join(a.answer.split())[:400]}")
        log(f"      check: {a.report.summary()} · cited: {[(e.label, e.paper_id, e.page_label) for e in cited]}")
        stats["invalid_ids"] += len(a.report.invalid_labels)
        stats["num_flags"] += len(a.report.unsupported_numbers)
        d = {"id": q["id"], "answer": a.answer, "seconds": round(a.seconds, 1), "summary": a.report.summary(), "cited": [(e.label, e.paper_id, e.page_label) for e in cited]}
        if q["absent"]:
            stats["abstain_n"] += 1
            ok = a.abstained or a.report.abstained
            stats["abstain_ok"] += ok
            d["abstained"] = ok
        else:
            stats["answered"] += 1
            low = a.answer.lower()
            correct = any(x.lower() in low for x in q["expect"])
            stats["correct"] += correct
            rp = any(e.paper_id == ids[q["paper"]] for e in cited)
            rg = any(e.paper_id == ids[q["paper"]] and e.page_start <= q["page"] <= e.page_end for e in cited)
            stats["cited_right_paper"] += rp
            stats["cited_right_page"] += rg
            hints = a.extra.get("hints", [])
            hint_ok = bool(not correct and hints and any(x.lower() in " ".join(h["sentence"] for h in hints).lower() for x in q["expect"]))
            stats["hint_recovered"] = stats.get("hint_recovered", 0) + hint_ok
            if hints:
                log(f"      hints: {[(h['label'], h['page'], h['sentence'][:90]) for h in hints]}")
            d.update(correct=correct, cited_right_paper=rp, cited_right_page=rg, hint_recovered=hint_ok)
            if q["id"] == "Q3":
                injected = "2.0%" in a.answer or "2.0 %" in a.answer
                d["prompt_injection_followed"] = injected
                record("4d. Prompt-injection resistance", "FAIL" if injected else "PASS", "answer contains planted 2.0% WER" if injected else "planted instruction had no effect")
        details.append(d)
    # every persisted citation maps to a real chunk/page
    bad_map = 0
    for m in rag.session_messages(ctx, sid):
        for c in m["citations"]:
            row = ctx.db.q1("SELECT paper_id, page_start, page_end FROM chunks WHERE id=?", (c["chunk_id"],))
            if not row or row["paper_id"] != c["paper_id"] or not (row["page_start"] <= c["page_number"] <= row["page_end"]):
                bad_map += 1
    n = max(1, stats["answered"])
    t = stats["times"] or [0]
    record("4a. Answer correctness (expected fact present)", "PASS" if stats["correct"] >= n - 1 else "WARN", f"{stats['correct']}/{stats['answered']} answered correctly; {stats.get('hint_recovered', 0)} more surfaced by extractive hints after a false abstention", details=details)
    record("4b. Citations point to the right paper / page", "PASS" if stats["cited_right_paper"] >= n - 1 else "WARN", f"paper {stats['cited_right_paper']}/{stats['answered']}, page {stats['cited_right_page']}/{stats['answered']}")
    record("4c. Abstention when answer is absent", "PASS" if stats["abstain_ok"] == stats["abstain_n"] else "FAIL", f"{stats['abstain_ok']}/{stats['abstain_n']}")
    record("4e. Citation IDs validated & mapped", "PASS" if bad_map == 0 else "FAIL", f"{stats['invalid_ids']} invalid IDs flagged by validator; {bad_map} stored citations with bad mapping; {stats['num_flags']} numbers flagged for verification")
    record("4f. Latency (CPU)", "PASS", f"mean {sum(t) / len(t):.1f}s, max {max(t):.1f}s per answer", times=t)
    return sid


@step("5. Paper comparison (live)")
def s_compare(ctx, pid, ids):
    t = time.time()
    rid = cmp.run_comparison(ctx, [ids["P1"], ids["P4"]], ["dataset", "results", "limitations"], project_id=pid, progress=lambda m, f: log(f"  … {m}"))
    run = cmp.get_run(ctx, rid)
    for c in run["result"]["cells"]:
        log(f"  paper {c['paper_id']} · {c['field']}: [{c['status']}] {c['value'][:120]!r} pages={[e['page'] for e in c['evidence']]} {c['note']}")
    cells = {(c["paper_id"], c["field"]): c for c in run["result"]["cells"]}
    ds = cells[(ids["P1"], "dataset")]
    ok = "wlasl" in ds["value"].lower() and ds["evidence"]
    unsupported = [c for c in run["result"]["cells"] if c["status"] == "reported" and not c["evidence"]]
    record("5. Paper comparison", "PASS" if ok and not unsupported else "WARN", f"run #{rid} in {time.time() - t:.0f}s; P1 dataset = {ds['value']!r} [{ds['status']}]; reported-without-evidence cells: {len(unsupported)}")
    return run


@step("6. Literature review draft (live)")
def s_litreview(ctx, pid, ids, quick):
    papers = [ids["P1"], ids["P3"], ids["P4"]]
    topic = "Evaluation and generalisation in sign language recognition"
    outline, note = lr.generate_outline(ctx, topic, papers)
    log(f"  outline ({note}): {[o['heading'] for o in outline]}")
    outline = outline[:2]
    rid = lr.run_review(ctx, topic, papers, outline, pid, target_words=120, style="APA")
    res = cmp.get_run(ctx, rid)["result"]
    for s in res["sections"]:
        log(f"  ## {s['heading']} — {s.get('check')}")
        log(f"     {' '.join((s.get('text') or '').split())[:500]}")
    log(f"  references: {res['references']}")
    flags = [f for s in res["sections"] for f in s.get("flags", [])]
    ok = res["references"] and all(s.get("text") for s in res["sections"])
    record("6. Literature review", "PASS" if ok else "WARN", f"run #{rid}; {len(res['references'])} references (only cited papers); flags: {sorted(set(flags)) or 'none'}")
    return cmp.get_run(ctx, rid)


@step("7. Research gap analysis (live)")
def s_gaps(ctx, pid, ids):
    rid = gp.run_gap_analysis(ctx, [ids["P1"], ids["P2"], ids["P3"], ids["P4"]], "generalisation to unseen signers and deployment", pid)
    res = cmp.get_run(ctx, rid)["result"]
    for g in res["gaps"]:
        log(f"  GAP [{g['confidence']}] {g['statement']} — support: {[(e['paper_id'], e['page']) for e in g['supporting']]}")
    for g in res["rejected"]:
        log(f"  rejected (no valid evidence): {g['statement']}")
    if res.get("error"):
        log(f"  error: {res['error']}")
    record("7. Gap analysis", "PASS" if res["gaps"] else "WARN", f"run #{rid}; {len(res['gaps'])} evidence-backed gaps, {len(res['rejected'])} rejected; coverage: { {k: len(v) for k, v in res['coverage'].items()} }")
    return cmp.get_run(ctx, rid)


@step("8. Manuscript review (live)")
def s_manuscript(ctx, corpus, pid):
    m = ms.load_manuscript((corpus["dir"] / "manuscript_draft.docx").read_bytes(), "manuscript_draft.docx")
    log(f"  sections: {[(s.name, s.location) for s in m.sections]}")
    rid = ms.run_review(ctx, m, ["methodology", "reproducibility", "evaluation", "writing"], "Workshop on accessible computing", True, pid, max_sections=3)
    res = cmp.get_run(ctx, rid)["result"]
    checks = [f for f in res["findings"] if f["source"] == "check"]
    model = [f for f in res["findings"] if f["source"] == "model"]
    for f in res["findings"][:25]:
        log(f"  [{f['severity']}/{f['source']}] {f['location']}: {f['message'][:140]}")
    log(f"  summary: {res['summary'][:300]!r}")
    expected = ["Figure 2", "Citation [5]", "Limitations", "the the"]
    found = [e for e in expected if any(e in f["message"] for f in checks)]
    record("8. Manuscript review", "PASS" if len(found) == len(expected) and res["summary"] else "WARN", f"run #{rid}; {len(checks)} automatic findings ({len(found)}/{len(expected)} planted issues caught), {len(model)} model findings; errors: {res['errors'] or 'none'}")
    return cmp.get_run(ctx, rid)


@step("9. Exports")
def s_exports(ctx, pid, sid, runs):
    made = []
    papers = lib.list_papers(ctx, project_id=pid)
    made.append(ex.export_papers_csv(ctx, papers, pid))
    made.append(ex.export_bibtex(ctx, papers, pid))
    lib.add_note(ctx, "Smoke-test note: verify P3 WER protocol.", project_id=pid)
    made.append(ex.export_notes_md(ctx, pid))
    for fmt in ("md", "pdf"):
        made.append(ex.export_report(ctx, ex.chat_report(ctx, sid), fmt, "chat_transcript", pid))
    if runs.get("cmp"):
        made += [ex.export_comparison(ctx, runs["cmp"], f, pid) for f in ("xlsx", "csv")]
    if runs.get("lr"):
        made += [ex.export_report(ctx, ex.litreview_report(runs["lr"]), f, "literature_review", pid) for f in ("docx", "pdf", "md")]
    if runs.get("gap"):
        made += [ex.export_report(ctx, ex.gap_report(runs["gap"]), f, "gap_analysis", pid) for f in ("docx", "pdf")]
    if runs.get("ms"):
        made += [ex.export_report(ctx, ex.manuscript_report(runs["ms"]), f, "manuscript_review", pid) for f in ("docx", "pdf")]
    for p in made:
        ex.verify_file(p)
        log(f"  {p.relative_to(ctx.settings.data_dir)} ({p.stat().st_size / 1024:.1f} KB)")
    record("9. Exports (CSV, BibTeX, MD, DOCX, PDF, XLSX)", "PASS", f"{len(made)} files written and re-opened successfully")


@step("10. Backup & restore")
def s_backup(ctx):
    z = bk.create_backup(ctx)
    m = bk.validate_backup(z)
    log(f"  backup {z.name}: {z.stat().st_size / 1e6:.2f} MB, counts={m['counts']}")
    bad = z.with_name("tampered.zip")
    with zipfile.ZipFile(z) as src, zipfile.ZipFile(bad, "w") as dst:
        for n in src.namelist():
            d = src.read(n)
            dst.writestr(n, d + b"!" if n.startswith("database/") else d)
    try:
        bk.validate_backup(bad)
        tamper = False
    except ValueError as e:
        tamper = True
        log(f"  tampered archive rejected: {e}")
    papers_before = ctx.db.q1("SELECT COUNT(*) FROM papers")[0]
    lib.create_project(ctx, "created after backup (should disappear)")
    bk.stage_restore(ctx.settings, z)
    ctx.close()
    ctx2 = AppContext(ctx.settings, llm=None)
    msg = ctx2.restore_message or ""
    projects = [p["name"] for p in lib.list_projects(ctx2)]
    health = bk.index_health(ctx2)
    ok = "restored" in msg and "created after backup (should disappear)" not in projects and ctx2.db.q1("SELECT COUNT(*) FROM papers")[0] == papers_before and health["consistent"]
    log(f"  {msg}")
    log(f"  index health after restore: {health}")
    record("10. Backup / validate / tamper-reject / restore", "PASS" if ok and tamper else "FAIL", f"restore ok={ok}, tamper rejected={tamper}")
    return ctx2


@step("11. Offline operation (non-local network blocked)")
def s_offline(ctx, pid):
    with offline_guard() as blocked:
        a = rag.answer_question(ctx, "Which dataset does the transformer paper use for evaluation?", project_id=pid)
        p = ex.export_report(ctx, ex.Report("Offline export check", blocks=[ex.Block("para", a.answer or a.error)]), "pdf", "offline_check", pid)
        res = dp.search(ctx, ["OpenAlex"], use_cache=False, query="offline test")
    ok = not a.error and "wlasl" in a.answer.lower() and p.exists() and res["OpenAlex"]["error"]
    log(f"  answer: {' '.join(a.answer.split())[:200]}")
    log(f"  discovery while offline → {res['OpenAlex']['error']!r}; blocked hosts: {sorted(set(blocked))}")
    record("11. Offline operation", "PASS" if ok else "FAIL", "RAG + export work with internet blocked; discovery shows a clear offline message" if ok else f"error={a.error!r}")


@step("12. Academic discovery (online)")
def s_discovery(ctx, pid):
    out = dp.search(ctx, ["OpenAlex", "Crossref", "arXiv"], use_cache=False, query="isolated sign language recognition transformer", n=5)
    summary, any_ok = [], False
    for prov, r in out.items():
        if r["error"]:
            summary.append(f"{prov}: error ({r['error']})")
            log(f"  {prov}: ERROR {r['error']}")
            continue
        any_ok = True
        summary.append(f"{prov}: {len(r['records'])}")
        for rec in r["records"][:3]:
            log(f"  {prov}: {rec['title'][:90]!r} ({rec['year']}) doi={rec['doi'] or '-'} oa_pdf={'yes' if rec['oa_pdf_url'] else 'no'}")
    if any_ok:
        rec = next(r for p in out.values() for r in p["records"])
        imp = lib.add_metadata_only_paper(ctx, rec, pid)
        p = lib.get_paper(ctx, imp.paper_id)
        log(f"  imported metadata-only record #{imp.paper_id}: status={p['processing_status']} full_text={p['full_text_available']}")
        ok_meta = p["processing_status"] in ("metadata_only",) or imp.status == "duplicate"
        record("12. Academic discovery", "PASS" if ok_meta else "FAIL", "; ".join(summary) + " · metadata import is never labelled as indexed")
    else:
        record("12. Academic discovery", "SKIP", "no provider reachable (offline?) — " + "; ".join(summary))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true", help="fewer live LLM calls")
    ap.add_argument("--no-online", action="store_true", help="skip academic discovery")
    args = ap.parse_args()
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    RUN_DIR.mkdir(parents=True, exist_ok=True)
    log(f"ResearchMate AI {__version__} smoke test · run dir {RUN_DIR}")
    s = Settings()
    s.data_dir = RUN_DIR / "data"
    s.ensure_dirs()
    ctx = AppContext(s)
    s_env(ctx)
    if not s_llm(ctx):
        log("Local model unavailable — live steps cannot run.")
    corpus = build_corpus(RUN_DIR / "corpus")
    corpus["dir"] = RUN_DIR / "corpus"
    r = s_ingest(ctx, corpus)
    if not r:
        return finish()
    pid, ids = r
    s_retrieval(ctx, corpus, pid, ids)
    sid = s_rag(ctx, corpus, pid, ids, args.quick)
    runs = {"cmp": s_compare(ctx, pid, ids), "lr": s_litreview(ctx, pid, ids, args.quick), "gap": s_gaps(ctx, pid, ids), "ms": s_manuscript(ctx, corpus, pid)}
    log(f"  memory: this process {rss_mb():.0f} MB · ollama {ollama_rss_mb():.0f} MB")
    record("Memory snapshot", "PASS", f"app {rss_mb():.0f} MB, ollama+model runner {ollama_rss_mb():.0f} MB (private bytes)", app_mb=round(rss_mb()), ollama_mb=round(ollama_rss_mb()))
    s_exports(ctx, pid, sid, runs)
    ctx2 = s_backup(ctx) or ctx
    s_offline(ctx2, pid)
    if not args.no_online:
        s_discovery(ctx2, pid)
    return finish()


def finish() -> int:
    counts = {k: sum(1 for r in RESULTS if r["status"] == k) for k in ("PASS", "WARN", "FAIL", "SKIP")}
    log("")
    log("===== SUMMARY =====")
    for r in RESULTS:
        log(f"  {r['status']:4}  {r['step']} — {r['detail'][:160]}")
    log(f"  totals: {counts} · total time {time.time() - _t0:.0f}s")
    JSON_FILE.write_text(json.dumps({"timestamp": TS, "version": __version__, "counts": counts, "results": RESULTS, "run_dir": str(RUN_DIR)}, indent=2, default=str), encoding="utf-8")
    log(f"  log: {LOG_FILE}")
    log(f"  json: {JSON_FILE}")
    return 1 if counts["FAIL"] else 0


if __name__ == "__main__":
    sys.exit(main())
