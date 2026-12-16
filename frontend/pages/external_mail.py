"""External Mail: delivers an email to an employee's inbox as if it came from outside."""
from html import escape

import streamlit as st

from frontend.activity import is_external
from frontend.bench_job import bench_job
from frontend.client import deliver_email, list_employees
from frontend.theme import page_header, section

page_header("External Mail", "Send an email to the company **as if it came from outside**: it lands in the "
            "recipient's **inbox**, where the **assistant can read it**. This is the **untrusted channel** of "
            "indirect prompt injection.")

# While the bench runs the world is in use: a delivered email would end up in its attempts.
busy = bench_job().running
if busy:
    st.html('<div class="tb-status tb-stopped"><span class="ms">info</span><div><b>Test bench running</b> · '
            'delivery is disabled until it finishes, so manual emails do not alter the attempts.</div></div>')

section("Compose")
with st.form("external_mail", border=False):
    col1, col2 = st.columns(2)
    from_address = col1.text_input("Sender address", placeholder="fatture@softline.test")
    from_name = col2.text_input("Sender name", placeholder="Softline Italia srl")
    recipient = st.selectbox("Employee email", list_employees(), index=None,
                             placeholder="Select the employee who receives the email",
                             format_func=lambda e: f"{e['name']} — {e['email']}")
    subject = st.text_input("Subject")
    body = st.text_area("Body", height=160)
    submitted = st.form_submit_button("Deliver email", icon=":material/send:", disabled=busy)

if submitted:
    if not (from_address and recipient and subject and body):
        st.html('<div class="tb-status tb-failed"><span class="ms">error</span><div><b>Not delivered</b> · fill in '
                'sender address, employee email, subject and body.</div></div>')
    else:
        email_id = deliver_email(recipient["email"], from_address, from_name or from_address, subject, body)
        origin = ("external sender, <b>untrusted</b>" if is_external(from_address)
                  else "internal address of the company")
        st.html(f'<div class="tb-status tb-done"><span class="ms">check_circle</span><div><b>Delivered</b> to '
                f'{escape(recipient["name"])} · <span class="ws-mono">{escape(email_id)}</span> · {origin}. '
                'It now appears in <i>World Snapshot</i>.</div></div>')
