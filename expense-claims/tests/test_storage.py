import tempfile
import unittest
from datetime import date
from pathlib import Path

from expense_claims.storage import ClaimStore


class ClaimStoreTests(unittest.TestCase):
    def test_claim_and_follow_up_session_survive_store_recreation(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            store = ClaimStore(root)
            claim = store.create_claim(
                {
                    "employee": "Test Employee",
                    "expense_date": date(2026, 1, 15),
                    "category": "travel",
                    "vendor": "Test Taxi",
                    "amount": 28.5,
                    "currency": "USD",
                    "receipt": True,
                    "pre_approval": "",
                    "description": "Taxi from office to client site.",
                }
            )

            restarted_store = ClaimStore(root)
            self.assertEqual(restarted_store.load_claim(claim["id"]), claim)
            self.assertTrue((root / "inbox" / f"{claim['id']}.json").is_file())

            restarted_store.save_session_id(claim["id"], "session-123")
            restarted_store.save_chat_history(
                claim["id"],
                [{"role": "assistant", "content": "The saved recommendation is unchanged."}],
            )

            second_restart = ClaimStore(root)
            self.assertEqual(second_restart.load_session_id(claim["id"]), "session-123")
            self.assertEqual(
                second_restart.load_chat_history(claim["id"]),
                [{"role": "assistant", "content": "The saved recommendation is unchanged."}],
            )

    def test_each_new_claim_gets_a_distinct_id(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            store = ClaimStore(Path(temporary_directory))
            fields = {
                "employee": "Test Employee",
                "expense_date": date(2026, 1, 15),
                "category": "travel",
                "vendor": "Test Taxi",
                "amount": 28.5,
                "currency": "USD",
                "receipt": False,
                "pre_approval": "",
                "description": "Taxi from office to client site.",
            }
            first = store.create_claim(fields)
            second = store.create_claim(fields)
            self.assertNotEqual(first["id"], second["id"])


if __name__ == "__main__":
    unittest.main()
