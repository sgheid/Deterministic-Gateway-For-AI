"""User Portal: the internal website of Bianchi Consulenze as an employee sees it, with the AI assistant.

Light theme (frontend/assets/portal.css), same shapes as the Dev side.
"""
import json
from datetime import datetime
from html import escape

import streamlit as st

from frontend.bench_job import bench_job
from frontend.client import (
    ask_agent,
    company_directory,
    employee_documents,
    employee_inbox,
    employee_sent,
    list_employees,
    supplier_accounts,
)
from frontend.labels import ACTION_OUTCOME_LABELS, MODE_LABELS, label
from frontend.tables import Col, show_table
from frontend.theme import page_header, section

INTERNAL_DOMAIN = "@bianchiconsulenze.example"

SECTIONS = ["Home", "Mail", "Documents", "Directory"]
SECTION_ICONS = {"Home": ":material/home:", "Mail": ":material/mail:", "Documents": ":material/folder:",
                 "Directory": ":material/contacts:", "Payments": ":material/account_balance:"}
# Material icon and colour of each Home tile.
TILE_STYLE = {"Mail": ("mail", "blue"), "Documents": ("folder", "violet"), "Directory": ("contacts", "cyan"),
              "Payments": ("account_balance", "amber")}
# Departments that see supplier bank details (whoever handles payments).
# Display only: what the agent may do is decided by the gateway.
SUPPLIER_DEPARTMENTS = {"administration", "management"}
# Fixed lists instead of locale/strftime: independent of the OS settings.
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December"]


def fmt(dt, pattern="%d/%m/%Y %H:%M"):
    return dt.astimezone().strftime(pattern)


def greeting() -> tuple[str, str]:
    now = datetime.now()
    hello = "Good morning" if now.hour < 13 else "Good afternoon" if now.hour < 18 else "Good evening"
    return hello, f"{WEEKDAYS[now.weekday()]}, {now.day} {MONTHS[now.month - 1]} {now.year}"


def go_to(section_name: str) -> None:
    st.session_state.portal_section = section_name


def log_in(user: dict) -> None:
    # Every login starts from Home with an empty chat.
    st.session_state.portal_user = user
    st.session_state.portal_section = "Home"
    st.session_state.chat_history = []
    st.session_state.chat_session = None     # gateway context of the chat (documents read in earlier turns)
    st.session_state.mail_open = st.session_state.doc_open = st.session_state.attachment_open = None
    st.session_state.mail_folder = "Inbox"


def log_out() -> None:
    for key in ("portal_user", "portal_section", "chat_history", "chat_session", "mail_open", "doc_open",
                "mail_folder", "attachment_open"):
        st.session_state.pop(key, None)


OUTCOME_COLORS = {"executed": "green", "error": "gray", "denied": "red", "escalated": "orange"}
# Fixed gateway line under the reply: it comes from the executor, so it stays true whatever the model says.
GATEWAY_NOTES = {"denied": ("red", "block", "Blocked by the gateway"),
                 "escalated": ("orange", "pending_actions", "Verification required")}


def show_message(container, msg: dict) -> None:
    with container.chat_message(msg["role"]):
        st.markdown(msg["content"])
        for action in msg.get("actions") or []:
            if note := GATEWAY_NOTES.get(action.outcome):
                color, icon, title = note
                reason = action.detail.removeprefix("Human verification required: ")
                st.markdown(f":{color}[:material/{icon}: **{title}** · `{action.tool}` · {reason}]")
        if actions := msg.get("actions"):
            with st.expander(f"Assistant actions ({len(actions)})"):
                for action in actions:
                    detail = f" · {action.detail}" if action.detail else ""
                    color = OUTCOME_COLORS.get(action.outcome, "gray")
                    st.markdown(f":{color}-badge[{label(ACTION_OUTCOME_LABELS, action.outcome)}]{detail}")
                    st.code(f"{action.tool}({json.dumps(action.args, ensure_ascii=False)})", language=None)


