# Expense Claim Reviewer

A Python and Streamlit application for intake, policy review recommendations, and persistent
follow-up conversations. The assistant does not make the final decision, pay claims, or contact
employees.

## Requirements

- Python 3.10 or later
- An Anthropic API key
- Windows PowerShell, macOS, or Linux

The Python Agent SDK bundles the Claude Code executable for supported platform wheels, including
the x64 Windows wheel. If the SDK reports that its executable is unavailable (for example, when a
source distribution is used), install Claude Code natively. On Windows PowerShell:

```powershell
irm https://claude.ai/install.ps1 | iex
```

Open a new terminal after a native install. You can verify it with `claude --version`.

## Install and run

From this directory, in PowerShell:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Edit `.env` and set `ANTHROPIC_API_KEY`. `CLAUDE_MODEL` defaults in `.env.example` to
`claude-sonnet-4-5`; change it if that model is not enabled for your account. Do not commit `.env`.
Then start the UI:

```powershell
streamlit run app.py
```

Run the deterministic policy tests without making model calls:

```powershell
python -m unittest discover -s tests -v
```

### Invalid API key

If review reports that Anthropic rejected the API key, set a valid key in this folder's `.env`:

```text
ANTHROPIC_API_KEY=your-active-key
```

Do not share or commit the key. A process-level `ANTHROPIC_API_KEY` takes precedence over `.env`;
if it is stale, stop Streamlit, remove it in PowerShell with
`Remove-Item Env:ANTHROPIC_API_KEY -ErrorAction SilentlyContinue`, then start Streamlit again.
The app catches SDK authentication failures and shows this remediation instead of a traceback.

### LangSmith tracing

Set `LANGSMITH_TRACING=true` and provide `LANGSMITH_API_KEY` in `.env`. Set
`LANGSMITH_ENDPOINT` if your workspace uses a non-default region. If `LANGSMITH_AGENT_ID` and
`LANGSMITH_AGENT_ENVIRONMENT` are configured, LangSmith routes traces to that agent and environment.

The app records one top-level trace per review and a child LLM span for each assistant turn emitted
by the Claude Agent SDK. For privacy, spans include only model/turn identifiers, content block and
tool names, token counts, stop reason, response length/presence, run status, and cost. Claim IDs,
prompts, response text, session IDs, tool inputs/outputs, and credentials are excluded. Review
failures are recorded without their exception text. The Python SDK integration is documented in the
[LangSmith reference](https://reference.langchain.com/python/langsmith/observability/sdk/run_helpers/traceable).

The first launch copies the ten claims in `data/claims.json` into `inbox/` if they are not already
there. The **Review and follow up** tab handles a single claim. The **Sample batch** tab reviews all
remaining sample claims; confirm the cost notice before starting. Each agent call is limited to 20
turns and a $0.35 client-side spend estimate. The estimate can exceed its limit slightly, as noted
by the SDK.

## Architecture

```text
Streamlit UI
  ├─ saves one JSON file per claim in inbox/
  ├─ starts Claude Agent SDK with a bounded tool allow-list
  │    ├─ in-process MCP: policy articles, employee lookup, prior claims,
  │    │  deterministic calculation, validated decision save
  │    └─ external stdio MCP process: reads a claim from inbox/
  ├─ saves validated recommendations in outbox/ and results/
  └─ persists the SDK session id and UI conversation under state/
```

The model chooses and sequences MCP calls; it is not given the entire policy as a prompt. It must
read the claim through the separate stdio MCP server, consult policy and finance-data tools, call
the calculation tool, and save the exact result. Pre/post tool hooks write `logs/tool_audit.jsonl`;
the pre-tool hook blocks saves that skip required lookups or differ from the code-checked result.
Only the named MCP tools are enabled (`tools=[]`, `allowed_tools=[...]`, strict MCP configuration,
and no inherited setting sources). No shell or general filesystem tools are available to the model.

Amounts use `Decimal` and the fixed rates in `data/fx_rates.json`. `expense_claims/policy.py`
applies the check order in `data/expense_policy.md`; the model cannot override its result. Saved
decisions contain the seven required fields plus `escalation_reason`, which keeps the target enum
separate from its required explanation.

## Data and generated files

- `inbox/`: one persistent JSON file per claim.
- `outbox/`: the latest validated decision for each reviewed claim.
- `results/`: deliverable decision JSON files. Use **Sample batch** to produce one for each of the
  ten supplied claims.
- `state/sessions/`: claim-to-agent-session mapping and the UI follow-up transcript. The SDK
  persists its own conversation so the saved session can be resumed after a restart.
- `logs/tool_audit.jsonl`: tool names, arguments, timestamps, and completion records. The review
  screen displays and can download this trace.

Runtime claims, sessions, and logs are ignored by git. `results/` is intentionally not ignored so
the generated sample outputs can be submitted.

## Policy interpretation and limits

- The assistant follows the documented first-settling-check-wins order. It recommends zero dollars
  for `reject`, `needs_info`, and `escalate`.
- A business-class flight shorter than six hours is rejected when no economy fare is supplied;
  the policy requires economy travel but does not specify how to derive its fare from a business
  class receipt.
- Meal attendees, item descriptions, lodging nights, parking days, and per-diem breakdowns are
  extracted from free text with conservative patterns. Missing or ambiguous details lead to
  `needs_info` where the policy requires the detail; a human reviewer should verify classifications.
- Follow-up conversations are resumed per claim. New statements in chat do not change the stored
  claim, receipt status, or pre-approval record; update the claim through a controlled intake process
  before requesting a fresh policy review.
- An approval is always a recommendation. A finance reviewer makes the final decision and handles
  payment.

## Evidence

The application creates the tool-call trace automatically. See `evidence/README.md` for a short
restart-and-follow-up capture checklist. Evidence must be captured from a configured live run; this
repository does not fabricate model transcripts or screenshots.
