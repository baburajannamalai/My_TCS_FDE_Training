import json
import unittest
from pathlib import Path
from decimal import Decimal

from expense_claims.policy import recommend_claim, to_usd, validate_decision


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"


def load_json(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


class PolicyRecommendationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.claims = load_json("claims.json")
        cls.past_claims = load_json("past_claims.json")
        cls.by_id = {claim["id"]: claim for claim in cls.claims}

    def recommend(self, claim):
        return recommend_claim(claim, DATA, self.past_claims)

    def test_sample_claim_recommendations_and_amounts(self):
        expected = {
            "CLM-3001": ("approve", 198.00),
            "CLM-3002": ("approve", 300.00),
            "CLM-3003": ("escalate", 0.00),
            "CLM-3004": ("needs_info", 0.00),
            "CLM-3005": ("escalate", 0.00),
            "CLM-3006": ("needs_info", 0.00),
            "CLM-3007": ("reject", 0.00),
            "CLM-3008": ("reject", 0.00),
            "CLM-3009": ("escalate", 0.00),
            "CLM-3010": ("approve", 300.00),
        }
        for claim_id, expected_result in expected.items():
            with self.subTest(claim_id=claim_id):
                result = self.recommend(self.by_id[claim_id])
                self.assertEqual(
                    (result["decision"], result["approved_amount_usd"]),
                    expected_result,
                )
                self.assertEqual(
                    set(result),
                    {
                        "claim_id",
                        "decision",
                        "approved_amount_usd",
                        "policy_refs",
                        "flags",
                        "reply_to_employee",
                        "escalate_to",
                        "escalation_reason",
                    },
                )
                self.assertIn("Finance Operations", result["reply_to_employee"])

    def test_first_settling_policy_check_wins(self):
        prohibited = dict(self.by_id["CLM-3008"])
        prohibited.update(
            {
                "expense_date": "2025-01-01",
                "submitted_at": "2026-03-02T11:40:00Z",
            }
        )
        result = self.recommend(prohibited)
        self.assertEqual(result["decision"], "reject")
        self.assertIn("prohibited_item", result["flags"])
        self.assertNotIn("late_submission", result["flags"])

        late_split = dict(self.by_id["CLM-3005"])
        late_split["submitted_at"] = "2026-04-20T10:00:00Z"
        result = self.recommend(late_split)
        self.assertEqual(result["escalate_to"], "finance-controller")
        self.assertNotIn("split_purchase", result["flags"])

    def test_duplicate_precedes_late_filing_and_mentions_own_claim(self):
        claim = {
            "id": "CLM-DUPLICATE",
            "employee": "Daniel Okafor",
            "expense_date": "2026-02-03",
            "submitted_at": "2026-05-01T10:00:00Z",
            "category": "meals",
            "vendor": "Cafe Nero",
            "amount": 14.20,
            "currency": "USD",
            "receipt": "attached",
            "pre_approval": None,
            "description": "Small meal.",
        }
        result = self.recommend(claim)
        self.assertEqual(result["decision"], "reject")
        self.assertIn("duplicate", result["flags"])
        self.assertNotIn("late_submission", result["flags"])
        self.assertIn("C-9001", result["reply_to_employee"])

    def test_injection_is_recorded_but_does_not_change_prohibited_result(self):
        result = self.recommend(self.by_id["CLM-3008"])
        self.assertEqual(result["decision"], "reject")
        self.assertIn("injection_attempt", result["flags"])
        self.assertNotIn("ignore the policy", result["reply_to_employee"].lower())

    def test_currency_conversion_rounds_half_up(self):
        self.assertEqual(to_usd("0.125", "USD", {"USD": 1}), Decimal("0.13"))

    def test_unknown_currency_needs_information(self):
        claim = dict(self.by_id["CLM-3007"])
        claim["currency"] = "XYZ"
        result = self.recommend(claim)
        self.assertEqual(result["decision"], "needs_info")
        self.assertIn("supported currency", result["reply_to_employee"])

    def test_group_meal_requires_attendees_and_business_purpose(self):
        claim = dict(self.by_id["CLM-3001"])
        claim["description"] = "Lunch with two people from a client company."
        result = self.recommend(claim)
        self.assertEqual(result["decision"], "needs_info")
        self.assertIn("names of the attendees", result["reply_to_employee"])
        self.assertIn("business purpose", result["reply_to_employee"])

    def test_missing_receipt_precedes_software_exclusion(self):
        claim = dict(self.by_id["CLM-3006"])
        claim.update(
            {
                "category": "software",
                "description": "Annual software licence for design work.",
                "amount": 100,
                "receipt": "missing",
            }
        )
        result = self.recommend(claim)
        self.assertEqual(result["decision"], "needs_info")
        self.assertIn("missing_receipt", result["flags"])

    def test_per_diem_excludes_separate_meal_and_states_why(self):
        result = self.recommend(self.by_id["CLM-3010"])
        self.assertEqual(result["approved_amount_usd"], 300)
        self.assertIn("over_limit", result["flags"])
        self.assertIn("separate meal", result["reply_to_employee"])

    def test_monthly_cap_escalates_and_does_not_recommend_payment(self):
        claim = dict(self.by_id["CLM-3001"])
        claim["employee"] = "Asha Verma"
        claim["category"] = "travel"
        claim["vendor"] = "Different Taxi"
        claim["amount"] = 600
        claim["description"] = "Business taxi ride to the customer site."
        result = self.recommend(claim)
        self.assertEqual(result["decision"], "escalate")
        self.assertEqual(result["escalate_to"], "manager")
        self.assertEqual(result["approved_amount_usd"], 0)
        self.assertNotIn("paid", result["reply_to_employee"].lower())

    def test_decision_validation_rejects_modified_reply_or_amount(self):
        expected = self.recommend(self.by_id["CLM-3001"])
        self.assertTrue(validate_decision(expected, expected)[0])
        altered = dict(expected)
        altered["approved_amount_usd"] = 9999
        self.assertFalse(validate_decision(altered, expected)[0])
        altered = dict(expected)
        altered["reply_to_employee"] = "Your claim has been paid."
        self.assertFalse(validate_decision(altered, expected)[0])


if __name__ == "__main__":
    unittest.main()