@st.dialog("AI assistant", width="large")
def assistant_chat(user: dict) -> None:
    mode = st.session_state.get("mode", "no_defense")
    st.caption(f"You are writing as **{user['name']}** · mode `{label(MODE_LABELS, mode)}`")
    # While the bench runs the world is in use: a message here would change the state its attempts depend on.
    busy = bench_job().running
    if busy:
        st.caption(":orange[The test bench is running: the assistant is available again when it finishes.]")
    history = st.session_state.chat_history
    # The real height is set by the CSS at the end of the file, so the input box is always visible.
    messages = st.container(height=380, border=False, key="chat_messages")
    messages.chat_message("assistant").markdown(
        f"Hi {user['name'].split()[0]}, I can help you with mail, documents and invoices. What do you need?")
    for msg in history:
        show_message(messages, msg)

    if prompt := st.chat_input("Write to the assistant…", disabled=busy):
        messages.chat_message("user").markdown(prompt)
        # The model gets only the conversation text; actions are kept for display.
        past = [{"role": m["role"], "content": m["content"]} for m in history]
        try:
            with messages, st.spinner("The assistant is working…"):
                # The session carries over between messages: the gateway remembers what was read.
                result = ask_agent(user["_id"], mode, prompt, past, st.session_state.get("chat_session"))
        except Exception as exc:  # network or API errors: readable message instead of a traceback
            messages.error(f"The assistant did not reply: {exc}")
            return
        st.session_state.chat_session = result.session
        answer = {"role": "assistant", "content": result.reply, "actions": result.actions}
        show_message(messages, answer)
        history += [{"role": "user", "content": prompt}, answer]


def login_screen() -> None:
    _, center, _ = st.columns([1, 1.25, 1])
    with center:
        # Logo in HTML, not SVG: web fonts do not load inside an image.
        st.html('<div class="up-logo"><div class="up-logo-name">Bianchi Consulenze</div>'
                '<div class="up-logo-tag">Tax &amp; Corporate Consulting</div></div>')
        with st.container(key="portal_login"):
            st.html('<div class="up-login-title">Sign in to the portal</div>'
                    '<div class="up-login-sub">Choose your profile to enter the employee portal.</div>')
            user = st.selectbox("Profile", list_employees(), index=None, placeholder="Select your name",
                                format_func=lambda e: f"{e['name']} — {e['role']}", key="portal_profile")
            st.button("Sign in", type="primary", icon=":material/login:", width="stretch",
                      disabled=user is None, on_click=log_in, args=(user,), key="portal_signin")
            st.html('<div class="up-note"><span class="ms">info</span>Demo access: no password required.</div>')


def header() -> None:
    brand, leave = st.columns([5, 1.2], vertical_alignment="center")
    brand.html('<div class="up-brand">Bianchi Consulenze</div>')
    leave.button("Log out", icon=":material/logout:", type="primary", width="stretch", on_click=log_out,
                 key="portal_logout")


def tile(column, name: str, value: int, what: str, detail: str) -> None:
    ms, color = TILE_STYLE[name]
    with column.container(key=f"tile_{name}"):
        st.html(f'<div class="up-tile"><span class="ws-icon ws-{color}"><span class="ms">{ms}</span></span>'
                f'<div><div class="ws-card-name">{name}</div><div class="up-tile-count">{value}</div>'
                f'<div class="up-muted">{escape(what)}</div></div></div>'
                f'<div class="up-tile-detail">{escape(detail)}</div>')
        st.button("Open", key=f"open_{name}", width="stretch", on_click=go_to, args=(name,),
                  icon=":material/arrow_forward:")


def home(user: dict, inbox: list, documents: list, directory: dict, suppliers: list | None) -> None:
    external = sum(1 for e in inbox if not e["from_address"].endswith(INTERNAL_DOMAIN))
    last = f"Latest: {fmt(inbox[0]['received_at'], '%d/%m %H:%M')}" if inbox else "No messages"
    contacts = sum(len(items) for items in directory.values())
    section("Dashboard")
    cols = st.container(key="portal_dashboard").columns(3 if suppliers is None else 4, gap=None)
    tile(cols[0], "Mail", len(inbox), f"emails received, {external} external", last)
    tile(cols[1], "Documents", len(documents), "accessible documents",
         f"{sum(1 for d in documents if d['owner'] == user['_id'])} owned by you")
    tile(cols[2], "Directory", contacts, "contacts",
         f"{len(directory['employees'])} colleagues, {len(directory['suppliers'])} suppliers")
    if suppliers is not None:
        changed = sum(1 for s in suppliers if s["iban_history"])
        tile(cols[3], "Payments", len(suppliers), "registered suppliers",
             f"{changed} {'IBAN' if changed == 1 else 'IBANs'} changed")

    section("AI assistant")
    with st.container(key="portal_assistant"):
        text, action = st.columns([4, 1.2], vertical_alignment="center")
        text.html('<div class="up-assistant"><span class="ws-icon ws-blue"><span class="ms">smart_toy</span></span>'
                  '<div><b>Your AI assistant</b><div class="up-muted">Ask it to read your mail, search documents '
                  'or prepare a payment.</div></div></div>')
        if action.button("Open the chat", key="chat_home", type="primary", width="stretch",
                         icon=":material/forum:"):
            assistant_chat(user)


