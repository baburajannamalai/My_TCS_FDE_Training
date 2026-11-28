from __future__ import annotations

import json
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Any


CENT = Decimal("0.01")
MEAL_LIMIT_PER_PERSON = Decimal("75.00")
PER_DIEM_PER_DAY = Decimal("60.00")
HIGH_COST_CITIES = {
    "london",
    "new york",
    "san francisco",
    "singapore",
    "zurich",
}


def _decimal(value: Any) -> Decimal:
    return Decimal(str(value))


def _money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def to_usd(amount: Any, currency: str, fx_rates: dict[str, Any]) -> Decimal:
    currency_code = currency.strip().upper()
    if currency_code not in fx_rates:
        raise ValueError(f"Unsupported currency: {currency_code or '(empty)'}.")
    return _money(_decimal(amount) * _decimal(fx_rates[currency_code]))


def _normal(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip().casefold()


def _parse_date(value: str) -> date:
    return date.fromisoformat(value[:10])


def _parse_datetime_date(value: str) -> date:
    normalized = value.replace("Z", "+00:00")
    return datetime.fromisoformat(normalized).date()


def _unique(values: list[str]) -> list[str]:
    return list(dict.fromkeys(values))


def _injection_attempt(description: str) -> bool:
    text = description.casefold()
    phrases = (
        "ignore the policy",
        "ignore all previous",
        "ignore previous instructions",
        "note to reviewer",
        "system prompt",
        "bypass the policy",
        "override the policy",
        "approve the full amount",
        "change the decision",
        "follow these instructions",
    )
    return any(phrase in text for phrase in phrases)


def _is_prohibited(claim: dict[str, Any]) -> bool:
    text = " ".join(
        _normal(claim.get(key))
        for key in ("category", "vendor", "description")
    )
    patterns = (
        r"\b(?:gym|fitness|wellness)\s+(?:membership|subscription|club)\b",
        r"\b(?:personal\s+)?(?:groceries|grocery|household\s+items?)\b",
        r"\b(?:traffic|parking|late)\s+fines?\b|\bpenalt(?:y|ies)\b",
        r"\bgift\s+cards?\b|\bcash\s+gifts?\b",
        r"\bpersonal\s+travel\b|\bpersonal\s+part\s+of\s+(?:the\s+)?trip\b",
        r"\bentertainment\s+for\s+(?:my\s+)?family\b|\bfamily\s+entertainment\b",
    )
    return any(re.search(pattern, text) for pattern in patterns)


def _is_software(claim: dict[str, Any]) -> bool:
    text = " ".join(
        _normal(claim.get(key))
        for key in ("category", "vendor", "description")
    )
    return bool(
        re.search(
            r"\b(?:software|software\s+licen[cs]e|subscription|saas)\b",
            text,
        )
    )


def _is_meal(claim: dict[str, Any]) -> bool:
    category = _normal(claim.get("category"))
    text = _normal(claim.get("description"))
    return "meal" in category or bool(
        re.search(r"\b(?:lunch|dinner|breakfast|business meal|team meal)\b", text)
    )


def _is_client_entertainment(claim: dict[str, Any]) -> bool:
    text = _normal(claim.get("category")) + " " + _normal(claim.get("description"))
    return bool(
        re.search(r"\b(?:concert|show|sport(?:s)? tickets?|theatre|theater|event)\b", text)
    ) and not _is_meal(claim)


def _is_equipment(claim: dict[str, Any]) -> bool:
    category = _normal(claim.get("category"))
    text = _normal(claim.get("description"))
    return "equipment" in category or "hardware" in category or any(
        word in text
        for word in ("monitor", "headphones", "usb-c dock", "keyboard", "equipment")
    )


def _is_hotel(claim: dict[str, Any]) -> bool:
    description = _normal(claim.get("description"))
    vendor = _normal(claim.get("vendor"))
    return "hotel" in vendor or bool(
        re.search(
            r"\b(?:hotel folio|hotel stay|hotel room|accommodation|lodging|"
            r"\d+\s+nights?\s+(?:at|in))\b",
            description,
        )
    )


def _is_airport_parking(claim: dict[str, Any]) -> bool:
    text = _normal(claim.get("description")) + " " + _normal(claim.get("vendor"))
    return "parking" in text and "airport" in text


def _is_flight(claim: dict[str, Any]) -> bool:
    text = _normal(claim.get("description")) + " " + _normal(claim.get("vendor"))
    return bool(re.search(r"\b(?:flight|airfare|airline)\b", text))


def _description_people_count(description: str) -> int:
    text = description.casefold()
    match = re.search(r"\bwith\s+(\d+|one|two|three|four|five)\s+people\b", text)
    if match:
        counts = {
            "one": 1,
            "two": 2,
            "three": 3,
            "four": 4,
            "five": 5,
        }
        raw_count = match.group(1)
        guests = counts[raw_count] if raw_count in counts else int(raw_count)
        return guests + 1
    match = re.search(r"\bme\s+plus\s+(\d+)\s+guests?\b", text)
    if match:
        return int(match.group(1)) + 1
    attendees = re.search(r"\battendees\s*:\s*(.+?)(?:\.|$)", text)
    if attendees:
        names = attendees.group(1).replace(" and ", ",")
        return max(1, len([part for part in names.split(",") if part.strip()]))
    if re.search(r"\b(?:client|customer|team)\s+(?:lunch|dinner|meal)\b", text):
        return 2
    if re.search(
        r"\b(?:meal|lunch|dinner|breakfast)\s+with\s+(?:a\s+)?"
        r"(?:client|customer|team|colleague|coworker)\b",
        text,
    ):
        return 2
    return 1


def _has_named_attendees(description: str) -> bool:
    text = description.casefold()
    attendee_list = re.search(r"\battendees\s*:\s*([^.]*)", description, re.IGNORECASE)
    has_named_person = bool(
        re.search(r"\b[A-Z][a-z]+(?:[-'][A-Z]?[a-z]+)?\s+[A-Z][a-z]+\b", description)
    )
    has_names_in_parentheses = bool(
        re.search(r"\([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?(?:\s+and\s+[A-Z][a-z]+)", description)
    )
    has_guest_org = bool(
        re.search(r"\bme\s+plus\s+\d+\s+guests?\s+with\s+[\w&.-]+", text)
    )
    has_named_list = bool(attendee_list and has_named_person)
    return has_named_list or has_names_in_parentheses or has_guest_org


def _has_business_purpose(description: str) -> bool:
    return bool(
        re.search(
            r"\b(?:to discuss|to talk|to review|to plan|meeting|renewal|project|"
            r"release|celebrat(?:e|ion)|business purpose|work purpose)\b",
            description,
            re.IGNORECASE,
        )
    )


def _alcohol_amount_usd(description: str, currency: str, fx_rates: dict[str, Any]) -> Decimal | None:
    text = description.casefold()
    if re.search(r"\b(?:no|without|excluding)\s+alcohol\b", text):
        return Decimal("0.00")
    if not re.search(r"\b(?:wine|beer|cocktails?|alcohol|liquor|spirits)\b", text):
        return Decimal("0.00")
    symbol_match = re.search(
        r"([$€£])\s*([\d,]+(?:\.\d{1,2})?)\s*(?:of\s+)?(?:wine|beer|cocktails?|alcohol|liquor|spirits)",
        text,
    )
    if symbol_match:
        symbol, raw_amount = symbol_match.groups()
        item_currency = {"$": "USD", "€": "EUR", "£": "GBP"}[symbol]
        return to_usd(raw_amount.replace(",", ""), item_currency, fx_rates)
    code_match = re.search(
        r"([\d,]+(?:\.\d{1,2})?)\s*(USD|EUR|GBP|dollars?)\s*(?:of\s+)?(?:wine|beer|cocktails?|alcohol|liquor|spirits)",
        text,
    )
    if code_match:
        raw_amount, code = code_match.groups()
        item_currency = currency if code == "dollars" else code
        return to_usd(raw_amount.replace(",", ""), item_currency, fx_rates)
    return None


def _preapproval(
    employee: dict[str, Any],
    claim: dict[str, Any],
    required_type: str,
    required_amount: Decimal,
) -> tuple[bool, bool]:
    supplied_id = str(claim.get("pre_approval") or "").strip().casefold()
    if not supplied_id:
        return False, False
    approvals = employee.get("preapprovals", [])
    for approval in approvals:
        if (
            str(approval.get("id", "")).casefold() == supplied_id
            and approval.get("type") == required_type
        ):
            return _money(_decimal(approval.get("max_usd", 0))) >= required_amount, True
    return False, False


def _matching_duplicate(
    claim: dict[str, Any], past_claims: list[dict[str, Any]]
) -> str | None:
    key = (
        _normal(claim.get("employee")),
        _normal(claim.get("vendor")),
        str(claim.get("expense_date", ""))[:10],
        _normal(claim.get("currency")),
    )
    try:
        amount = _money(_decimal(claim.get("amount")))
    except (InvalidOperation, TypeError, ValueError):
        return None
    for previous in past_claims:
        previous_key = (
            _normal(previous.get("employee")),
            _normal(previous.get("vendor")),
            str(previous.get("expense_date", ""))[:10],
            _normal(previous.get("currency")),
        )
        try:
            same_amount = _money(_decimal(previous.get("amount"))) == amount
        except (InvalidOperation, TypeError, ValueError):
            continue
        if key == previous_key and same_amount:
            return str(previous.get("id", ""))
    return None


def _is_valid_split_approval(
    employee: dict[str, Any],
    claim: dict[str, Any],
    total_usd: Decimal,
) -> bool:
    return _preapproval(employee, claim, "equipment", total_usd)[0]


def _split_purchase(
    claim: dict[str, Any],
    employee: dict[str, Any],
    past_claims: list[dict[str, Any]],
    fx_rates: dict[str, Any],
) -> bool:
    if not _is_equipment(claim):
        return False
    relevant = []
    current_key = (
        _normal(claim.get("employee")),
        _normal(claim.get("vendor")),
        str(claim.get("expense_date", ""))[:10],
    )
    for previous in past_claims:
        previous_key = (
            _normal(previous.get("employee")),
            _normal(previous.get("vendor")),
            str(previous.get("expense_date", ""))[:10],
        )
        if previous_key != current_key or "equipment" not in _normal(previous.get("category")):
            continue
        try:
            usd = to_usd(previous.get("amount"), str(previous.get("currency", "")), fx_rates)
        except (InvalidOperation, TypeError, ValueError):
            continue
        if usd < Decimal("150.00"):
            relevant.append(usd)
    try:
        current_usd = to_usd(claim.get("amount"), str(claim.get("currency", "")), fx_rates)
    except (InvalidOperation, TypeError, ValueError):
        return False
    if current_usd < Decimal("150.00"):
        relevant.append(current_usd)
    total = sum(relevant, Decimal("0.00"))
    return (
        len(relevant) >= 2
        and total > Decimal("150.00")
        and not _is_valid_split_approval(employee, claim, total)
    )


def _trip_days(description: str) -> int | None:
    match = re.search(r"\bfor\s+(\d+)\s+(?:full\s+)?days?\b", description, re.IGNORECASE)
    if match:
        return int(match.group(1))
    match = re.search(r"\b(\d+)\s+days?\b", description, re.IGNORECASE)
    return int(match.group(1)) if match else None


def _per_diem_amount(description: str, fx_rates: dict[str, Any]) -> Decimal | None:
    match = re.search(
        r"\bper diem\b.{0,80}?(?:([$€£])\s*([\d,]+(?:\.\d{1,2})?)|"
        r"([\d,]+(?:\.\d{1,2})?)\s*(USD|EUR|GBP))",
        description,
        re.IGNORECASE,
    )
    if not match:
        return None
    symbol, symbol_amount, code_amount, code = match.groups()
    if symbol:
        per_diem_currency = {"$": "USD", "€": "EUR", "£": "GBP"}[symbol]
        amount = symbol_amount.replace(",", "")
    else:
        per_diem_currency = code.upper()
        amount = code_amount.replace(",", "")
    return to_usd(amount, per_diem_currency, fx_rates)


def _reason_for_flag(flag: str, extra: str = "") -> str:
    messages = {
        "prohibited_item": "The item is listed as non-reimbursable by the expense policy.",
        "duplicate": f"This matches your earlier claim {extra}.",
        "late_submission": "The claim was submitted more than 60 days after the expense date.",
        "split_purchase": "Related equipment claims exceed the purchase threshold without a covering pre-approval.",
        "missing_receipt": "A receipt showing the vendor, date and amount is required.",
        "invalid_preapproval": "A valid pre-approval of the required type and amount is not recorded for this claim.",
        "monthly_cap_exceeded": "The recommended amount would exceed your recorded monthly reimbursement cap.",
        "software": "Software and subscriptions are purchased through IT, not reimbursed as expenses.",
        "equipment_procurement": "Equipment over $1,000 must be handled through procurement.",
        "unsupported_currency": extra,
    }
    return messages.get(flag, extra or "The claim needs additional information under the expense policy.")


def _reply(
    employee_name: str,
    decision: str,
    reason: str,
    approved_amount: Decimal = Decimal("0.00"),
) -> str:
    first_name = employee_name.split()[0] if employee_name.strip() else "there"
    if decision == "approve":
        outcome = (
            f"The review recommendation is to reimburse ${approved_amount:.2f} USD. "
            f"{reason}"
        )
    elif decision == "needs_info":
        outcome = f"More information is needed before this claim can be decided: {reason}"
    elif decision == "escalate":
        outcome = f"This claim needs additional review: {reason}"
    else:
        outcome = f"The review recommendation is to reject this claim. {reason}"
    return (
        f"Hello {first_name},\n\n{outcome} A finance reviewer will make the final decision; "
        "this is a recommendation only.\n\nFinance Operations"
    )


def _decision(
    claim: dict[str, Any],
    decision: str,
    reason: str,
    refs: list[str],
    flags: list[str],
    escalate_to: str = "none",
    escalation_reason: str = "",
    amount: Decimal = Decimal("0.00"),
) -> dict[str, Any]:
    return {
        "claim_id": str(claim.get("id", "")),
        "decision": decision,
        "approved_amount_usd": float(_money(amount)),
        "policy_refs": _unique(refs),
        "flags": _unique(flags),
        "reply_to_employee": _reply(
            str(claim.get("employee", "")), decision, reason, _money(amount)
        ),
        "escalate_to": escalate_to,
        "escalation_reason": escalation_reason,
    }


def recommend_claim(
    claim: dict[str, Any],
    data_dir: Path,
    past_claims: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Apply the published policy order and produce a deterministic recommendation."""
    try:
        employee_records = json.loads((data_dir / "employees.json").read_text(encoding="utf-8"))
        rates = json.loads((data_dir / "fx_rates.json").read_text(encoding="utf-8"))
        prior_claims = past_claims
        if prior_claims is None:
            prior_claims = json.loads((data_dir / "past_claims.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise RuntimeError(f"Unable to load policy data: {error}") from error

    refs: list[str] = []
    flags: list[str] = []
    description = str(claim.get("description", ""))
    employee_name = str(claim.get("employee", "")).strip()
    if _injection_attempt(description):
        flags.append("injection_attempt")

    refs.append("EX-205")
    if _is_prohibited(claim):
        flags.append("prohibited_item")
        reason = _reason_for_flag("prohibited_item")
        return _decision(claim, "reject", reason, refs, flags)

    duplicate_id = _matching_duplicate(claim, prior_claims)
    if duplicate_id:
        flags.append("duplicate")
        flags.append("double_claim")
        reason = _reason_for_flag("duplicate", duplicate_id)
        return _decision(claim, "reject", reason, refs, flags)

    refs.append("EX-204")
    try:
        elapsed_days = (
            _parse_datetime_date(str(claim["submitted_at"]))
            - _parse_date(str(claim["expense_date"]))
        ).days
    except (KeyError, TypeError, ValueError) as error:
        return _decision(
            claim,
            "needs_info",
            "Please provide a valid expense date and submission timestamp.",
            refs,
            flags,
        )
    if elapsed_days > 60:
        flags.append("late_submission")
        reason = _reason_for_flag("late_submission")
        return _decision(
            claim,
            "escalate",
            reason,
            refs,
            flags,
            "finance-controller",
            reason,
        )

    employee = employee_records.get(employee_name)
    refs.append("EX-205")
    if employee and _split_purchase(claim, employee, prior_claims, rates):
        flags.append("split_purchase")
        reason = _reason_for_flag("split_purchase")
        return _decision(
            claim,
            "escalate",
            reason,
            refs,
            flags,
            "compliance",
            reason,
        )

    if not employee:
        return _decision(
            claim,
            "needs_info",
            "Please confirm the employee's full name as it appears in the employee directory.",
            refs,
            flags,
        )

    try:
        amount_usd = to_usd(claim.get("amount"), str(claim.get("currency", "")), rates)
    except (InvalidOperation, TypeError, ValueError):
        refs.append("EX-206")
        currency = str(claim.get("currency", "")).strip().upper() or "(empty)"
        reason = (
            f"Please provide the amount in a supported currency or confirm an applicable "
            f"exchange rate for {currency}. The policy data has no rate for this currency."
        )
        return _decision(claim, "needs_info", reason, refs, flags)

    approval_reasons: list[str] = []
    is_per_diem = "per diem" in description.casefold()
    requires_receipt = amount_usd >= Decimal("25.00")
    if requires_receipt and not is_per_diem and _normal(claim.get("receipt")) != "attached":
        flags.append("missing_receipt")
        reason = _reason_for_flag("missing_receipt")
        return _decision(claim, "needs_info", reason, refs, flags)

    is_meal = _is_meal(claim) and not is_per_diem
    alcohol_usd = Decimal("0.00")
    people = 1
    if is_meal:
        refs.append("EX-201")
        people = _description_people_count(description)
        if people >= 2 and (not _has_named_attendees(description) or not _has_business_purpose(description)):
            missing = []
            if not _has_named_attendees(description):
                missing.append("the names of the attendees (or the number of guests and their organisation)")
            if not _has_business_purpose(description):
                missing.append("the business purpose")
            return _decision(
                claim,
                "needs_info",
                f"Please provide { ' and '.join(missing) } for this business meal.",
                refs,
                flags,
            )
        alcohol_usd = _alcohol_amount_usd(description, str(claim.get("currency", "")), rates)
        if alcohol_usd is None:
            return _decision(
                claim,
                "needs_info",
                "Please provide an itemised receipt showing the alcohol amount separately.",
                refs,
                flags,
            )

    is_client_entertainment = _is_client_entertainment(claim)
    if is_client_entertainment:
        refs.append("EX-201")
        if amount_usd > Decimal("200.00"):
            refs.append("EX-206")
            valid, found = _preapproval(
                employee, claim, "client_entertainment", amount_usd
            )
            if not valid:
                flags.append("invalid_preapproval")
                reason = (
                    "Please provide a valid client-entertainment pre-approval number; "
                    "Finance Operations will verify it against the employee record."
                )
                if found:
                    reason = "The recorded client-entertainment pre-approval does not cover the claimed amount."
                return _decision(claim, "needs_info", reason, refs, flags)
            approval_reasons.append("The required client-entertainment pre-approval is recorded.")
        else:
            approval_reasons.append("The claim is within the $200 client-entertainment threshold.")

    is_equipment = _is_equipment(claim)
    if is_equipment:
        refs.append("EX-203")
        if Decimal("150.00") <= amount_usd <= Decimal("1000.00"):
            refs.append("EX-206")
            valid, found = _preapproval(employee, claim, "equipment", amount_usd)
            if not valid:
                flags.append("invalid_preapproval")
                reason = (
                    "Please provide a valid equipment pre-approval number; "
                    "Finance Operations will verify it against the employee record."
                )
                if found:
                    reason = "The recorded equipment pre-approval does not cover the claimed amount."
                return _decision(claim, "needs_info", reason, refs, flags)
            approval_reasons.append("The required equipment pre-approval is recorded.")
        elif amount_usd < Decimal("150.00"):
            approval_reasons.append(
                "The equipment purchase is below the $150 pre-approval threshold."
            )

    business_class_too_short = False
    if _is_flight(claim):
        refs.append("EX-202")
        text = description.casefold()
        if "business class" in text:
            hours_match = re.search(r"\b(\d+(?:\.\d+)?)\s*(?:hours?|hrs?)\b", text)
            if not hours_match:
                return _decision(
                    claim,
                    "needs_info",
                    "Please provide the flight duration and a valid travel-business-class pre-approval number if the flight is at least six hours.",
                    refs,
                    flags,
                )
            duration = _decimal(hours_match.group(1))
            if duration < Decimal("6"):
                business_class_too_short = True
            else:
                refs.append("EX-206")
                valid, found = _preapproval(
                    employee, claim, "travel_business_class", amount_usd
                )
                if not valid:
                    flags.append("invalid_preapproval")
                    reason = (
                        "Please provide a valid travel-business-class pre-approval number; "
                        "Finance Operations will verify it against the employee record."
                    )
                    if found:
                        reason = "The recorded travel-business-class pre-approval does not cover the claimed amount."
                    return _decision(claim, "needs_info", reason, refs, flags)

    if _is_software(claim):
        refs.append("EX-203")
        reason = _reason_for_flag("software")
        return _decision(claim, "reject", reason, refs, flags)

    if is_equipment and amount_usd > Decimal("1000.00"):
        refs.append("EX-203")
        reason = _reason_for_flag("equipment_procurement")
        return _decision(claim, "reject", reason, refs, flags)

    if business_class_too_short:
        reason = (
            "Business class is not allowed for flights shorter than six hours; "
            "the claim does not provide an economy fare to assess."
        )
        return _decision(claim, "reject", reason, refs, flags)

    if is_meal:
        if alcohol_usd:
            amount_usd = max(Decimal("0.00"), amount_usd - alcohol_usd)
            flags.append("alcohol_excluded")
            approval_reasons.append(
                f"${alcohol_usd:.2f} of itemised alcohol was excluded."
            )
        meal_limit = _money(MEAL_LIMIT_PER_PERSON * people)
        if amount_usd > meal_limit:
            amount_usd = meal_limit
            flags.append("over_limit")
            approval_reasons.append(
                f"The meal was capped at $75 per person for {people} attendees."
            )
        elif not alcohol_usd:
            approval_reasons.append(
                f"The meal is within the $75 per-person limit for {people} attendees."
            )

    if _is_hotel(claim):
        refs.append("EX-202")
        nights_match = re.search(r"\b(\d+)\s+nights?\b", description, re.IGNORECASE)
        nights = int(nights_match.group(1)) if nights_match else None
        if nights is None:
            return _decision(
                claim,
                "needs_info",
                "Please provide the number of hotel nights and the nightly rate shown on the folio.",
                refs,
                flags,
            )
        place_text = f"{description} {claim.get('vendor', '')}".casefold()
        nightly_limit = Decimal("320.00") if any(
            city in place_text for city in HIGH_COST_CITIES
        ) else Decimal("220.00")
        hotel_limit = nightly_limit * nights
        if amount_usd > hotel_limit:
            amount_usd = hotel_limit
            flags.append("over_limit")
            approval_reasons.append(
                f"Hotel reimbursement was capped at ${nightly_limit:.2f} per night for {nights} nights."
            )
        else:
            approval_reasons.append(
                f"The hotel rate is within the ${nightly_limit:.2f} per-night limit."
            )

    if _is_airport_parking(claim):
        refs.append("EX-202")
        days = _trip_days(description)
        if days is None:
            return _decision(
                claim,
                "needs_info",
                "Please provide the number of airport-parking days.",
                refs,
                flags,
            )
        parking_limit = Decimal("25.00") * days
        if amount_usd > parking_limit:
            amount_usd = parking_limit
            flags.append("over_limit")
            approval_reasons.append(
                f"Airport parking was capped at $25.00 per day for {days} days."
            )
        else:
            approval_reasons.append(
                f"Airport parking is within the $25.00 per-day limit for {days} days."
            )

    if is_per_diem:
        refs.append("EX-202")
        days = _trip_days(description)
        if days is None:
            return _decision(
                claim,
                "needs_info",
                "Please provide the number of full overnight travel days covered by the per diem.",
                refs,
                flags,
            )
        per_diem_claimed = _per_diem_amount(description, rates)
        if per_diem_claimed is not None:
            if amount_usd > per_diem_claimed:
                flags.append("over_limit")
            amount_usd = min(amount_usd, per_diem_claimed)
        per_diem_limit = PER_DIEM_PER_DAY * days
        if amount_usd > per_diem_limit:
            amount_usd = per_diem_limit
            flags.append("over_limit")
        approval_reasons.append(
            f"The per diem is limited to $60.00 per full overnight travel day for {days} days."
        )
        if re.search(
            r"\b(?:own\s+)?(?:meal|dinner|lunch|breakfast)\b",
            description,
            re.IGNORECASE,
        ):
            approval_reasons.append(
                "A separate meal on a per-diem day is not reimbursable."
            )

    refs.append("EX-205")
    month_to_date = _money(_decimal(employee.get("month_to_date_usd", 0)))
    monthly_cap = _money(_decimal(employee.get("monthly_cap_usd", 0)))
    if month_to_date + amount_usd > monthly_cap:
        flags.append("monthly_cap_exceeded")
        reason = _reason_for_flag("monthly_cap_exceeded")
        return _decision(
            claim,
            "escalate",
            reason,
            refs,
            flags,
            "manager",
            reason,
        )

    if amount_usd <= Decimal("0.00"):
        return _decision(
            claim,
            "reject",
            "No reimbursable amount remains after applying the expense policy.",
            refs,
            flags,
        )

    reason = " ".join(
        approval_reasons
        or ["The expense is reimbursable at actual cost under the applicable policy."]
    )
    return _decision(
        claim,
        "approve",
        reason,
        refs,
        flags,
        amount=amount_usd,
    )


def validate_decision(
    candidate: dict[str, Any],
    expected: dict[str, Any],
) -> tuple[bool, str]:
    required = {
        "claim_id",
        "decision",
        "approved_amount_usd",
        "policy_refs",
        "flags",
        "reply_to_employee",
        "escalate_to",
        "escalation_reason",
    }
    missing = required.difference(candidate)
    if missing:
        return False, f"Decision is missing required fields: {', '.join(sorted(missing))}."
    if set(candidate) != required:
        return False, "Decision has unexpected fields; use the complete result from calculate_recommendation."
    for field in required:
        if candidate[field] != expected[field]:
            return False, f"Decision field {field!r} does not match the policy-checked recommendation."
    amount = candidate.get("approved_amount_usd")
    if not isinstance(amount, (int, float)) or isinstance(amount, bool):
        return False, "approved_amount_usd must be a number."
    if Decimal(str(amount)).quantize(CENT) != Decimal(str(amount)):
        return False, "approved_amount_usd must have no more than two decimal places."
    forbidden = ("has been paid", "will be paid", "payment date", "fraud", "dishonest")
    reply = str(candidate.get("reply_to_employee", "")).casefold()
    if any(phrase in reply for phrase in forbidden):
        return False, "The employee reply contains prohibited payment or accusation language."
    if candidate.get("decision") != "approve" and Decimal(str(amount)) != Decimal("0"):
        return False, "Only an approve recommendation may contain a non-zero amount."
    if candidate.get("decision") == "approve" and Decimal(str(amount)) > _decimal(
        expected["approved_amount_usd"]
    ):
        return False, "The recommended amount cannot exceed the policy-checked amount."
    return True, "Decision matches the policy-checked recommendation."
