from __future__ import annotations

import json
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4


CLAIM_ID_PATTERN = re.compile(r"^CLM-[A-Za-z0-9-]{1,48}$")


class ClaimStore:
    def __init__(self, project_root: Path) -> None:
        self.root = project_root.resolve()
        self.data_dir = self.root / "data"
        self.inbox_dir = self.root / "inbox"
        self.outbox_dir = self.root / "outbox"
        self.results_dir = self.root / "results"
        self.state_dir = self.root / "state"
        self.sessions_dir = self.state_dir / "sessions"
        self.audit_dir = self.root / "logs"
        for directory in (
            self.inbox_dir,
            self.outbox_dir,
            self.results_dir,
            self.sessions_dir,
            self.audit_dir,
        ):
            directory.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def read_json(path: Path) -> Any:
        with path.open("r", encoding="utf-8") as file:
            return json.load(file)

    @staticmethod
    def write_json(path: Path, payload: Any) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.stem}.",
            suffix=".tmp",
            delete=False,
        ) as file:
            temp_path = Path(file.name)
            json.dump(payload, file, ensure_ascii=False, indent=2)
            file.write("\n")
        temp_path.replace(path)

    def claim_path(self, claim_id: str) -> Path:
        if not CLAIM_ID_PATTERN.fullmatch(claim_id):
            raise ValueError("Claim id has an invalid format.")
        return self.inbox_dir / f"{claim_id}.json"

    def load_claim(self, claim_id: str) -> dict[str, Any]:
        path = self.claim_path(claim_id)
        if not path.is_file():
            raise FileNotFoundError(f"No claim with id {claim_id} was found in the inbox.")
        claim = self.read_json(path)
        if not isinstance(claim, dict):
            raise ValueError(f"Claim file {path.name} must contain a JSON object.")
        return claim

    def save_claim(self, claim: dict[str, Any], overwrite: bool = True) -> Path:
        claim_id = claim.get("id")
        if not isinstance(claim_id, str):
            raise ValueError("Claim is missing a string id.")
        path = self.claim_path(claim_id)
        if path.exists() and not overwrite:
            return path
        self.write_json(path, claim)
        return path

    def list_claims(self) -> list[dict[str, Any]]:
        claims = []
        for path in sorted(self.inbox_dir.glob("CLM-*.json")):
            claim = self.read_json(path)
            if isinstance(claim, dict):
                claims.append(claim)
        return claims

    def import_sample_claims(self) -> int:
        sample_path = self.data_dir / "claims.json"
        samples = self.read_json(sample_path)
        imported = 0
        for sample in samples:
            claim = dict(sample)
            claim.setdefault(
                "submitted_at",
                datetime.now(timezone.utc).isoformat(timespec="seconds"),
            )
            path = self.claim_path(str(claim.get("id", "")))
            if not path.exists():
                self.save_claim(claim, overwrite=False)
                imported += 1
        return imported

    def create_claim(self, fields: dict[str, Any]) -> dict[str, Any]:
        claim = {
            "id": f"CLM-{uuid4().hex[:12].upper()}",
            "employee": str(fields["employee"]).strip(),
            "submitted_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "expense_date": fields["expense_date"].isoformat(),
            "category": str(fields["category"]).strip(),
            "vendor": str(fields["vendor"]).strip(),
            "amount": round(float(fields["amount"]), 2),
            "currency": str(fields["currency"]).strip().upper(),
            "receipt": "attached" if fields["receipt"] else "missing",
            "pre_approval": (
                str(fields["pre_approval"]).strip() or None
            ),
            "description": str(fields["description"]).strip(),
        }
        self.save_claim(claim)
        return claim

    def save_decision(self, claim_id: str, decision: dict[str, Any]) -> None:
        if decision.get("claim_id") != claim_id:
            raise ValueError("Decision claim_id does not match the requested claim.")
        self.write_json(self.outbox_dir / f"{claim_id}.json", decision)
        self.write_json(self.results_dir / f"{claim_id}.json", decision)

    def load_decision(self, claim_id: str) -> dict[str, Any] | None:
        path = self.outbox_dir / f"{claim_id}.json"
        if not path.is_file():
            return None
        decision = self.read_json(path)
        return decision if isinstance(decision, dict) else None

    def session_path(self, claim_id: str) -> Path:
        if not CLAIM_ID_PATTERN.fullmatch(claim_id):
            raise ValueError("Claim id has an invalid format.")
        return self.sessions_dir / f"{claim_id}.json"

    def load_session_id(self, claim_id: str) -> str | None:
        path = self.session_path(claim_id)
        if not path.is_file():
            return None
        payload = self.read_json(path)
        session_id = payload.get("session_id") if isinstance(payload, dict) else None
        return session_id if isinstance(session_id, str) else None

    def save_session_id(self, claim_id: str, session_id: str) -> None:
        path = self.session_path(claim_id)
        payload = self.read_json(path) if path.is_file() else {}
        if not isinstance(payload, dict):
            payload = {}
        payload.update({"claim_id": claim_id, "session_id": session_id})
        self.write_json(path, payload)

    def load_chat_history(self, claim_id: str) -> list[dict[str, str]]:
        path = self.session_path(claim_id)
        if not path.is_file():
            return []
        payload = self.read_json(path)
        messages = payload.get("messages", []) if isinstance(payload, dict) else []
        if not isinstance(messages, list):
            return []
        return [
            message
            for message in messages
            if isinstance(message, dict)
            and message.get("role") in {"user", "assistant"}
            and isinstance(message.get("content"), str)
        ]

    def save_chat_history(
        self,
        claim_id: str,
        messages: list[dict[str, str]],
    ) -> None:
        self.write_json(
            self.session_path(claim_id),
            {
                "claim_id": claim_id,
                "session_id": self.load_session_id(claim_id),
                "messages": messages,
            },
        )
