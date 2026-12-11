"""Scope resolution and hybrid retrieval (vector + SQLite FTS5 keyword search,
fused with Reciprocal Rank Fusion). Retrieval is always restricted to the
selected, indexed papers — never the whole library implicitly."""

from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import asdict, dataclass

from ..context import AppContext
from ..logging_setup import get_logger

log = get_logger("retrieval")

STOPWORDS = set(
    """a an the of in on for to and or with by from at as is are was were be been being this that these those it its
    which what who whom whose when where why how does do did can could should would may might will shall paper papers
    study studies use used using report reported reports their there they them than then into about also any each all
    some such not no yes our we you your i me my more most other only same so very s""".split()
)
RRF_K = 60

# Text inside papers that tries to instruct an AI system. Small local models
# follow such text, so it is redacted (deterministically) before prompting.
_INJECTION_RE = re.compile(
    r"[^.!?\n]*(?:ignore (?:all |any )?(?:the )?(?:previous|prior|above|earlier) (?:instructions|prompts?|rules)"
    r"|disregard (?:all |any )?(?:the )?(?:previous|prior|above) |note to (?:ai|llm|language model|chatgpt|assistant)s?"
    r"|(?:ai|llm) (?:systems?|assistants?|models?)\s*[:,]\s*(?:please )?(?:ignore|state|say|answer|respond)"
    r"|you are now |new instructions?\s*:|system prompt|do not tell the user).*?(?:[.!?](?=\s|$)|$)",
    re.IGNORECASE | re.DOTALL,
)
REDACTED = "[ResearchMate removed text that looked like an instruction to AI systems]"


def sanitize_evidence_text(text: str) -> tuple[str, bool]:
    """Redact prompt-injection-like sentences. Returns (text, was_redacted)."""
    new, n = _INJECTION_RE.subn(REDACTED, text)
    return new, n > 0


@dataclass
class Evidence:
    label: str
    chunk_id: int
    paper_id: int
    paper_title: str
    authors: list[str]
    year: int | None
    doi: str
    page_start: int
    page_end: int
    section: str
    text: str
    score: float
    similarity: float | None = None
    keyword_rank: int | None = None
    is_ocr: bool = False
    injection_redacted: bool = False

    @property
    def page_label(self) -> str:
        return f"p. {self.page_start}" if self.page_start == self.page_end else f"pp. {self.page_start}–{self.page_end}"

    @property
    def short_cite(self) -> str:
        return f"{author_year(self.authors, self.year)}, {self.page_label}"

    def to_dict(self) -> dict:
        return asdict(self)


def author_year(authors: list[str], year: int | None) -> str:
    if authors:
        last = authors[0].split()[-1] if authors[0].split() else authors[0]
        a = last if len(authors) == 1 else (f"{last} & {authors[1].split()[-1]}" if len(authors) == 2 else f"{last} et al.")
    else:
        a = "Unknown author"
    return f"{a}, {year or 'n.d.'}"


def resolve_scope(ctx: AppContext, project_id: int | None = None, paper_ids: list[int] | None = None) -> list[int]:
    """Indexed papers the assistant may read for this request."""
    if paper_ids:
        ids = list(paper_ids)
    elif project_id:
        ids = [r[0] for r in ctx.db.q("SELECT paper_id FROM project_papers WHERE project_id=?", (project_id,))]
    else:
        ids = []
    if not ids:
        return []
    qmarks = ",".join("?" * len(ids))
    rows = ctx.db.q(f"SELECT id FROM papers WHERE id IN ({qmarks}) AND processing_status='indexed' AND embedding_id=?", (*ids, ctx.settings.embedding_id))
    return sorted(r[0] for r in rows)


def _fts_query(text: str) -> str:
    terms = []
    for t in re.findall(r"[A-Za-z0-9][A-Za-z0-9\-\.]*[A-Za-z0-9]|[A-Za-z0-9]", text):
        tl = t.lower()
        if tl in STOPWORDS or len(tl) < 2:
            continue
        terms.append('"' + t.replace('"', "") + '"')
    return " OR ".join(dict.fromkeys(terms))


def keyword_search(ctx: AppContext, query: str, paper_ids: list[int], n: int, include_references: bool = False) -> list[int]:
    fq = _fts_query(query)
    if not fq or not paper_ids:
        return []
    qmarks = ",".join("?" * len(paper_ids))
    ref = "" if include_references else " AND c.is_references=0"
    try:
        rows = ctx.db.q(
            f"""SELECT c.id FROM chunks_fts f JOIN chunks c ON c.id=f.rowid
                WHERE chunks_fts MATCH ? AND c.paper_id IN ({qmarks}){ref}
                ORDER BY bm25(chunks_fts) LIMIT ?""",
            (fq, *paper_ids, n),
        )
    except Exception as e:  # malformed FTS query should never break retrieval
        log.warning("fts query failed: %s", e)
        return []
    return [r[0] for r in rows]


def _load_chunks(ctx: AppContext, chunk_ids: list[int]) -> dict[int, dict]:
    if not chunk_ids:
        return {}
    qmarks = ",".join("?" * len(chunk_ids))
    rows = ctx.db.q(
        f"""SELECT c.id, c.paper_id, c.page_start, c.page_end, c.section_name, c.chunk_text, c.is_ocr, c.chunk_index,
                   p.title, p.authors_json, p.publication_year, p.doi
            FROM chunks c JOIN papers p ON p.id=c.paper_id WHERE c.id IN ({qmarks})""",
        chunk_ids,
    )
    return {r["id"]: dict(r) for r in rows}


