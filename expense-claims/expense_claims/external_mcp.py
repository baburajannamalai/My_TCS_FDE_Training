from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP


server = FastMCP("claim-inbox")
_root = Path.cwd()
_claim_id_pattern = re.compile(r"^CLM-[A-Za-z0-9-]{1,48}$")


@server.tool()
def read_claim(claim_id: str) -> str:
    """Read one claim JSON document from the local inbox by its claim id."""
    if not isinstance(claim_id, str) or not _claim_id_pattern.fullmatch(claim_id):
        return "ERROR: Claim id has an invalid format. Use a claim id such as CLM-3001."
    claim_path = (_root / "inbox" / f"{claim_id}.json").resolve()
    inbox_path = (_root / "inbox").resolve()
    if inbox_path not in claim_path.parents:
        return "ERROR: The requested path is outside the claims inbox."
    if not claim_path.is_file():
        return f"ERROR: No claim with id {claim_id} exists in the inbox."
    try:
        with claim_path.open("r", encoding="utf-8") as file:
            claim: Any = json.load(file)
    except (OSError, json.JSONDecodeError) as error:
        return f"ERROR: Could not read claim {claim_id}: {error}"
    if not isinstance(claim, dict):
        return f"ERROR: Claim {claim_id} is not a JSON object."
    return json.dumps(claim, ensure_ascii=False, indent=2)


def main() -> None:
    global _root
    parser = argparse.ArgumentParser(description="Expense claim inbox MCP server")
    parser.add_argument("--root", required=True, help="Absolute path to the assessment folder")
    args = parser.parse_args()
    _root = Path(args.root).resolve()
    server.run(transport="stdio")


if __name__ == "__main__":
    main()