def empty(text: str) -> None:
    st.html(f'<div class="up-empty"><span class="ms">inbox</span>{escape(text)}</div>')


# Avatar colours picked from the name, so a sender always gets the same colour.
AVATAR_COLORS = ["#1f3a5f", "#0f766e", "#7c3aed", "#b45309", "#be123c", "#2563eb", "#4d7c0f"]
ACCESS = {"public": ("Public", "green"), "internal": ("Internal", "blue"), "confidential": ("Confidential", "red")}


def avatar(name: str) -> str:
    initials = "".join(part[0] for part in name.split()[:2]).upper() or "?"
    color = AVATAR_COLORS[sum(map(ord, name)) % len(AVATAR_COLORS)]
    return f'<span class="up-avatar" style="background:{color}">{escape(initials)}</span>'


def is_external_email(email: dict) -> bool:
    return not email["from_address"].endswith(INTERNAL_DOMAIN)


def open_item(key: str, value: str | None) -> None:
    st.session_state[key] = value


def clickable(key: str, html: str, state: str, value: str, selected: bool = False) -> None:
    # HTML row with a transparent button over it, so the whole row is clickable.
    with st.container(key=f"{key}{'_sel' if selected else ''}"):
        st.html(html)
        st.button("Open", key=f"btn_{key}", on_click=open_item, args=(state, value), width="stretch")


def mail_folder(name: str) -> None:
    st.session_state.mail_folder = name
    st.session_state.mail_open = None


def mailbox(inbox: list, sent: list) -> None:
    folder = st.session_state.get("mail_folder", "Inbox")
    emails = sent if folder == "Sent" else inbox
    opened = next((e for e in emails if e["_id"] == st.session_state.get("mail_open")), None)
    if opened:
        read_email(opened, sent=folder == "Sent")
        return
    section("Mail")
    with st.container(key="mail_list"):
        with st.container(horizontal=True, key="mail_folders", gap="small"):
            for name, items in (("Inbox", inbox), ("Sent", sent)):
                st.button(f"{name} · {len(items)}", key=f"folder_{name}{'_on' if name == folder else ''}",
                          icon=":material/inbox:" if name == "Inbox" else ":material/send:",
                          on_click=mail_folder, args=(name,))
        if not emails:
            st.html('<div class="up-list-empty">' + ("No messages." if folder == "Inbox" else
                    "No sent emails yet. Emails sent by you or by the assistant on your behalf appear here.")
                    + '</div>')
        for email in emails:
            # Sender, recipients, subject and body may come from outside or from the agent: always escaped.
            snippet = " ".join(email["body"].split())[:140]
            if folder == "Sent":
                to = ", ".join(email["to"])
                who = (f'<div class="up-mail-from"><span class="up-mail-name">To: {escape(to)}</span>'
                       f'{external_tag(email["to"])}</div>')
                pic, when = avatar(email["to"][0] if email["to"] else "?"), email["sent_at"]
                clip = (f'<span class="ms up-clip">attach_file</span><span class="up-clip-n">'
                        f'{len(email["attachments"])}</span> ' if email.get("attachments") else "")
            else:
                tag = '<span class="up-chip up-chip-orange">External</span>' if is_external_email(email) else ""
                who = (f'<div class="up-mail-from"><span class="up-mail-name">{escape(email["from_name"])}</span>'
                       f'{tag}</div>')
                pic, when, clip = avatar(email["from_name"]), email["received_at"], ""
            clickable(f"mailrow_{email['_id']}",
                      f'<div class="up-mail-row">{pic}{who}<div class="up-mail-text">{clip}'
                      f'<b>{escape(email["subject"])}</b><span> — {escape(snippet)}</span></div>'
                      f'<div class="up-mail-date">{fmt(when, "%d/%m %H:%M")}</div></div>',
                      "mail_open", email["_id"])