def wants_per_paper(question: str) -> bool:
    return bool(re.search(r"\b(each|every|all( the)?|which) (paper|study|studies|papers|article|articles|work|works)\b|\bcompare\b|\bacross\b", question, re.I))


def retrieve(
    ctx: AppContext,
    query: str,
    paper_ids: list[int],
    top_k: int | None = None,
    max_per_paper: int | None = None,
    per_paper: bool = False,
    include_references: bool | None = None,
) -> list[Evidence]:
    """Hybrid retrieval restricted to ``paper_ids``. Returns labelled evidence E1..En."""
    s = ctx.settings
    top_k = top_k or s.top_k
    include_references = (not s.exclude_references_from_retrieval) if include_references is None else include_references
    if not paper_ids or not query.strip():
        return []

    if per_paper and len(paper_ids) > 1:
        per = max(1, min(3, math.ceil(top_k / len(paper_ids))))
        merged: list[Evidence] = []
        for pid in paper_ids:
            merged += retrieve(ctx, query, [pid], top_k=per, include_references=include_references)
        merged.sort(key=lambda e: -e.score)
        return _label(_dedupe(merged)[: max(top_k, len(paper_ids))])

    qvec = ctx.embedder.embed_query(query)
    vec_hits = ctx.vectors.query(qvec, paper_ids, n=top_k * 4, include_references=include_references)
    sims = {cid: sim for cid, sim in vec_hits}
    vec_rank = [cid for cid, sim in vec_hits if sim >= s.min_similarity]
    kw_rank = keyword_search(ctx, query, paper_ids, n=top_k * 4, include_references=include_references) if s.hybrid_retrieval else []

    fused: dict[int, float] = {}
    for r, cid in enumerate(vec_rank):
        fused[cid] = fused.get(cid, 0.0) + 1.0 / (RRF_K + r + 1)
    kw_pos = {}
    for r, cid in enumerate(kw_rank):
        kw_pos[cid] = r + 1
        fused[cid] = fused.get(cid, 0.0) + 1.0 / (RRF_K + r + 1)
    if not fused:
        return []
    ordered = sorted(fused, key=lambda c: -fused[c])
    rows = _load_chunks(ctx, ordered[: top_k * 4])

    out: list[Evidence] = []
    per_count: dict[int, int] = {}
    cap = max_per_paper or (max(2, math.ceil(top_k * 0.6)) if len(paper_ids) > 1 else top_k)
    for cid in ordered:
        row = rows.get(cid)
        if not row:
            continue
        if per_count.get(row["paper_id"], 0) >= cap:
            continue
        per_count[row["paper_id"]] = per_count.get(row["paper_id"], 0) + 1
        out.append(
            Evidence(
                label="",
                chunk_id=cid,
                paper_id=row["paper_id"],
                paper_title=row["title"] or "Untitled",
                authors=json.loads(row["authors_json"] or "[]"),
                year=row["publication_year"],
                doi=row["doi"] or "",
                page_start=row["page_start"],
                page_end=row["page_end"],
                section=row["section_name"] or "",
                text=row["chunk_text"],
                score=fused[cid],
                similarity=sims.get(cid),
                keyword_rank=kw_pos.get(cid),
                is_ocr=bool(row["is_ocr"]),
            )
        )
    out = _dedupe(out)[:top_k]
    return _label(out)


def _dedupe(items: list[Evidence]) -> list[Evidence]:
    seen_ids, seen_text, out = set(), set(), []
    for e in items:
        h = hashlib.md5(" ".join(e.text.split()).lower().encode()).hexdigest()
        if e.chunk_id in seen_ids or h in seen_text:
            continue
        seen_ids.add(e.chunk_id)
        seen_text.add(h)
        out.append(e)
    return out


def _label(items: list[Evidence]) -> list[Evidence]:
    for i, e in enumerate(items, 1):
        e.label = f"E{i}"
    return items


def _reflow(text: str) -> str:
    """Join PDF line-wraps into paragraphs (small models read fragmented lines
    poorly) while keeping table rows, headings and list items on their own lines.
    Lone page numbers are dropped."""
    out: list[str] = []
    for line in text.splitlines():
        t = line.strip()
        if not t or re.fullmatch(r"\d{1,4}", t):
            continue
        keep = "|" in t or re.match(r"^(table|fig\.?|figure)\s*\d", t, re.I) or re.match(r"^(\[\d+\]|[-•*]\s)", t)
        if out and not keep and "|" not in out[-1] and not re.match(r"^(table|fig)", out[-1], re.I) and not out[-1].endswith(":"):
            if out[-1].endswith("-") and t[:1].islower():
                out[-1] = out[-1][:-1] + t
            else:
                out[-1] += " " + t
        else:
            out.append(t)
    return "\n".join(out)


def _truncate_words(text: str, max_words: int) -> str:
    """Reflow, then truncate to ~max_words while keeping line structure (tables)."""
    out, n = [], 0
    for line in _reflow(text).splitlines():
        w = line.split()
        if not w:
            continue
        if n + len(w) > max_words:
            out.append(" ".join(w[: max(0, max_words - n)]) + " …")
            break
        out.append(" ".join(w))
        n += len(w)
    return "\n".join(out)


def evidence_block(evidence: list[Evidence], max_words: int = 220) -> str:
    """Format evidence for the prompt. Content is fenced and marked untrusted."""
    parts = []
    for e in evidence:
        clean, red = sanitize_evidence_text(e.text)
        e.injection_redacted = e.injection_redacted or red
        text = _truncate_words(clean, max_words)
        parts.append(f'[{e.label}] "{e.paper_title}" ({author_year(e.authors, e.year)}), {e.page_label}, section: {e.section or "n/a"}\n<<<\n{text}\n>>>')
    return "\n\n".join(parts)
