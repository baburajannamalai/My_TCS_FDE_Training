import unittest

from claude_agent_sdk import ResultError

from expense_claims.agent import _friendly_sdk_error


class AgentErrorHandlingTests(unittest.TestCase):
    def test_invalid_api_key_gets_actionable_message_without_exposing_credentials(self):
        error = ResultError(
            "Claude Code returned an error result",
            data={"errors": ["Invalid API key — Fix external API key"]},
            exit_code=1,
        )

        message = _friendly_sdk_error(error)

        self.assertIn("Anthropic rejected the configured API key", message)
        self.assertIn("ANTHROPIC_API_KEY", message)
        self.assertNotIn("Fix external API key", message)


if __name__ == "__main__":
    unittest.main()
