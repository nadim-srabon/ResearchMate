# 10 — Academic Discovery Integrations

## 1. General rule

Academic discovery is an optional online feature. Core local library, PDF processing, RAG, and exports must not depend on it.

Use public endpoints according to their current terms and rate limits. Check current API documentation during implementation because endpoints, limits, and access conditions can change.

## 2. Candidate sources

### OpenAlex
Use for scholarly works, authors, institutions, concepts, and metadata discovery where supported by its current API.

Official site: https://openalex.org/

### Crossref
Use for DOI and publication metadata.

Official site: https://www.crossref.org/

### arXiv
Use for preprint discovery and metadata in supported subject areas.

Official site: https://arxiv.org/

### Semantic Scholar
Potentially useful for paper metadata, citations, and related-paper discovery. Check current API key requirements, quotas, and terms before enabling it.

Official site: https://www.semanticscholar.org/

## 3. Search interface

Allow:
- Topic/title search.
- Author search.
- DOI lookup.
- Year range.
- Source/provider selection.
- Open-access/full-text filter only when provider metadata supports it.

Show:
- Title.
- Authors.
- Year.
- DOI.
- Venue.
- Abstract.
- Provider.
- Source URL.
- Open-access URL if verified.
- Whether full text was actually retrieved.

## 4. Import behavior

Separate these states:
- Metadata only.
- Abstract available.
- Full-text URL found.
- Full-text downloaded and processed.
- Download unavailable/failed.

Never label metadata-only records as fully indexed papers.

## 5. Legal and ethical boundaries

- Do not bypass paywalls.
- Do not scrape websites against their terms.
- Do not download content unless the source makes it legally available and access is permitted.
- Respect robots/terms and rate limits where applicable.
- Do not assume a paper is open access just because its metadata is public.
- Keep provider/source attribution.

## 6. Reliability

- Add timeouts and retry with backoff for transient errors.
- Cache search results locally with retrieval timestamps.
- Show when a result was last refreshed.
- Handle rate limits without repeatedly retrying.
- Keep providers independently switchable so one API outage does not break the application.