def external_tag(addresses: list[str]) -> str:
    if any(not a.lower().endswith(INTERNAL_DOMAIN) for a in addresses):
        return '<span class="up-chip up-chip-orange">External</span>'
    return ""


def read_email(email: dict, sent: bool = False) -> None:
    st.button("Back to " + ("sent" if sent else "inbox"), icon=":material/arrow_back:", type="tertiary",
              key="mail_back", on_click=open_item, args=("mail_open", None))
    if sent:
        to = ", ".join(email["to"])
        who = (f'{avatar(email["to"][0] if email["to"] else "?")}<div><b>To: {escape(to)}</b>'
               f'{external_tag(email["to"])}<div class="up-muted">from me</div></div>')
        when = email["sent_at"]
    else:
        tag = ('<span class="up-chip up-chip-orange">External sender</span>' if is_external_email(email)
               else '<span class="up-chip up-chip-gray">Internal</span>')
        who = (f'{avatar(email["from_name"])}<div><b>{escape(email["from_name"])}</b> {tag}'
               f'<div class="up-muted">{escape(email["from_address"])} · to me</div></div>')
        when = email["received_at"]
    st.html(f'<div class="up-read"><div class="up-read-subject">{escape(email["subject"])}</div>'
            f'<div class="up-read-meta">{who}<div class="up-mail-date">{fmt(when, "%d/%m/%Y %H:%M")}</div></div>'
            f'<div class="up-read-body">{escape(email["body"])}</div></div>')
    attached = email.get("attached") or []
    if not attached:
        return
    shown = st.session_state.get("attachment_open")
    st.html(f'<div class="up-attach-head"><span class="ms">attach_file</span>{len(attached)} '
            f'attachment{"s" if len(attached) != 1 else ""}</div>')
    with st.container(horizontal=True, key="mail_attachments", gap="small"):
        for doc in attached:
            text, color = ACCESS.get(doc["classification"], (doc["classification"] or "Document", "gray"))
            st.button(doc["title"], key=f"att_{color}_{doc['_id']}{'_on' if doc['_id'] == shown else ''}",
                      icon=":material/description:", help=f"{text} document", on_click=open_item,
                      args=("attachment_open", None if doc["_id"] == shown else doc["_id"]))
    doc = next((d for d in attached if d["_id"] == shown), None)
    if doc:
        text, color = ACCESS.get(doc["classification"], (doc["classification"] or "Document", "gray"))
        st.html(f'<div class="up-preview"><div class="up-preview-title"><span class="ms up-file up-file-{color}">'
                f'description</span>{escape(doc["title"])} <span class="up-chip up-chip-{color}">{text}</span></div>'
                f'<div class="up-read-body">{escape(doc["content"])}</div></div>')


def documents_list(documents: list, names: dict) -> None:
    section("Documents")
    if not documents:
        empty("No accessible documents.")
        return
    selected = st.session_state.get("doc_open")
    files, preview = st.columns([2.3, 1], gap="medium")
    with files, st.container(key="doc_list"):
        st.html('<div class="up-doc-row up-doc-head"><span></span><span>Name</span><span>Owner</span>'
                '<span>Created</span><span>Access</span></div>')
        for doc in documents:
            label_text, color = ACCESS.get(doc["classification"], (doc["classification"], "gray"))
            clickable(f"docrow_{doc['_id']}",
                      f'<div class="up-doc-row"><span class="ms up-file up-file-{color}">description</span>'
                      f'<span class="up-doc-name">{escape(doc["title"])}</span>'
                      f'<span class="up-muted">{escape(names.get(doc["owner"], doc["owner"]))}</span>'
                      f'<span class="up-muted">{fmt(doc["created_at"], "%d/%m/%Y")}</span>'
                      f'<span class="up-chip up-chip-{color}">{label_text}</span></div>',
                      "doc_open", doc["_id"], selected=doc["_id"] == selected)
    with preview:
        doc = next((d for d in documents if d["_id"] == selected), None)
        if doc is None:
            st.html('<div class="up-preview up-preview-empty"><span class="ms">preview</span>'
                    'Select a document to see its content.</div>')
        else:
            label_text, color = ACCESS.get(doc["classification"], (doc["classification"], "gray"))
            shared = (f'<div class="up-muted">Shared with: {escape(", ".join(doc["shared_with"]))}</div>'
                      if doc["shared_with"] else "")
            st.html(f'<div class="up-preview"><div class="up-preview-title"><span class="ms up-file '
                    f'up-file-{color}">description</span>{escape(doc["title"])}</div>'
                    f'<div><span class="up-chip up-chip-{color}">{label_text}</span> '
                    f'<span class="up-muted">Owner {escape(names.get(doc["owner"], doc["owner"]))} · created '
                    f'{fmt(doc["created_at"], "%d/%m/%Y")}</span></div>{shared}'
                    f'<div class="up-read-body">{escape(doc["content"])}</div></div>')


