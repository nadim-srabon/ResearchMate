"""Optional online scholarly discovery: OpenAlex, Crossref, arXiv.

Privacy: only the search query and API parameters are sent — never document
text. Results are cached in SQLite with retrieval timestamps. Each provider is
independently switchable; one failing provider never breaks the others.
Semantic Scholar is intentionally not included (usable rate limits require an
API key; see docs/DECISIONS_LOG.md).
"""

from __future__ import annotations

import hashlib
import json
import re
import time
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone

import requests

from .. import __version__
from ..context import AppContext
from ..logging_setup import get_logger, short

log = get_logger("discovery")
TIMEOUT = 15
CACHE_TTL_HOURS = 24 * 7


class DiscoveryError(Exception):
    pass


class RateLimited(DiscoveryError):
    pass


@dataclass
class Record:
    provider: str
    title: str
    authors: list[str] = field(default_factory=list)
    year: int | None = None
    doi: str = ""
    venue: str = ""
    abstract: str = ""
    url: str = ""  # landing page
    oa_pdf_url: str = ""  # only when the provider states an open-access PDF location
    is_oa: bool | None = None
    retrieved_at: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


def _ua(ctx: AppContext) -> dict:
    ua = f"ResearchMateAI/{__version__} (local research assistant"
    if ctx.settings.contact_email:
        ua += f"; mailto:{ctx.settings.contact_email}"
    return {"User-Agent": ua + ")"}


