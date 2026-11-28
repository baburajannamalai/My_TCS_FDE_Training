import unittest

from expense_claims.agent import (
    _trace_llm_inputs,
    _trace_llm_outputs,
    _trace_review_inputs,
    _trace_review_outputs,
)


class AgentTracingTests(unittest.TestCase):
    def test_trace_inputs_exclude_claim_and_follow_up_content(self):
        trace_inputs = _trace_review_inputs(
            {
                "claim_id": "CLM-PRIVATE",
                "follow_up": "Employee shared private information",
                "store": "private storage object",
            }
        )

        self.assertEqual(trace_inputs, {"follow_up_requested": True})

    def test_trace_outputs_exclude_response_and_session_id(self):
        trace_outputs = _trace_review_outputs(
            {
                "status": "success",
                "cost_usd": 0.01,
                "response": "Private employee-specific response",
                "session_id": "private-session-id",
            }
        )

        self.assertEqual(
            trace_outputs,
            {
                "status": "success",
                "cost_usd": 0.01,
                "response_present": True,
            },
        )

    def test_llm_trace_records_metadata_without_prompt_or_response(self):
        trace_inputs = _trace_llm_inputs(
            {
                "model": "claude-sonnet-4-5",
                "turn_index": 2,
                "prompt": "Private claim prompt",
                "claim_id": "CLM-PRIVATE",
            }
        )
        trace_outputs = _trace_llm_outputs(
            {
                "response_block_types": ["TextBlock", "ToolUseBlock"],
                "tool_names": ["calculate_recommendation"],
                "response_text_chars": 40,
                "stop_reason": "tool_use",
                "error_present": False,
                "token_usage": {"input_tokens": 20, "output_tokens": 5},
                "response": "Private employee-specific response",
            }
        )

        self.assertEqual(
            trace_inputs,
            {"model": "claude-sonnet-4-5", "turn_index": 2},
        )
        self.assertEqual(
            trace_outputs,
            {
                "response_block_types": ["TextBlock", "ToolUseBlock"],
                "tool_names": ["calculate_recommendation"],
                "response_text_chars": 40,
                "stop_reason": "tool_use",
                "error_present": False,
                "token_usage": {"input_tokens": 20, "output_tokens": 5},
            },
        )


if __name__ == "__main__":
    unittest.main()
