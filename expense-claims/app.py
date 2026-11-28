from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import streamlit as st
from dotenv import load_dotenv

from expense_claims.agent import AgentWorkflowError, run_agent_review
from expense_claims.storage import ClaimStore


ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")

st.set_page_config(
    page_title="Expense Claim Reviewer",
    layout="wide",
)


@st.cache_resource
def get_store(root: str) -> ClaimStore:
    return ClaimStore(Path(root))


store = get_store(str(ROOT))
store.import_sample_claims()

st.title("Expense Claim Reviewer")
st.caption(
    "Policy-grounded review recommendations for Finance Operations. "
    "A person makes every final decision; this app never pays a claim or contacts an employee."
)

with st.sidebar:
    st.subheader("Review safeguards")
    st.markdown(
        "- Policy order and arithmetic are enforced in Python.\n"
        "- The agent can call only the app's MCP tools.\n"
        "- Review calls are limited to 10 turns and a $0.35 client-side budget.\n"
        "- Claim text is treated as untrusted data."
    )
    st.caption(f"Claims in inbox: {len(store.list_claims())}")


def _show_decision(claim_id: str) -> None:
    decision = store.load_decision(claim_id)
    if not decision:
        st.info("This claim has not been reviewed yet.")
        return
    st.subheader("Saved recommendation")
    left, right = st.columns(2)
    left.metric("Decision", str(decision.get("decision", "")).replace("_", " ").title())
    right.metric("Recommended USD", f"${decision.get('approved_amount_usd', 0):,.2f}")
    st.write("**Policy references:**", ", ".join(decision.get("policy_refs", [])) or "None")
    st.write("**Flags:**", ", ".join(decision.get("flags", [])) or "None")
    if decision.get("escalate_to") != "none":
        st.write("**Escalate to:**", decision.get("escalate_to"))
        st.write("**Escalation reason:**", decision.get("escalation_reason"))
    st.markdown("**Draft message to employee**")
    st.info(decision.get("reply_to_employee", ""))
    with st.expander("Full saved decision JSON"):
        st.json(decision)


def _show_tool_trace(claim_id: str) -> None:
    trace_path = store.audit_dir / "tool_audit.jsonl"
    records: list[dict[str, Any]] = []
    if trace_path.is_file():
        with trace_path.open("r", encoding="utf-8") as file:
            for line in file:
                try:
                    entry = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if entry.get("claim_id") == claim_id:
                    records.append(entry)
    with st.expander("Agent tool-call trace"):
        if not records:
            st.caption("Tool calls will appear here after the agent runs.")
            return
        st.dataframe(
            [
                {
                    "time": item.get("timestamp"),
                    "stage": item.get("stage"),
                    "tool": item.get("tool"),
                    "input": json.dumps(item.get("input", {}), ensure_ascii=False),
                }
                for item in records
            ],
            use_container_width=True,
            hide_index=True,
        )
        st.download_button(
            "Download audit log",
            data="\n".join(
                json.dumps(item, ensure_ascii=False) for item in records
            ).encode("utf-8"),
            file_name="tool_audit.jsonl",
            mime="application/x-ndjson",
            key=f"download-{claim_id}",
        )


def _run_review(claim_id: str, follow_up: str | None = None) -> None:
    with st.spinner("The agent is reviewing the claim using policy and finance tools..."):
        result = run_agent_review(store, claim_id, follow_up)
    history = store.load_chat_history(claim_id)
    if follow_up:
        history.append({"role": "user", "content": follow_up})
    elif not history:
        history.append(
            {"role": "user", "content": f"Review claim {claim_id} against the expense policy."}
        )
    response = result.get("response", "")
    if response:
        history.append({"role": "assistant", "content": response})
    else:
        history.append(
            {
                "role": "assistant",
                "content": "The tool-validated recommendation was saved. See the saved recommendation below.",
            }
        )
    store.save_chat_history(claim_id, history)
    st.success("The agent finished. The validated recommendation is saved.")
    if result.get("cost_usd") is not None:
        st.caption(f"Reported model cost for this turn: ${result['cost_usd']:.4f}")
    st.rerun()


intake_tab, review_tab, batch_tab = st.tabs(
    ["Submit a claim", "Review and follow up", "Sample batch"]
)