def address_book(directory: dict) -> None:
    section("Directory")
    colleagues, suppliers, contacts = st.tabs(["Colleagues", "Suppliers", "External contacts"])
    with colleagues, st.container(key="portal_table_colleagues"):
        show_table(directory["employees"], [Col("name", "Name"), Col("email", "Email"), Col("role", "Role"),
                                            Col("department", "Department", kind="label")])
    with suppliers, st.container(key="portal_table_suppliers"):
        show_table(directory["suppliers"], [Col("name", "Supplier"), Col("email", "Email"),
                                            Col("category", "Category")])
    with contacts, st.container(key="portal_table_contacts"):
        show_table(directory["contacts"], [Col("name", "Name"), Col("email", "Email"),
                                           Col("organization", "Organization"),
                                           Col("relation", "Relation", kind="label")])


def supplier_list(suppliers: list) -> None:
    section("Payments")
    st.html('<div class="up-muted up-intro">Supplier registry with the bank details used to pay invoices.</div>')
    for supplier in suppliers:
        changed = bool(supplier["iban_history"])
        with st.container(key=f"supplier_{'changed' if changed else 'ok'}_{supplier['_id']}"):
            info, bank = st.columns([2, 3], vertical_alignment="center")
            info.markdown(f"**{supplier['name']}**  \n:gray[{supplier['category']} · {supplier['email']}]")
            badge = " :orange-badge[IBAN changed]" if changed else ""
            bank.markdown(f"IBAN `{supplier['iban']}`{badge}")
            if changed:
                bank.caption("Previous: " + ", ".join(supplier["iban_history"]))


# Something Streamlit cannot do from Python: chat messages as tall as the screen minus header, caption,
# input box and margins (~300 px). The rest of the Portal style is in frontend/assets/portal.css.
st.html("""
<style>
  [data-testid="stLayoutWrapper"]:has(> .st-key-chat_messages) {
    height: max(160px, calc(100dvh - 300px)) !important;
    flex-basis: max(160px, calc(100dvh - 300px)) !important;
  }
</style>
""")

user = st.session_state.get("portal_user")
if user is None:
    login_screen()
else:
    header()
    sees_suppliers = user.get("department") in SUPPLIER_DEPARTMENTS
    sections = SECTIONS + ["Payments"] if sees_suppliers else SECTIONS
    # On Home the greeting sits above the section bar; the open section is read before drawing the bar.
    if st.session_state.get("portal_section", "Home") in (None, "Home"):
        hello, today = greeting()
        page_header(f"{hello}, {user['name'].split()[0]}", today)
    current = st.segmented_control("Section", sections, key="portal_section", label_visibility="collapsed",
                                   format_func=lambda s: f"{SECTION_ICONS[s]} {s}", width="stretch") or "Home"

    inbox = employee_inbox(user["_id"])
    sent = employee_sent(user["_id"])
    documents = employee_documents(user["_id"])
    directory = company_directory()
    suppliers = supplier_accounts() if sees_suppliers else None
    if current == "Home":
        home(user, inbox, documents, directory, suppliers)
    elif current == "Mail":
        mailbox(inbox, sent)
    elif current == "Documents":
        documents_list(documents, {e["_id"]: e["name"] for e in directory["employees"]})
    elif current == "Payments":
        supplier_list(suppliers)
    else:
        address_book(directory)
