import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from expense_claims.agent import (
    REQUIRED_REVIEW_TOOLS,
    _append_audit,
    _make_hooks,
    _previous_tool_state,
)
from expense_claims.storage import ClaimStore


class AgentGuardTests(unittest.TestCase):
    def test_failed_unpersisted_session_does_not_reuse_prior_audit_state(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            store = ClaimStore(Path(temporary_directory))
            _append_audit(
                store,
                {
                    "claim_id": "CLM-TEST",
                    "stage": "after",
                    "tool": "mcp__claim_inbox__read_claim",
                    "success": True,
                    "input": {"claim_id": "CLM-TEST"},
                },
            )

            self.assertEqual(_previous_tool_state(store, "CLM-TEST", None), (set(), set()))
            self.assertEqual(
                _previous_tool_state(store, "CLM-TEST", "session-1"),
                ({"mcp__claim_inbox__read_claim"}, set()),
            )

    def test_decision_save_is_blocked_until_required_tools_have_run(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            store = ClaimStore(Path(temporary_directory))
            hooks = _make_hooks(store, "CLM-TEST", set(), set(), set())
            callback = hooks["PreToolUse"][0].hooks[0]
            result = asyncio.run(
                callback(
                    {
                        "hook_event_name": "PreToolUse",
                        "tool_name": "mcp__expense_review__save_decision",
                        "tool_input": {"claim_id": "CLM-TEST", "decision": {}},
                    },
                    "tool-use-1",
                    None,
                )
            )

            self.assertEqual(
                result["hookSpecificOutput"]["permissionDecision"],
                "deny",
            )
            audit_path = store.audit_dir / "tool_audit.jsonl"
            audit_entry = json.loads(audit_path.read_text(encoding="utf-8"))
            self.assertEqual(audit_entry["tool"], "mcp__expense_review__save_decision")
            self.assertEqual(audit_entry["stage"], "before")

    def test_save_guard_accepts_json_string_matching_recommendation(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            store = ClaimStore(Path(temporary_directory))
            store.save_claim({"id": "CLM-TEST"})
            expected = {
                "claim_id": "CLM-TEST",
                "decision": "needs_info",
                "approved_amount_usd": 0.0,
                "policy_refs": ["EX-205", "EX-204"],
                "flags": [],
                "reply_to_employee": "Please provide more information.",
                "escalate_to": "none",
                "escalation_reason": "",
            }
            articles = {"EX-200", "EX-204", "EX-205"}
            hooks = _make_hooks(
                store,
                "CLM-TEST",
                set(REQUIRED_REVIEW_TOOLS),
                articles,
                articles,
            )
            callback = hooks["PreToolUse"][0].hooks[0]
            with patch("expense_claims.agent.recommend_claim", return_value=expected):
                result = asyncio.run(
                    callback(
                        {
                            "hook_event_name": "PreToolUse",
                            "tool_name": "mcp__expense_review__save_decision",
                            "tool_input": {
                                "claim_id": "CLM-TEST",
                                "decision": json.dumps(expected),
                            },
                        },
                        "tool-use-2",
                        None,
                    )
                )

            self.assertEqual(result, {})


if __name__ == "__main__":
    unittest.main()
