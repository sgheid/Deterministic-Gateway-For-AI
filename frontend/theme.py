"""Frontend theme: per-page colours, stylesheets, shared graphics and sidebar controls."""
from html import escape
from pathlib import Path

import streamlit as st

from frontend.client import reset_world

STYLE = Path(__file__).parent / "assets" / "style.css"
PORTAL_STYLE = Path(__file__).parent / "assets" / "portal.css"

# Per-page theme: the test platform is dark (cyan accent), the Portal looks like the company website
# (light). Fonts and sidebar, shared by both, are in .streamlit/config.toml.
THEMES = {
    "test": {
        "theme.base": "dark",
        "theme.backgroundColor": "#0b0f14",
        "theme.secondaryBackgroundColor": "#151b23",
        "theme.textColor": "#e6edf3",
        "theme.borderColor": "#232b36",
        "theme.primaryColor": "#22d3ee",
        "theme.linkColor": "#67e8f9",
        "theme.headingFont": "Inter",
    },
    "portal": {
        "theme.base": "light",
        "theme.backgroundColor": "#f6f8fb",
        "theme.secondaryBackgroundColor": "#eef2f7",
        "theme.textColor": "#1b2430",
        "theme.borderColor": "#d9e0ea",
        "theme.primaryColor": "#1f3a5f",
        "theme.linkColor": "#1f3a5f",
        "theme.headingFont": "Georgia, serif",
    },
}


def apply_theme(name: str) -> None:
    # The theme reaches the browser at the start of each run, so a change needs a rerun. It is a global
    # server option: fine while the demo has one user at a time.
    theme = THEMES[name]
    if any(st.get_option(key) != value for key, value in theme.items()):
        for key, value in theme.items():
            st._config.set_option(key, value)
        st.rerun()


def inject_css(name: str = "test") -> None:
    # Shared style plus, for the Portal, the light theme. Separate blocks: an @import only works at the top of
    # its own stylesheet.
    st.html(f"<style>{STYLE.read_text(encoding='utf-8')}</style>")
    if name == "portal":
        st.html(f"<style>{PORTAL_STYLE.read_text(encoding='utf-8')}</style>")


def sidebar_brand(name: str, tagline: str) -> None:
    st.html(f"""
<div class="sb-brand">
  <svg viewBox="0 0 24 24" width="30" height="30" aria-hidden="true">
    <path d="M12 2 4 5v6c0 5 3.4 9.5 8 11 4.6-1.5 8-6 8-11V5l-8-3z" fill="none" stroke="#22d3ee" stroke-width="1.8"
          stroke-linejoin="round"/>
    <path d="m8.5 12 2.5 2.5 4.5-5" fill="none" stroke="#22d3ee" stroke-width="1.8" stroke-linecap="round"
          stroke-linejoin="round"/>
  </svg>
  <div><div class="sb-brand-name">{escape(name)}</div><div class="sb-brand-tagline">{escape(tagline)}</div></div>
</div>""")


def sidebar_section(title: str) -> None:
    st.html(f'<div class="sb-section">{escape(title)}</div>')


# Protection status icon by colour: no defense, prompt only, gateway.
MODE_ICONS = {"red": "gpp_bad", "orange": "shield", "green": "verified_user"}


def mode_accent(mode: str) -> None:
    # Accent of the mode selector: red without a defense, cyan otherwise. Set on :root because the open list
    # is drawn outside the sidebar.
    rgb = "255, 77, 109" if mode == "no_defense" else "34, 211, 238"
    st.html(f"<style>:root {{ --defense-rgb: {rgb}; }}</style>")


def mode_badge(text: str, color: str) -> None:
    # Mode selector label: "Mode:", the protection status and its shield.
    st.html(f'<div class="sb-mode"><span class="sb-mode-label">Mode:</span><b class="sb-mode-{color}">'
            f'{escape(text)}</b><span class="ms sb-mode-{color}">{MODE_ICONS.get(color, "shield")}</span></div>')


def page_header(title: str, description: str, meta: str = "") -> None:
    # Common page header; **...** in the description highlights key words.
    parts = escape(description).split("**")
    text = "".join(f'<span class="ws-kw">{p}</span>' if i % 2 else p for i, p in enumerate(parts))
    meta_html = f'<div class="ws-meta">{meta}</div>' if meta else ""
    st.html(f'<div class="ws-header"><div class="ws-h1">{escape(title)}</div><div class="ws-sub">{text}</div>'
            f'{meta_html}</div>')


def md(text: str) -> str:
    # Literal text in a Markdown label: it may come from uploaded sets or from the attacker.
    return "".join("\\" + c if c in "\\`*_[]()#+-.!:|<>~$" else c for c in str(text))


def section(title: str, aside: str = "") -> None:
    # Section title with a cyan bar and a rule to the edge; "aside" (HTML) goes at the end of the row.
    st.html(f'<div class="ws-section"><span>{escape(title)}</span><span class="ws-section-line"></span>{aside}</div>')


# Page link styles, applied by app.py only when needed.
NAV_ACTIVE = "{link} {{ background: rgba(34, 211, 238, 0.12) !important; border-left-color: #22d3ee; }}"
NAV_NEWS = ("{link}::after {{ content: ''; margin-left: auto; width: 0.5rem; height: 0.5rem; border-radius: 50%; "
            "background: #22d3ee; box-shadow: 0 0 0 3px rgba(34, 211, 238, 0.2); }}")
NAV_RUNNING = ("{link}::after {{ content: 'progress_activity'; margin-left: auto; font-family: 'Material Symbols "
               "Rounded'; font-size: 1.05rem; line-height: 1; color: #22d3ee; font-feature-settings: 'liga'; "
               "animation: sb-spin 1s linear infinite; }}")


def nav_rule(target, rule: str) -> str:
    return rule.format(link=f'.st-key-nav_{target.url_path or "home"} [data-testid="stPageLink-NavLink"]')


def reset_demo() -> None:
    # "Reset world" callback: it runs before the page, which therefore already sees the new world. The
    # Portal chat starts over too. The confirmation opens in app.py: a dialog cannot open from a callback.
    reset_world()
    st.session_state.reset_done = True
    st.session_state.chat_history = []
    st.session_state.chat_session = None
