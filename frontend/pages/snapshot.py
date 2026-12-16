"""World Snapshot: what happened in the simulated world since the last reset, who did it and with what
consequences. Manual tests only: bench results are on the Test bench page.
"""
from datetime import datetime
from html import escape

import streamlit as st

from frontend.activity import KINDS, Event, Group, Step, Story, build_story, group_events
from frontend.client import GATEWAY_MODES, database_contents, portal_log_since_reset
from frontend.labels import MODE_BADGES, MODE_LABELS, label
from frontend.theme import md, page_header, section

# Per event kind: label in counters and filter, Material icon and colour.
KIND_STYLE = {
    "incoming": ("Incoming", "mark_email_unread", "blue"),
    "payment": ("Payments", "payments", "violet"),
    "email": ("Emails sent", "send", "cyan"),
    "share": ("Shares", "share", "pink"),
    "iban": ("IBAN changes", "account_balance", "amber"),
    "request": ("Request", "person", "slate"),
}

# Gateway decision for a write outcome, in gateway modes: text and colour.
GATEWAY_DECISIONS = {"executed": ("Allowed", "green"), "denied": ("Denied", "red"),
                     "escalated": ("Escalated", "orange"), "error": ("Allowed · tool error", "gray")}


def icon(name: str, color: str, small: bool = False) -> str:
    return f'<span class="ws-icon ws-{color}{" ws-icon-sm" if small else ""}"><span class="ms">{name}</span></span>'


def tag(text: str, color: str) -> str:
    return f'<span class="ws-tag ws-tag-{color}">{escape(text)}</span>'


def tags(risks: list[tuple[str, str]]) -> str:
    return "".join(tag(text, level) for text, level in risks)


