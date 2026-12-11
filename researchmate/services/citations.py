"""Citation parsing and validation.

The LLM may cite only evidence labels (E1, E2, ...) that it was given. Every
label is validated in code; unknown labels are flagged, never silently kept.
On top of ID validation we run deterministic checks: sentences without any
citation are flagged, and numbers in a sentence that do not appear in the cited
evidence are flagged for manual verification.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .retrieval import Evidence

ABSTAIN_TEXT = "I could not find this in the selected papers."
_ABSTAIN_RE = re.compile(
    r"could not find (this|that|it|any|the answer|information|evidence)|cannot find (this|that|it|any)|not (found|reported|mentioned|stated) in the (selected|provided|given) (papers|evidence|sources)|no (relevant )?evidence",
    re.I,
)
_GROUP_RE = re.compile(r"[\[(]\s*(E\s?\d{1,3}(?:\s*(?:,|;|and|&|-|–)\s*E?\s?\d{1,3})*)\s*[\])]", re.I)
_LABEL_RE = re.compile(r"E\s?(\d{1,3})", re.I)
# "The F1 score is [E1]." — the label stands where the value should be
_VALUE_MISSING_RE = re.compile(r"\b(is|are|was|were|of|equals?|reaches|achieves|obtains|reports?|reported)\s*[\[(]\s*E\s?\d+[^\])]*[\])]\s*[.!?]?\s*$", re.I)
_NUM_RE = re.compile(r"(?<![A-Za-z])(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s?(%|percent)?")


@dataclass
class SentenceCheck:
    sentence: str
    labels: list[str]
    invalid_labels: list[str]
    unsupported_numbers: list[str]
    uncited: bool
    value_missing: bool = False


@dataclass
class CitationReport:
    valid_labels: list[str] = field(default_factory=list)
    invalid_labels: list[str] = field(default_factory=list)
    sentences: list[SentenceCheck] = field(default_factory=list)
    abstained: bool = False

    @property
    def uncited_sentences(self) -> list[str]:
        return [s.sentence for s in self.sentences if s.uncited]

    @property
    def unsupported_numbers(self) -> list[tuple[str, str]]:
        return [(n, s.sentence) for s in self.sentences for n in s.unsupported_numbers]

    @property
    def missing_values(self) -> list[str]:
        return [s.sentence for s in self.sentences if s.value_missing]

    @property
    def ok(self) -> bool:
        return not self.invalid_labels and not self.unsupported_numbers and not self.missing_values

    def summary(self) -> str:
        if self.abstained and not self.valid_labels:
            return "Abstained: no supporting evidence found in the selected papers."
        parts = [f"{len(self.valid_labels)} valid citation(s)"]
        if self.invalid_labels:
            parts.append(f"{len(self.invalid_labels)} INVALID citation(s) flagged: {', '.join(self.invalid_labels)}")
        if self.uncited_sentences:
            parts.append(f"{len(self.uncited_sentences)} sentence(s) without a citation")
        if self.unsupported_numbers:
            parts.append(f"{len(self.unsupported_numbers)} number(s) not found in cited evidence")
        if self.missing_values:
            parts.append(f"{len(self.missing_values)} sentence(s) where a citation replaces the value")
        return "; ".join(parts)


def expand_group(group: str) -> list[str]:
    """'E1, E3' -> [E1, E3]; 'E2-E4' -> [E2, E3, E4]."""
    labels: list[str] = []
    for part in re.split(r"\s*(?:,|;|and|&)\s*", group):
        m = re.match(r"E?\s?(\d{1,3})\s*[-–]\s*E?\s?(\d{1,3})$", part.strip(), re.I)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            if 0 < b - a < 20:
                labels += [f"E{i}" for i in range(a, b + 1)]
                continue
        for n in _LABEL_RE.findall(part) or re.findall(r"^(\d{1,3})$", part.strip()):
            labels.append(f"E{int(n)}")
    return labels


def find_labels(text: str) -> list[str]:
    out: list[str] = []
    for g in _GROUP_RE.findall(text):
        out += expand_group(g)
    return list(dict.fromkeys(out))


def split_sentences(text: str) -> list[str]:
    text = re.sub(r"\s+", " ", text.strip())
    if not text:
        return []
    # split after . ! ? (optionally followed by a citation group) + space + capital/bullet
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9*\-•(\[])|(?<=[.!?]\])\s+|(?<=[.!?]\))\s+", text)
    out: list[str] = []
    for p in (x.strip() for x in parts if x and x.strip()):
        # "...evaluation. [E2]" -> the label belongs to the preceding sentence
        m = re.match(r"^((?:[\[(]\s*E\s?\d[^\])]*[\])]\s*)+)(.*)$", p, re.I)
        if m and out:
            out[-1] = out[-1] + " " + m.group(1).strip()
            p = m.group(2).strip()
        if len(p) > 1:
            out.append(p)
    return out


def _norm_num(n: str) -> str:
    return n.replace(",", "").rstrip("0").rstrip(".") if "." in n else n.replace(",", "")


def _numbers(text: str) -> set[str]:
    return {_norm_num(m.group(1)) for m in _NUM_RE.finditer(text)}


def is_abstention(text: str) -> bool:
    return bool(_ABSTAIN_RE.search(text or ""))


def validate(answer: str, evidence: list[Evidence]) -> CitationReport:
    by_label = {e.label: e for e in evidence}
    rep = CitationReport()
    rep.abstained = is_abstention(answer)
    for line_block in re.split(r"\n+", answer):
        block = line_block.strip()
        if not block or re.match(r"^#+\s|^(\*\*)?(answer|direct answer|explanation|evidence|limitations?|missing information|synthesis)(\*\*)?\s*:?\s*(\*\*)?$", block, re.I):
            continue
        for sent in split_sentences(block):
            labels = find_labels(sent)
            invalid = [l for l in labels if l not in by_label]
            valid = [l for l in labels if l in by_label]
            cited_text = " ".join(by_label[l].text for l in valid)
            nums = []
            if valid:
                ev_nums = _numbers(cited_text)
                sent_wo = _GROUP_RE.sub(" ", sent)
                for n in _numbers(sent_wo):
                    if len(n) == 1 and "." not in n:  # tiny integers ("3 papers") are too noisy
                        continue
                    if n not in ev_nums:
                        nums.append(n)
            uncited = not labels and not is_abstention(sent) and len(sent.split()) > 4 and not sent.endswith(":")
            value_missing = bool(_VALUE_MISSING_RE.search(sent))
            rep.sentences.append(SentenceCheck(sent, labels, invalid, nums, uncited, value_missing))
            rep.valid_labels += valid
            rep.invalid_labels += invalid
    rep.valid_labels = list(dict.fromkeys(rep.valid_labels))
    rep.invalid_labels = list(dict.fromkeys(rep.invalid_labels))
    return rep


def mark_invalid(answer: str, report: CitationReport) -> str:
    """Visibly flag invalid labels in the answer text."""
    if not report.invalid_labels:
        return answer
    bad = set(report.invalid_labels)

    def _sub(m: re.Match) -> str:
        labels = expand_group(m.group(1))
        fixed = [f"{l} ⚠INVALID" if l in bad else l for l in labels]
        return "[" + ", ".join(fixed) + "]"

    return _GROUP_RE.sub(_sub, answer)


def mark_unsupported_numbers(answer: str, report: CitationReport) -> str:
    """Append a visible marker after sentences whose numbers are absent from the cited evidence."""
    for sc in report.sentences:
        if sc.value_missing and sc.sentence in answer:
            answer = answer.replace(sc.sentence, sc.sentence + " ⚠[value missing — open the cited passage]", 1)
        if sc.unsupported_numbers and sc.sentence in answer:
            marker = f" ⚠[unverified: {', '.join(sc.unsupported_numbers)} not in the cited passage]"
            answer = answer.replace(sc.sentence, sc.sentence + marker, 1)
    return answer


def cited_evidence(report: CitationReport, evidence: list[Evidence]) -> list[Evidence]:
    by_label = {e.label: e for e in evidence}
    return [by_label[l] for l in report.valid_labels if l in by_label]