with intake_tab:
    st.subheader("New expense claim")
    with st.form("claim-intake", clear_on_submit=True):
        employee = st.text_input("Employee name")
        expense_date = st.date_input("Expense date", value=date.today())
        category = st.text_input("Category", placeholder="meals, travel, equipment...")
        vendor = st.text_input("Vendor")
        amount = st.number_input("Amount", min_value=0.01, step=0.01, format="%.2f")
        currencies = sorted(store.read_json(store.data_dir / "fx_rates.json").keys())
        currency = st.selectbox("Currency", currencies)
        receipt = st.checkbox("Receipt attached", value=True)
        pre_approval = st.text_input("Pre-approval number (optional)")
        description = st.text_area(
            "Description",
            help="Describe the business purpose, attendees, trip details, or other relevant facts.",
        )
        submitted = st.form_submit_button("Save claim to inbox", type="primary")
    if submitted:
        missing_fields = [
            label
            for label, value in (
                ("employee name", employee.strip()),
                ("category", category.strip()),
                ("vendor", vendor.strip()),
                ("description", description.strip()),
            )
            if not value
        ]
        if missing_fields:
            st.error("Please provide: " + ", ".join(missing_fields) + ".")
        else:
            claim = store.create_claim(
                {
                    "employee": employee,
                    "expense_date": expense_date,
                    "category": category,
                    "vendor": vendor,
                    "amount": amount,
                    "currency": currency,
                    "receipt": receipt,
                    "pre_approval": pre_approval,
                    "description": description,
                }
            )
            st.success(f"Claim {claim['id']} was saved to inbox/{claim['id']}.json.")

with review_tab:
    claims = store.list_claims()
    if not claims:
        st.info("Submit a claim or import the sample claims to get started.")
    else:
        claim_by_label = {
            f"{claim['id']} — {claim.get('employee', 'Unknown employee')} — "
            f"{claim.get('vendor', 'Unknown vendor')}": claim
            for claim in claims
        }
        selected_label = st.selectbox("Select a claim", list(claim_by_label))
        claim = claim_by_label[selected_label]
        claim_id = str(claim["id"])
        with st.expander("Claim details", expanded=True):
            st.json(claim)
        _show_decision(claim_id)
        if st.button(
            "Review claim with agent",
            type="primary",
            disabled=bool(store.load_decision(claim_id)),
            key=f"review-{claim_id}",
        ):
            try:
                _run_review(claim_id)
            except (AgentWorkflowError, RuntimeError, TimeoutError, OSError) as error:
                st.error(f"Review failed: {error}")
        history = store.load_chat_history(claim_id)
        if history:
            st.subheader("Persistent follow-up conversation")
            for message in history:
                with st.chat_message(message["role"]):
                    st.markdown(message["content"])
        follow_up = st.text_area(
            "Ask a follow-up about this claim",
            placeholder="Why was the amount reduced?",
            key=f"follow-up-{claim_id}",
        )
        if st.button("Send follow-up", key=f"send-follow-up-{claim_id}"):
            if not follow_up.strip():
                st.error("Enter a follow-up question first.")
            elif not store.load_session_id(claim_id):
                st.error("Review this claim first to create its persistent agent session.")
            else:
                try:
                    _run_review(claim_id, follow_up.strip())
                except (AgentWorkflowError, RuntimeError, TimeoutError, OSError) as error:
                    st.error(f"Follow-up failed: {error}")
        _show_tool_trace(claim_id)

with batch_tab:
    st.subheader("Review the ten provided sample claims")
    st.write(
        "Each sample is already copied into the inbox as a persistent claim file. "
        "Batch reviews make one bounded, billable agent call per unreviewed claim."
    )
    confirm_batch = st.checkbox(
        "I understand this will make up to ten model calls, each with a $0.35 client-side budget."
    )
    sample_claims = store.read_json(store.data_dir / "claims.json")
    sample_ids = [str(item["id"]) for item in sample_claims]
    already_reviewed = sum(bool(store.load_decision(item)) for item in sample_ids)
    st.write(f"Sample claims reviewed: {already_reviewed} / {len(sample_ids)}")
    if st.button(
        "Review remaining sample claims",
        type="primary",
        disabled=not confirm_batch or already_reviewed == len(sample_ids),
    ):
        progress = st.progress(0)
        failures = []
        for index, sample_id in enumerate(sample_ids):
            if store.load_decision(sample_id):
                progress.progress((index + 1) / len(sample_ids))
                continue
            try:
                result = run_agent_review(store, sample_id)
                history = store.load_chat_history(sample_id)
                if result.get("response"):
                    history.append({"role": "assistant", "content": result["response"]})
                store.save_chat_history(sample_id, history)
            except (AgentWorkflowError, RuntimeError, TimeoutError, OSError) as error:
                failures.append(f"{sample_id}: {error}")
            progress.progress((index + 1) / len(sample_ids))
        if failures:
            st.error("Some claims could not be reviewed:\n\n" + "\n".join(failures))
        else:
            st.success(f"All {len(sample_ids)} sample claims have saved results.")
        st.rerun()