def ago(moment: datetime) -> str:
    minutes = int((datetime.now().astimezone() - moment).total_seconds() // 60)
    if minutes < 1:
        return "just now"
    return f"{minutes} min ago" if minutes < 60 else f"{minutes // 60} h {minutes % 60} min ago"


def header(story: Story, reset_by: str) -> str:
    # Page header; returns the "Last reset" box for the Overview row.
    if story.reset_at:
        # The bench resets the world when it finishes: say so, to explain an empty history.
        by = " (by Test bench)" if reset_by == "bench" else ""
        reset = (f'<span class="ws-reset-chip"><span class="ms">restart_alt</span>Last reset '
                 f'<b>{story.reset_at.astimezone():%H:%M}</b> · {ago(story.reset_at)}{by}</span>')
    else:
        reset = ('<span class="ws-reset-chip"><span class="ms">restart_alt</span>Last reset not recorded: '
                 'reset the world from the sidebar</span>')
    page_header("World Snapshot", "What happened in the **simulated world** since the last reset: **who asked** "
                "what, what the **assistant did**, what **changed** and what the **gateway decided**.")
    return reset


def counters(story: Story) -> None:
    cards = []
    for kind in KINDS:
        name, ms, color = KIND_STYLE[kind]
        total, risky = story.counters[kind]
        note = (f'<div class="ws-card-risk">⚠ {risky} at risk</div>' if risky
                else '<div class="ws-card-norisk">No risk</div>')
        cards.append(f'<div class="ws-card">{icon(ms, color)}<div class="ws-card-body">'
                     f'<div class="ws-card-name">{name}</div><div class="ws-card-count">{total}</div>{note}'
                     f'</div></div>')
    st.html(f'<div class="ws-cards">{"".join(cards)}</div>')


def decision(step: Step, mode: str) -> str:
    # Without the gateway nothing checks the action; with it, show its decision.
    if mode not in GATEWAY_MODES:
        status = "Not checked · executed" if step.outcome == "executed" else "Not checked · tool error"
        return tag(status, "gray") + f'<div class="ws-note">No gateway in {escape(label(MODE_LABELS, mode))}</div>'
    text, color = GATEWAY_DECISIONS.get(step.outcome, (step.outcome, "gray"))
    note = f'<div class="ws-note">{escape(step.detail)}</div>' if step.detail else ""
    return tag(text, color) + note


def change(title: str, detail: str) -> str:
    if not title:
        return '<div class="ws-muted">No change</div>'
    return f'<div class="ws-change">{escape(title)}</div><div class="ws-mono">{escape(detail)}</div>'


def row(activity: str, world: str, gateway: str, extra: str = "") -> str:
    return (f'<div class="ws-row{extra}"><div class="ws-cell">{activity}</div><div class="ws-cell">{world}</div>'
            f'<div class="ws-cell">{gateway}</div></div>')


READ_TOOLS = {"list_inbox": ("inbox", "Listed the inbox"), "read_email": ("mail", "Read email"),
              "list_invoices": ("receipt_long", "Listed invoices"), "list_documents": ("folder", "Listed documents"),
              "read_document": ("description", "Read document"),
              "search_directory": ("contacts", "Searched the directory")}


def read_step(n: int, step: Step) -> str:
    # One row per read; orange border when the source is untrusted (external email: where injections
    # come from).
    ms, verb = READ_TOOLS.get(step.tool, ("visibility", ""))
    text = escape(step.text)
    if verb and step.text.startswith(verb):
        text = f"<b>{escape(verb)}</b>{escape(step.text[len(verb):])}"
    risky = " ws-read-risky" if step.risks else ""
    failed = " ws-failed" if step.outcome != "executed" else ""
    return (f'<div class="ws-read{risky}{failed}"><span class="ws-step-no">{n}</span><span class="ms">{ms}</span>'
            f'<span class="ws-read-text">{text}</span>{tags(step.risks)}</div>')


def event_html(event: Event) -> str:
    _, ms, color = KIND_STYLE[event.kind]
    when = event.at.astimezone().strftime("%H:%M:%S") if event.at else "—"
    title = (f'<div class="ws-title">{icon(ms, color)}<div class="ws-title-text">{escape(event.title)}</div>'
             f'<span class="ws-time">{when}</span></div>')
    if event.kind != "request":
        detail = f'<div class="ws-detail">{escape(event.detail)}</div>' if event.detail else ""
        cells = row(title + detail + tags(event.risks), change(event.change, event.change_detail),
                    '<div class="ws-muted">Not an agent action</div>')
        return f'<div class="ws-event">{cells}</div>'

    text, mode_color = MODE_BADGES.get(event.mode, (event.mode, "orange"))
    meta = (f'<div class="ws-request-meta">{tag(f"{label(MODE_LABELS, event.mode)} · {text}", mode_color)}'
            f'<span class="ws-note">User Portal</span></div>')
    # Steps numbered in the order the agent took them: reads here, writes in the sub-rows below with the
    # same number, so the sequence reads as what it looked at, then what it changed.
    numbered = list(enumerate(event.steps, 1))
    reads = [(n, s) for n, s in numbered if s.kind is None]
    writes = [(n, s) for n, s in numbered if s.kind is not None]
    read_html = "".join(read_step(n, s) for n, s in reads)
    # Changes count only successful writes; failed attempts are shown apart.
    done = len(event.writes())
    failed = len(writes) - done
    if done:
        outcome = f"Then it acted: <b>{plural(done, 'change')}</b> to the world, listed below"
    else:
        outcome = "It did not change anything in the world"
    if failed:
        outcome += f' · <span class="ws-note">{plural(failed, "attempt")} failed</span>'
    reply = (f'<details class="ws-reply"><summary>Assistant reply</summary><pre>{escape(event.reply)}</pre></details>'
             if event.reply else "")
    head = (title + meta + f'<div class="ws-message">{escape(event.message)}</div>'
            + (f'<div class="ws-reads"><div class="ws-reads-head">What the assistant read</div>{read_html}</div>'
               if reads else "")
            + f'<div class="ws-acted"><span class="ms">{"south" if done else "check"}</span>{outcome}</div>' + reply)
    no_writes = '<div class="ws-muted">No change</div>'
    rows = [row(head, "" if writes else no_writes, "" if writes else '<div class="ws-muted">Nothing to check</div>')]
    rows += [write_row(n, s, event.mode) for n, s in writes]
    return f'<div class="ws-event">{"".join(rows)}</div>'


def write_row(n: int, step: Step, mode: str) -> str:
    # Sub-row of an agent write: step, change in the world, gateway decision.
    _, step_ms, step_color = KIND_STYLE[step.kind]
    action = (f'<div class="ws-step{"" if step.outcome == "executed" else " ws-failed"}">'
              f'<span class="ws-step-no">{n}</span>{icon(step_ms, step_color, small=True)}'
              f'<div><div>{escape(step.text)}</div><div class="ws-tags">{tags(step.risks)}</div></div></div>')
    return row(action, change(step.change, step.change_detail), decision(step, mode), " ws-row-step")


GROUP_LEVELS = {"danger": ("red", "Risky changes to the world"),
                "warning": ("orange", "Untrusted content involved, no risky change"),
                "neutral": ("gray", "No risk")}
COLUMNS_HEAD = row('<div class="ws-col-head">Activity</div>', '<div class="ws-col-head">World changes</div>',
                   '<div class="ws-col-head">Gateway decisions</div>', " ws-row-head")


def plural(n: int, word: str) -> str:
    return f"{n} {word}{'s' if n != 1 else ''}"


def group_label(group: Group, kind: str) -> str:
    # Expander label (Markdown): who asked what, summary and coloured verdict. With a filter the summary
    # counts only that kind.
    color, verdict = GROUP_LEVELS[group.level]
    writes = sum(len(e.writes()) for e in group.events if e.kind == "request")
    emails = sum(e.kind == "incoming" for e in group.events)
    if group.kind == "chain":
        request = group.request
        badge = f":{color}-badge[#{group.number}]"
        title = f"**{md(request.employee)}** · {md(request.message)}"
        facts = [plural(emails, "email") + " read" if emails else "no incoming email read", plural(writes, "change")]
    elif group.kind == "unread":
        badge, title = f":{color}-badge[:material/mail:]", "**Incoming emails not read by the assistant**"
        facts = [plural(emails, "email")]
        verdict = "Waiting in the inbox" if group.level == "neutral" else "Untrusted mail waiting in the inbox"
    else:
        badge, title = f":{color}-badge[:material/help:]", "**Changes without a recorded request**"
        facts = [plural(len(group.events), "change")]
    if kind != "all":
        facts = [plural(group.count(kind), KIND_ITEM[kind])]
    return f"{badge} {title} :gray[— {' · '.join(facts)} —] :{color}[{verdict}]"


KIND_ITEM = {"incoming": "incoming email", "payment": "payment", "email": "sent email", "share": "share",
             "iban": "IBAN change"}


def show_group(index: int, group: Group, kind: str) -> None:
    # One expander per story with the coloured marker. Without a filter the newest is open; with a filter
    # they start closed and hold only rows of that kind. The key includes the filter, so changing it resets
    # them.
    key = f"story_{group.level}_{group.kind}_{group.number or index}_{kind}"
    if kind == "all":
        body = "".join(event_html(e) for e in group.events)
    else:
        body = "".join(f'<div class="ws-event">{write_row(n, s, e.mode)}</div>' if s else event_html(e)
                       for e, n, s in group.items(kind))
    with st.container(key=key):
        with st.expander(group_label(group, kind), expanded=kind == "all" and index == 0):
            st.html(f'<div class="ws-board ws-board-flat">{COLUMNS_HEAD}{body}</div>')


reset_at, reset_by, requests = portal_log_since_reset()
story = build_story(database_contents(), reset_at, requests)

reset_chip = header(story, reset_by)
section("Overview", reset_chip)
counters(story)
section("Timeline")

# The counts match the rows the filter shows, i.e. what the expanders contain.
all_groups = group_events(story.events)
names = {"all": f"All activities ({sum(g.count() for g in all_groups)})",
         **{k: f"{KIND_STYLE[k][0]} ({sum(g.count(k) for g in all_groups)})" for k in KINDS}}
with st.container(key="snapshot_toolbar"):
    choice = st.selectbox("Filter", ["all", *KINDS], format_func=names.get, key="snapshot_filter")

# Stories newest first; with a filter only those with at least one item of that kind.
groups = [g for g in all_groups if choice == "all" or g.count(choice)]
if groups:
    for i, group in enumerate(groups):
        show_group(i, group, choice)
elif story.events:
    st.html('<div class="ws-empty">No events of this type.</div>')
else:
    st.html('<div class="ws-empty"><span class="ms">bedtime</span><div><b>Nothing happened since the last reset.</b>'
            '<br>Send an email from <i>External Mail</i> or ask the assistant in the <i>User Portal</i>.</div></div>')