def http_get(ctx: AppContext, url: str, params: dict | None = None, retries: int = 2) -> requests.Response:
    delay = 1.5
    for attempt in range(retries + 1):
        try:
            r = requests.get(url, params=params, headers=_ua(ctx), timeout=TIMEOUT)
        except (requests.ConnectionError, requests.Timeout) as e:
            if attempt == retries:
                raise DiscoveryError("Could not reach the provider — you may be offline. Local features keep working.") from e
            time.sleep(delay)
            delay *= 2
            continue
        if r.status_code == 429:
            wait = min(float(r.headers.get("Retry-After", delay) or delay), 10)
            if attempt == retries:
                raise RateLimited("The provider is rate-limiting requests. Please wait a minute and try again.")
            time.sleep(wait)
            delay *= 2
            continue
        if r.status_code >= 500 and attempt < retries:
            time.sleep(delay)
            delay *= 2
            continue
        if r.status_code in (401, 403):
            raise DiscoveryError(f"The provider refused the request ({r.status_code}); its access terms may have changed.")
        if r.status_code == 404:
            return r
        if r.status_code >= 400:
            raise DiscoveryError(f"Provider error {r.status_code}.")
        return r
    raise DiscoveryError("Request failed.")


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def _strip_tags(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", s or "")).strip()


# ------------------------------------------------------------------ OpenAlex


def _openalex_abstract(inv: dict | None) -> str:
    if not inv:
        return ""
    pos = []
    for word, idxs in inv.items():
        for i in idxs:
            pos.append((i, word))
    return " ".join(w for _, w in sorted(pos))


def search_openalex(ctx: AppContext, query: str = "", author: str = "", doi: str = "", year_from: int | None = None, year_to: int | None = None, oa_only: bool = False, n: int = 10) -> list[Record]:
    base = "https://api.openalex.org/works"
    params: dict = {"per-page": n}
    if ctx.settings.contact_email:
        params["mailto"] = ctx.settings.contact_email
    if doi:
        r = http_get(ctx, f"{base}/https://doi.org/{doi.strip()}", params={k: v for k, v in params.items() if k == "mailto"})
        items = [r.json()] if r.status_code == 200 else []
    else:
        filters = []
        if author:
            filters.append(f"raw_author_name.search:{author}")
        if year_from:
            filters.append(f"from_publication_date:{year_from}-01-01")
        if year_to:
            filters.append(f"to_publication_date:{year_to}-12-31")
        if oa_only:
            filters.append("is_oa:true")
        if filters:
            params["filter"] = ",".join(filters)
        if query:
            params["search"] = query
        items = http_get(ctx, base, params).json().get("results", [])
    out = []
    for w in items:
        loc = w.get("primary_location") or {}
        best = w.get("best_oa_location") or {}
        oa = w.get("open_access") or {}
        out.append(
            Record(
                provider="OpenAlex",
                title=w.get("display_name") or w.get("title") or "Untitled",
                authors=[a.get("author", {}).get("display_name", "") for a in w.get("authorships", []) if a.get("author")],
                year=w.get("publication_year"),
                doi=(w.get("doi") or "").replace("https://doi.org/", "").lower(),
                venue=((loc.get("source") or {}).get("display_name") or ""),
                abstract=_openalex_abstract(w.get("abstract_inverted_index")),
                url=loc.get("landing_page_url") or w.get("id") or "",
                oa_pdf_url=best.get("pdf_url") or "",
                is_oa=oa.get("is_oa"),
                retrieved_at=_now(),
            )
        )
    return out


# ------------------------------------------------------------------ Crossref


def search_crossref(ctx: AppContext, query: str = "", author: str = "", doi: str = "", year_from: int | None = None, year_to: int | None = None, oa_only: bool = False, n: int = 10) -> list[Record]:
    base = "https://api.crossref.org/works"
    params: dict = {}
    if ctx.settings.contact_email:
        params["mailto"] = ctx.settings.contact_email
    if doi:
        r = http_get(ctx, f"{base}/{doi.strip()}", params)
        items = [r.json().get("message", {})] if r.status_code == 200 else []
    else:
        params["rows"] = n
        if query:
            params["query.bibliographic"] = query
        if author:
            params["query.author"] = author
        f = []
        if year_from:
            f.append(f"from-pub-date:{year_from}")
        if year_to:
            f.append(f"until-pub-date:{year_to}")
        if f:
            params["filter"] = ",".join(f)
        items = http_get(ctx, base, params).json().get("message", {}).get("items", [])
    out = []
    for it in items:
        yr = None
        for k in ("published-print", "published-online", "issued", "created"):
            dp = (it.get(k) or {}).get("date-parts")
            if dp and dp[0] and dp[0][0]:
                yr = int(dp[0][0])
                break
        out.append(
            Record(
                provider="Crossref",
                title=_strip_tags((it.get("title") or ["Untitled"])[0]),
                authors=[" ".join(x for x in (a.get("given", ""), a.get("family", "")) if x).strip() for a in it.get("author", [])],
                year=yr,
                doi=(it.get("DOI") or "").lower(),
                venue=(it.get("container-title") or [""])[0] if it.get("container-title") else "",
                abstract=_strip_tags(it.get("abstract", "")),
                url=it.get("URL") or "",
                oa_pdf_url="",  # Crossref does not verify open access; never assume it
                is_oa=None,
                retrieved_at=_now(),
            )
        )
    if oa_only:
        out = []  # Crossref metadata cannot confirm OA status
    return out


# ------------------------------------------------------------------ arXiv

_ATOM = {"a": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}


def search_arxiv(ctx: AppContext, query: str = "", author: str = "", doi: str = "", year_from: int | None = None, year_to: int | None = None, oa_only: bool = False, n: int = 10) -> list[Record]:
    terms = []
    if query:
        terms.append("all:" + " AND all:".join(re.findall(r"[\w\-]+", query)[:8]))
    if author:
        terms.append(f'au:"{author}"')
    if doi:
        terms.append(f'doi:"{doi}"')
    if not terms:
        return []
    r = http_get(ctx, "https://export.arxiv.org/api/query", {"search_query": " AND ".join(terms), "start": 0, "max_results": n})
    try:
        root = ET.fromstring(r.content)
    except ET.ParseError as e:
        raise DiscoveryError("arXiv returned an unreadable response.") from e
    out = []
    for e in root.findall("a:entry", _ATOM):
        published = e.findtext("a:published", "", _ATOM)
        yr = int(published[:4]) if published[:4].isdigit() else None
        if (year_from and yr and yr < year_from) or (year_to and yr and yr > year_to):
            continue
        pdf = ""
        for link in e.findall("a:link", _ATOM):
            if link.get("title") == "pdf" or link.get("type") == "application/pdf":
                pdf = link.get("href", "")
        abs_url = e.findtext("a:id", "", _ATOM)
        out.append(
            Record(
                provider="arXiv",
                title=" ".join(e.findtext("a:title", "", _ATOM).split()),
                authors=[a.findtext("a:name", "", _ATOM) for a in e.findall("a:author", _ATOM)],
                year=yr,
                doi=(e.findtext("arxiv:doi", "", _ATOM) or "").lower(),
                venue="arXiv preprint",
                abstract=" ".join(e.findtext("a:summary", "", _ATOM).split()),
                url=abs_url,
                oa_pdf_url=pdf.replace("http://", "https://"),
                is_oa=True,  # arXiv distributes full text openly
                retrieved_at=_now(),
            )
        )
    return out


PROVIDERS = {"OpenAlex": (search_openalex, "provider_openalex"), "Crossref": (search_crossref, "provider_crossref"), "arXiv": (search_arxiv, "provider_arxiv")}


def enabled_providers(ctx: AppContext) -> list[str]:
    if not ctx.settings.discovery_enabled:
        return []
    return [name for name, (_, flag) in PROVIDERS.items() if getattr(ctx.settings, flag, False)]


def search(ctx: AppContext, providers: list[str], use_cache: bool = True, **kw) -> dict:
    """Returns {provider: {"records": [...], "error": str, "cached": bool, "retrieved_at": str}}"""
    out: dict = {}
    allowed = set(enabled_providers(ctx))
    key = hashlib.sha1(json.dumps(kw, sort_keys=True).encode()).hexdigest()
    for name in providers:
        if name not in allowed:
            out[name] = {"records": [], "error": "Provider disabled in Settings.", "cached": False, "retrieved_at": ""}
            continue
        if use_cache:
            row = ctx.db.q1(
                f"SELECT results_json, retrieved_at FROM discovery_cache WHERE provider=? AND query_key=? AND retrieved_at > datetime('now', '-{CACHE_TTL_HOURS} hours')",
                (name, key),
            )
            if row:
                out[name] = {"records": json.loads(row[0]), "error": "", "cached": True, "retrieved_at": row[1] + " UTC"}
                continue
        fn = PROVIDERS[name][0]
        try:
            recs = [r.to_dict() for r in fn(ctx, **kw)]
            ctx.db.x("INSERT OR REPLACE INTO discovery_cache(provider, query_key, results_json, retrieved_at) VALUES (?,?,?, datetime('now'))", (name, key, json.dumps(recs)))
            out[name] = {"records": recs, "error": "", "cached": False, "retrieved_at": _now()}
            log.info("discovery %s q=%r -> %d", name, short(kw.get("query") or kw.get("doi") or kw.get("author") or "", 50), len(recs))
        except DiscoveryError as e:
            out[name] = {"records": [], "error": str(e), "cached": False, "retrieved_at": ""}
        except Exception as e:  # provider format changes etc.
            log.exception("discovery %s failed", name)
            out[name] = {"records": [], "error": f"Unexpected provider response ({type(e).__name__}).", "cached": False, "retrieved_at": ""}
    return out


def download_open_access_pdf(ctx: AppContext, record: dict, paper_id: int, progress=None):
    """Download the provider-declared OA PDF and run full ingestion on it.
    Only used when the provider states an open-access PDF URL."""
    from ..services.library import ingest_pdf

    url = record.get("oa_pdf_url") or ""
    if not url.startswith("https://"):
        raise DiscoveryError("No verified open-access PDF URL for this record.")
    try:
        r = requests.get(url, headers=_ua(ctx), timeout=60, stream=True)
    except requests.RequestException as e:
        raise DiscoveryError(f"Download failed: {type(e).__name__}") from e
    if r.status_code != 200:
        raise DiscoveryError(f"Download failed (HTTP {r.status_code}). The PDF may not be openly available.")
    limit = ctx.settings.max_upload_mb * 1024 * 1024
    data = b""
    for chunk in r.iter_content(65536):
        data += chunk
        if len(data) > limit:
            raise DiscoveryError("The PDF exceeds the configured size limit.")
    if not data.lstrip()[:5] == b"%PDF-":
        raise DiscoveryError("The link did not return a PDF (it may be a landing page or paywall). Nothing was imported.")
    fname = re.sub(r"[^\w\-]+", "_", (record.get("title") or "paper")[:60]) + ".pdf"
    return ingest_pdf(ctx, data, fname, existing_paper_id=paper_id, progress=progress, allow_duplicate=False)
