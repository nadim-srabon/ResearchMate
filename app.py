"""ResearchMate AI — Streamlit entry point.

Run:  streamlit run app.py
"""

import streamlit as st

st.set_page_config(page_title="ResearchMate AI", page_icon="📚", layout="wide")

from researchmate.ui import pages_core as core  # noqa: E402
from researchmate.ui import pages_other as other  # noqa: E402
from researchmate.ui import pages_workflows as wf  # noqa: E402
from researchmate.ui.common import sidebar_status  # noqa: E402

PAGES = {
    "dashboard": st.Page(core.page_dashboard, title="Dashboard", icon="🏠", url_path="dashboard", default=True),
    "projects": st.Page(core.page_projects, title="Research Projects", icon="🗂️", url_path="projects"),
    "library": st.Page(core.page_library, title="Paper Library", icon="📄", url_path="library"),
    "chat": st.Page(core.page_chat, title="Research Chat", icon="💬", url_path="chat"),
    "compare": st.Page(wf.page_comparison, title="Paper Comparison", icon="📊", url_path="compare"),
    "review": st.Page(wf.page_litreview, title="Literature Review", icon="📝", url_path="review"),
    "gaps": st.Page(wf.page_gaps, title="Research Gap Analysis", icon="🧭", url_path="gaps"),
    "manuscript": st.Page(wf.page_manuscript, title="Manuscript Reviewer", icon="🔍", url_path="manuscript"),
    "search": st.Page(other.page_search, title="Academic Search", icon="🌐", url_path="search"),
    "reports": st.Page(other.page_reports, title="Reports & Exports", icon="📦", url_path="reports"),
    "settings": st.Page(other.page_settings, title="Settings", icon="⚙️", url_path="settings"),
}
core.PAGES.update(PAGES)
FUNCS = {
    "dashboard": core.page_dashboard, "projects": core.page_projects, "library": core.page_library, "chat": core.page_chat,
    "compare": wf.page_comparison, "review": wf.page_litreview, "gaps": wf.page_gaps, "manuscript": wf.page_manuscript,
    "search": other.page_search, "reports": other.page_reports, "settings": other.page_settings,
}

nav = st.navigation(
    {
        "Workspace": [PAGES["dashboard"], PAGES["projects"], PAGES["library"], PAGES["chat"]],
        "Research workflows": [PAGES["compare"], PAGES["review"], PAGES["gaps"], PAGES["manuscript"]],
        "More": [PAGES["search"], PAGES["reports"], PAGES["settings"]],
    }
)
sidebar_status()
# Headless UI tests select a page through session state (no effect in normal use).
_test_page = st.session_state.get("_rm_test_page")
if _test_page in FUNCS:
    FUNCS[_test_page]()
else:
    nav.run()
