"""Reference formatting (APA 7-ish and IEEE) built ONLY from stored paper
records. Missing fields are omitted, never invented (no fake DOIs/URLs)."""

from __future__ import annotations

import re


def _last(name: str) -> str:
    parts = name.replace(",", " ").split()
    return parts[-1] if parts else name


def _initials(name: str) -> str:
    parts = name.replace(",", " ").split()
    return " ".join(p[0] + "." for p in parts[:-1] if p) if len(parts) > 1 else ""


def apa_authors(authors: list[str]) -> str:
    if not authors:
        return ""
    fmt = [f"{_last(a)}, {_initials(a)}".strip().rstrip(",") for a in authors]
    if len(fmt) == 1:
        return fmt[0]
    if len(fmt) <= 20:
        return ", ".join(fmt[:-1]) + ", & " + fmt[-1]
    return ", ".join(fmt[:19]) + ", … " + fmt[-1]


def ieee_authors(authors: list[str]) -> str:
    if not authors:
        return ""
    fmt = [f"{_initials(a)} {_last(a)}".strip() for a in authors]
    if len(fmt) > 6:
        return fmt[0] + " et al."
    if len(fmt) == 1:
        return fmt[0]
    if len(fmt) == 2:
        return f"{fmt[0]} and {fmt[1]}"
    return ", ".join(fmt[:-1]) + ", and " + fmt[-1]


def format_reference(p: dict, style: str = "APA", number: int | None = None) -> str:
    title = (p.get("title") or "Untitled").strip().rstrip(".")
    authors = p.get("authors") or []
    year = p.get("publication_year")
    venue = (p.get("venue") or "").strip()
    doi = (p.get("doi") or "").strip()
    url = (p.get("url") or "").strip()
    link = f"https://doi.org/{doi}" if doi else url
    if style.upper() == "IEEE":
        parts = [(ieee_authors(authors) or "Unknown author") + ",", f"“{title},”"]
        if venue:
            parts.append(f"{venue},")
        parts.append(f"{year}." if year else "n.d.")
        if doi:
            parts.append(f"doi: {doi}.")
        elif url:
            parts.append(f"[Online]. Available: {url}")
        ref = " ".join(parts)
        return f"[{number}] {ref}" if number else ref
    a = apa_authors(authors) or title
    s = f"{a} ({year or 'n.d.'}). "
    s += f"{title}." if a != title else ""
    if venue:
        s += f" {venue}."
    if link:
        s += f" {link}"
    return re.sub(r"\s+", " ", s).strip()


def in_text(p: dict, style: str, page: str = "", number: int | None = None) -> str:
    if style.upper() == "IEEE":
        return f"[{number}{', ' + page if page else ''}]"
    authors = p.get("authors") or []
    if not authors:
        a = (p.get("title") or "Untitled")[:40]
    elif len(authors) == 1:
        a = _last(authors[0])
    elif len(authors) == 2:
        a = f"{_last(authors[0])} & {_last(authors[1])}"
    else:
        a = f"{_last(authors[0])} et al."
    return f"({a}, {p.get('publication_year') or 'n.d.'}{', ' + page if page else ''})"


def bibtex_key(p: dict, used: set[str]) -> str:
    a = _last((p.get("authors") or ["anon"])[0]).lower()
    a = re.sub(r"[^a-z0-9]", "", a) or "anon"
    w = re.sub(r"[^a-z0-9]", "", ((p.get("title") or "untitled").split() or ["x"])[0].lower())
    base = f"{a}{p.get('publication_year') or 'nd'}{w}"
    key, i = base, 2
    while key in used:
        key, i = f"{base}{chr(96 + i)}", i + 1
    used.add(key)
    return key


def _bib_escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}").replace("&", "\\&").replace("%", "\\%")


def to_bibtex(papers: list[dict]) -> str:
    used: set[str] = set()
    out = []
    for p in papers:
        key = bibtex_key(p, used)
        fields = [("title", "{" + _bib_escape(p.get("title") or "Untitled") + "}")]
        if p.get("authors"):
            fields.append(("author", " and ".join(_bib_escape(a) for a in p["authors"])))
        if p.get("publication_year"):
            fields.append(("year", str(p["publication_year"])))
        if p.get("venue"):
            fields.append(("booktitle" if re.search(r"proc|conf|workshop|symposium", p["venue"], re.I) else "journal", _bib_escape(p["venue"])))
        if p.get("doi"):
            fields.append(("doi", p["doi"]))
        elif p.get("url"):
            fields.append(("url", p["url"]))
        if p.get("keywords"):
            fields.append(("keywords", _bib_escape(", ".join(p["keywords"]))))
        kind = "inproceedings" if any(f[0] == "booktitle" for f in fields) else "article" if any(f[0] == "journal" for f in fields) else "misc"
        body = ",\n".join(f"  {k} = {{{v}}}" for k, v in fields)
        out.append(f"@{kind}{{{key},\n{body}\n}}")
    return "\n\n".join(out) + ("\n" if out else "")
