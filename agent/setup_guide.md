# Agent setup guide — AI Toolkit

Step-by-step from "empty VS Code workspace" to "Cora agent answering questions with MCP tools wired in". Follow in order.

## 0. Prerequisites

- VS Code with the **AI Toolkit** extension installed (publisher: Microsoft)
- Docker Desktop running
- Azure account signed in to AI Toolkit (uses your Foundry credentials)
- Postgres MCP server running locally:
  ```bash
  cd mcp_server && docker compose up -d
  python -m venv .venv && source .venv/bin/activate
  pip install -r requirements.txt
  python load_data.py
  ```

## 1. Pick the model

Goal: do the playground comparison before committing.

1. Open the AI Toolkit panel (left sidebar — robot icon).
2. Expand **Catalog → Models**.
3. Find **GPT-4.1 mini** (Microsoft Foundry-hosted). Deploy it to your Foundry project.
4. Find **Claude Sonnet 4.6** (Anthropic, available via Foundry as a third-party model) and deploy that too.
5. Open **Tools → Playground**, switch to **Compare two models** mode.
6. Load GPT-4.1 mini on the left, Claude Sonnet 4.6 on the right.
7. Drop in a real architectural render (or one of the renders from `data/residential/renders/` once you've generated them).
8. Run the 5 prompts from [`model_comparison_prompts.md`](model_comparison_prompts.md) one at a time.
9. Score each prompt — fewer hallucinations + more usable detail = winner.
10. Note the winner. That model goes into the agent builder.

## 2. Build the agent

1. Open **Tools → Agent Builder**.
2. Click **New Agent**. Name it `cora-ffe`.
3. Set the model — pick the playground winner from step 1.
4. Open [`system_prompt.md`](system_prompt.md), copy everything *after* the `---` separator, paste into the "System prompt" field of the agent builder.
5. Save.

## 3. Wire the MCP server

The MCP config file lives at `.vscode/mcp.json` in this workspace. The AI Toolkit auto-discovers it.

1. Confirm the file exists: `.vscode/mcp.json` should already be in your workspace from task #3.
2. In the Agent Builder, scroll to the **Tools** section.
3. Click **Add tools → MCP server**.
4. Select `cora-ffe` from the list of discovered servers.
5. The 8 tools (`find_products`, `lookup_ffe_items`, etc.) should appear. Tick all of them.
6. Save.

If the MCP server doesn't show up:
- Confirm `docker compose ps` shows postgres healthy
- Confirm `python mcp_server/server.py` runs without errors when called directly
- Reload VS Code window

## 4. Smoke test

Open the agent in the builder's chat pane. Run a few prompts from [`test_prompts.md`](test_prompts.md):

- Start with a no-tools prompt: *"Who are you and what do you help with?"* — checks the system prompt is loaded.
- Then a project overview: *"Tell me about Cromwell House."* — checks `get_project_overview` is wired.
- Then a search: *"Do we have any brushed-brass tapware?"* — checks `find_products`.
- Then a multimodal: drop in a render and ask *"What FF&E would you spec for this room?"*.

Each should return a coherent answer with visible tool calls in the trace pane. If a tool call hangs or errors, check the server logs (`python mcp_server/server.py` running in a terminal).

## 5. Iterate on the system prompt

After the smoke test, the agent will probably have a few rough edges:
- Too verbose / too terse — adjust the Voice section
- Wrong project_id selected — adjust the Projects section
- Hallucinated prices — strengthen the "do not fabricate" instruction
- Wrong cost basis (e.g. confused materials vs installed) — strengthen the Cost basis section

Edit `system_prompt.md` directly, re-paste into agent builder, save. Re-run the failing prompts.

## 6. Hand-off to task #5 (evaluation)

Once the smoke test passes, you're ready for task #5: run the evaluation set in `test_prompts.md` through the AI Toolkit evaluation tab. That's the formal validation pass before exporting code in task #6.
