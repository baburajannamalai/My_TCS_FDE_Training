# Evidence capture checklist

The live app writes tool-call events to `logs/tool_audit.jsonl` and renders them in the **Review and
follow up** tab.

1. Start the app and review one sample claim. Save a screenshot of the recommendation and the
   expanded **Agent tool-call trace**.
2. Ask a follow-up question and save a screenshot of the response.
3. Stop Streamlit completely, start it again, select the same claim, and ask a second follow-up.
   Save a screenshot showing the restored conversation and new response.
4. Copy the claim's relevant tool-call entries from `logs/tool_audit.jsonl` into this folder or
   include the downloaded audit log. Remove any API credentials before sharing evidence.

No live model run was performed while developing the app, so there are no fabricated screenshots
or session transcripts in this folder.
