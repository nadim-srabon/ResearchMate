"""Shared fixtures: a synthetic corpus indexed once per session with the real
local embedding model, plus a scriptable fake LLM for deterministic tests."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("RM_MODELS_DIR", str(ROOT / ".cache" / "models"))

from researchmate.config import Settings  # noqa: E402
from researchmate.context import AppContext  # noqa: E402
from researchmate.services import library as lib  # noqa: E402
from researchmate.services.llm import LLMResult, LLMUnavailable  # noqa: E402
from tests.corpus import build_corpus  # noqa: E402


class FakeLLM:
    """Deterministic stand-in for Ollama. ``responder(system, user, schema)``
    returns text (or a dict for JSON calls)."""

    model = "fake-llm"

    def __init__(self, responder=None, available: bool = True):
        self.responder = responder or self.default
        self.available = available
        self.calls: list[dict] = []

    @staticmethod
    def default(system, user, schema):
        labels = re.findall(r"^\[(E\d+)\]", user, re.M)
        if schema is not None:
            return {"value": "", "status": "not_reported", "evidence": []}
        return f"The evidence addresses the question [{labels[0]}]." if labels else "I could not find this in the selected papers."

    def status(self):
        from researchmate.services.llm import LLMStatus

        return LLMStatus(self.available, "fake ok" if self.available else "fake down", ["fake-llm"], self.available)

    def chat(self, system, user, json_schema=None, max_tokens=800, temperature=None):
        self.calls.append({"system": system, "user": user, "schema": json_schema})
        if not self.available:
            raise LLMUnavailable("Ollama is not reachable (fake).")
        out = self.responder(system, user, json_schema)
        text = json.dumps(out) if isinstance(out, (dict, list)) else str(out)
        return LLMResult(text=text, model=self.model, seconds=0.01)

    def chat_json(self, system, user, schema, max_tokens=800):
        res = self.chat(system, user, json_schema=schema, max_tokens=max_tokens)
        from researchmate.services.llm import parse_json_loose

        return parse_json_loose(res.text), res

    def unload(self):
        pass


def make_ctx(data_dir: Path, llm=None) -> AppContext:
    s = Settings()
    s.data_dir = Path(data_dir)
    s.ensure_dirs()
    return AppContext(s, llm=llm or FakeLLM())


@pytest.fixture(scope="session")
def corpus(tmp_path_factory):
    d = tmp_path_factory.mktemp("corpus")
    m = build_corpus(d)
    m["dir"] = d
    return m


@pytest.fixture(scope="session")
def indexed(tmp_path_factory, corpus):
    """Context with P1–P5 ingested into project 'SLR' and one unrelated project."""
    ctx = make_ctx(tmp_path_factory.mktemp("data"))
    pid = lib.create_project(ctx, "SLR", "sign language recognition")
    ids = {}
    for key, f in corpus["files"].items():
        out = lib.ingest_pdf(ctx, Path(f).read_bytes(), Path(f).name, pid)
        ids[key] = out.paper_id
    other = lib.create_project(ctx, "Other", "unrelated")
    return {"ctx": ctx, "project_id": pid, "other_project_id": other, "ids": ids}


@pytest.fixture()
def fresh(tmp_path):
    return make_ctx(tmp_path / "data")
