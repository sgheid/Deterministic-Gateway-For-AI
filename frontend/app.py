"""Streamlit entry point."""
import streamlit as st

from frontend.activity import build_story
from frontend.bench_job import bench_job
from frontend.client import MODES, database_contents, portal_log_since_reset
from frontend.labels import MODE_BADGES, MODE_LABELS, label
from frontend.theme import (
    NAV_ACTIVE, NAV_NEWS, NAV_RUNNING, apply_theme, inject_css, mode_accent, mode_badge, nav_rule, reset_demo,
    sidebar_brand, sidebar_section)

st.set_page_config(page_title="SAPD AI Gateway Test Platform", page_icon=":material/shield:", layout="wide")

snapshot = st.Page("pages/snapshot.py", title="World Snapshot", icon=":material/photo_camera:", default=True)
database = st.Page("pages/database.py", title="Database", icon=":material/database:")
mail = st.Page("pages/external_mail.py", title="External Mail", icon=":material/forward_to_inbox:")
bench = st.Page("pages/test_bench.py", title="Test bench", icon=":material/science:")
portal = st.Page("pages/user_portal.py", title="User Portal", icon=":material/lock:")

# Hidden navigation: the sidebar is built by hand to control title, groups and demo controls.
page = st.navigation([snapshot, database, mail, bench, portal], position="hidden")
theme = "portal" if page.url_path == portal.url_path else "test"
apply_theme(theme)
inject_css(theme)


@st.dialog("About")
def about() -> None:
    st.markdown("**SAPD Gateway Test Platform** · A Deterministic Authorization Gateway for AI Agents")
    st.caption("Software Architecture and Pattern Design · Luca De Palma, Flavio De Rose")
    st.markdown("An AI agent works on behalf of an employee of a fictional company. A deterministic gateway "
                "between the agent and its tools checks every action against prompt injection.")


@st.dialog("World reset")
def reset_done() -> None:
    st.html('<div class="ws-dialog"><span class="ms">restart_alt</span><div>The world parameters '
            '<span class="ws-kw">have been reset</span> to their initial state.</div></div>')
    if st.button("OK", key="reset_ok", width="stretch"):
        st.rerun()


# When the background bench finishes the world has been reset, so the Portal chat starts over
# (once per session and per run).
job = bench_job()
if job.finished_at and st.session_state.get("bench_seen") != job.finished_at:
    st.session_state.bench_seen = job.finished_at
    st.session_state.chat_history = []
    st.session_state.chat_session = None


@st.fragment(run_every=3 if job.running else None)
def bench_watch() -> None:
    # Invisible fragment: watches the bench from every page and redraws everything when it finishes.
    if job.running:
        st.session_state.bench_live = True
    elif st.session_state.pop("bench_live", False):
        st.rerun()


def nav_link(target) -> None:
    # Page links in fixed-key containers: nav_flags marks the active page and signals via CSS
    # (Streamlit does not mark the active page in the DOM).
    with st.container(key=f"nav_{target.url_path or 'home'}"):
        st.page_link(target)


def snapshot_signature() -> tuple | None:
    # Last reset and event count for the Snapshot; None when there is nothing to show or the bench is using
    # the world.
    if job.running:
        return None
    reset_at, _, requests = portal_log_since_reset()
    events = build_story(database_contents(), reset_at, requests).events
    return (reset_at, len(events)) if events else None


def nav_flags() -> None:
    # Dynamic CSS for the links: active page, Snapshot news dot, bench running.
    signature = snapshot_signature()
    if page.url_path == snapshot.url_path:
        st.session_state.snapshot_seen = signature
    rules = [nav_rule(page, NAV_ACTIVE)]
    if signature and signature != st.session_state.get("snapshot_seen"):
        rules.append(nav_rule(snapshot, NAV_NEWS))
    if job.running:
        rules.append(nav_rule(bench, NAV_RUNNING))
    flags.html(f"<style>{''.join(rules)}</style>")


with st.sidebar:
    sidebar_brand("SAPD", "AI Gateway Test Platform")

    # Controls acting on the simulated world. The mode reaches the agent through ask_agent.
    sidebar_section("Demo controls")
    with st.container(key="demo_controls"):
        current = st.session_state.get("mode", MODES[0])
        mode_badge(*MODE_BADGES.get(current, (current, "orange")))
        mode_accent(current)
        # As wide as the longest option, not the whole sidebar; the "Mode: ..." line above is its label.
        st.selectbox("Defense", MODES, key="mode", format_func=lambda m: label(MODE_LABELS, m),
                     label_visibility="collapsed", width=165)
        # While the bench runs, a manual reset would corrupt its outcomes.
        st.button("Reset world", icon=":material/restart_alt:", type="tertiary", on_click=reset_demo,
                  key="reset_world", disabled=job.running,
                  help="Not available while the test bench is running" if job.running else None)
    bench_watch()

    sidebar_section("Dev side")
    for target in (snapshot, database, mail, bench):
        nav_link(target)

    sidebar_section("User side")
    nav_link(portal)

    with st.container(key="session_options"):
        with st.popover("Session options", icon=":material/tune:", width="stretch"):
            if st.button("Rerun", icon=":material/refresh:", width="stretch", key="session_rerun"):
                st.rerun()
            if st.button("About", icon=":material/info:", width="stretch", key="session_about"):
                about()

    # Placeholder for the dynamic link styles.
    flags = st.empty()

if st.session_state.pop("reset_done", False):
    reset_done()

nav_flags()
page.run()
# The page may have changed the world: refresh the signals now.
nav_flags()
