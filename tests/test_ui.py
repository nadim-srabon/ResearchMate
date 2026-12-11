"""Headless UI tests (Streamlit AppTest): every page renders in the empty
state and with data, empty states guide the user, destructive actions need
confirmation, and actions are disabled when prerequisites are missing."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

pytest.importorskip("streamlit.testing.v1")
from streamlit.testing.v1 import AppTest  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
PAGES = ["dashboard", "projects", "library", "chat", "compare", "review", "gaps", "manuscript", "search", "reports", "settings"]


@pytest.fixture(scope="module")
def ui_data(tmp_path_factory):
    d = tmp_path_factory.mktemp("uidata")
    os.environ["RM_DATA_DIR"] = str(d)
    from researchmate import config

    config._settings = None  # force settings to pick up RM_DATA_DIR
    yield d
    os.environ.pop("RM_DATA_DIR", None)
    config._settings = None


def run_page(page: str, setup=None) -> AppTest:
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
    at.session_state["_rm_test_page"] = page
    if setup:
        setup(at)
    at.run()
    assert not at.exception, f"{page}: {[e.value for e in at.exception]}"
    return at


def test_pages_render_empty(ui_data):
    at = run_page("dashboard")
    assert any("Get started" in m.value for m in at.info)
    for p in PAGES[1:]:
        run_page(p)


def test_pages_render_with_data(ui_data, corpus):
    from researchmate.context import make_context
    from researchmate.services import library as lib

    ctx = make_context()
    assert Path(ctx.settings.data_dir) == ui_data
    pid = lib.create_project(ctx, "UI project", "d", "rq")
    for k in ("P1", "P2", "P5"):
        lib.ingest_pdf(ctx, Path(corpus["files"][k]).read_bytes(), Path(corpus["files"][k]).name, pid)
    for p in PAGES:
        run_page(p, lambda at: at.session_state.__setitem__("project_id", pid))
    at = run_page("dashboard")
    assert any("needs OCR" in w.value for w in at.warning), "scanned paper should be flagged"


def test_destructive_action_requires_confirmation(ui_data):
    from researchmate.context import make_context
    from researchmate.services import library as lib

    ctx = make_context()
    pid = lib.list_projects(ctx)[0]["id"]
    at = run_page("projects", lambda a: a.session_state.__setitem__("project_id", pid))
    btn = next(b for b in at.button if b.label == "Delete project…")
    btn.click().run()
    assert any("cannot be undone" in w.value for w in at.warning)
    assert lib.get_project(ctx, pid) is not None  # nothing deleted yet
    next(b for b in at.button if b.label == "Cancel").click().run()
    assert lib.get_project(ctx, pid) is not None


def test_actions_disabled_without_prerequisites(ui_data):
    from researchmate.context import make_context
    from researchmate.services import library as lib

    empty = lib.create_project(make_context(), "Empty project")
    at = run_page("compare", lambda a: a.session_state.__setitem__("project_id", empty))
    assert any("No indexed papers" in w.value for w in at.warning)
    run_btn = next(b for b in at.button if b.label == "Run comparison")
    assert run_btn.disabled  # no papers selected yet
    at = run_page("manuscript")
    assert next(b for b in at.button if b.label == "Run review").disabled  # no file uploaded
