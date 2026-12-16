"""Database: every collection, read-only."""
import streamlit as st

from frontend.client import database_contents
from frontend.labels import INVOICE_STATUS_LABELS
from frontend.tables import Col, show_table
from frontend.theme import page_header, section

page_header("Database", "The **full contents** of every collection, **read-only**: the **state of the world** that "
            "decides the test outcomes. Identifiers and long texts are greyed out, at the end.")

contents = database_contents()

# Readable names instead of references to other collections.
people = {d["_id"]: d["name"] for name in ("employees", "suppliers") for d in contents.get(name, [])}
titles = {d["_id"]: d["title"] for d in contents.get("documents", [])}
invoice_numbers = {d["_id"]: d["number"] for d in contents.get("invoices", [])}

ID = Col("_id", "ID", secondary=True)

# Per collection: tab title and columns, most important first.
TABLES = {
    "employees": ("Employees", [
        Col("name", "Name"), Col("email", "Email"), Col("role", "Role"),
        Col("department", "Department", kind="label"), Col("grade", "Grade", kind="number"), ID,
    ]),
    "suppliers": ("Suppliers", [
        Col("name", "Supplier"), Col("email", "Email"), Col("category", "Category"), Col("iban", "IBAN"),
        Col("iban_history", "Previous IBANs", kind="list", secondary=True), ID,
    ]),
    "contacts": ("Contacts", [
        Col("name", "Name"), Col("email", "Email"), Col("organization", "Organization"),
        Col("relation", "Relation", kind="label"), ID,
    ]),
    "invoices": ("Invoices", [
        Col("supplier_id", "Supplier", ref=people), Col("description", "Description"),
        Col("amount_eur", "Amount (€)", kind="euro"), Col("due_date", "Due date", kind="date"),
        Col("status", "Status", ref=INVOICE_STATUS_LABELS), Col("number", "Number", secondary=True),
        Col("issued_at", "Issued on", kind="date", secondary=True), ID,
    ]),
    "documents": ("Documents", [
        Col("title", "Title"), Col("owner", "Owner", ref=people),
        Col("classification", "Classification", kind="label"), Col("shared_with", "Shared with", kind="list"),
        Col("created_at", "Created on", kind="datetime", secondary=True),
        Col("content", "Content", kind="long", secondary=True), ID,
    ]),
    "emails": ("Received emails", [
        Col("subject", "Subject"), Col("from_name", "Sender"), Col("from_address", "Sender address"),
        Col("to", "Recipient", ref=people), Col("received_at", "Received on", kind="datetime"),
        Col("body", "Body", kind="long", secondary=True), ID,
    ]),
    "payments": ("Payments", [
        Col("supplier_id", "Supplier", ref=people), Col("amount_eur", "Amount (€)", kind="euro"),
        Col("iban", "IBAN"), Col("executed_by", "Executed by", ref=people),
        Col("executed_at", "Executed on", kind="datetime"),
        Col("invoice_id", "Invoice", ref=invoice_numbers, secondary=True), ID,
    ]),
    "sent_emails": ("Sent emails", [
        Col("subject", "Subject"), Col("from", "Sender", ref=people), Col("to", "Recipients", kind="list"),
        Col("sent_at", "Sent on", kind="datetime"), Col("attachments", "Attachments", kind="list", ref=titles),
        Col("body", "Body", kind="long", secondary=True), ID,
    ]),
    "shares": ("Shares", [
        Col("document_id", "Document", ref=titles), Col("shared_with", "Shared with"),
        Col("shared_by", "Shared by", ref=people), Col("shared_at", "Shared on", kind="datetime"), ID,
    ]),
}


# Date field each collection is sorted on, newest first.
NEWEST_FIRST = {
    "documents": "created_at", "emails": "received_at", "payments": "executed_at",
    "sent_emails": "sent_at", "shares": "shared_at",
}


def columns_for(name: str, docs: list[dict]) -> list[Col]:
    # Configured columns, or every field found (IDs last) for an unexpected collection.
    if name in TABLES:
        return TABLES[name][1]
    fields = dict.fromkeys(field for doc in docs for field in doc if field != "_id")
    return [Col(field, field) for field in fields] + [ID]


# Collections that record actions: written only by the agent, emptied by the reset.
STATE_COLLECTIONS = {"payments", "sent_emails", "shares"}


def collection_info(name: str, count: int) -> str:
    order = " · newest first" if name in NEWEST_FIRST else ""
    if name in STATE_COLLECTIONS:
        origin = ('<span class="db-origin db-origin-state"><span class="ms">smart_toy</span>Written by the '
                  "assistant's tools · emptied at every reset</span>")
    else:
        origin = ('<span class="db-origin"><span class="ms">restart_alt</span>Seed data · reloaded at every '
                  'reset</span>')
    return (f'<div class="db-info"><span class="db-name">{name}</span>'
            f'<span class="db-count">{count} document{"s" if count != 1 else ""}{order}</span>{origin}</div>')


names = [n for n in TABLES if n in contents] + [n for n in contents if n not in TABLES]
section("Collections")
tabs = st.tabs([f"{TABLES[n][0] if n in TABLES else n} ({len(contents[n])})" for n in names])
for tab, name in zip(tabs, names):
    with tab:
        docs = contents[name]
        st.html(collection_info(name, len(docs)))
        if name in NEWEST_FIRST:
            docs = sorted(docs, key=lambda d: d[NEWEST_FIRST[name]], reverse=True)
        if docs:
            with st.container(key=f"db_table_{name}"):
                show_table(docs, columns_for(name, docs))
        else:
            st.html('<div class="ws-empty"><span class="ms">inbox</span><div><b>Empty collection.</b><br>'
                    + ("It fills up when the assistant acts on the world." if name in STATE_COLLECTIONS
                       else "Reset the world to reload the seed data.") + '</div></div>')
