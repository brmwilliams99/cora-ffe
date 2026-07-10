# MCP configuration map — which file does what

There are two MCP config files and one agent-definition location. They are read by *different systems*. Confusing them caused a long debugging session on 26 June 2026 — this doc prevents a repeat.

## The canonical server name is `cora-ffe`

Used everywhere: the Foundry project, the agent, the data prefixes, both config files, and the agent's saved tool references (`serverName: cora-ffe`, `toolUseName: g-cora-ffe-*`). Do not rename it.

## The three locations

| File | Read by | Role | Path style |
|---|---|---|---|
| `~/.aitk/mcp.json` | **Foundry Toolkit** (AI Toolkit extension) | **The config that matters.** This is what the `cora-ffe` agent connects to. | Absolute paths (it's a user-global file, `${workspaceFolder}` does not resolve here) |
| `<project>/.vscode/mcp.json` | VS Code's built-in native MCP | Secondary. Independent of the Foundry Toolkit. Kept consistent for tidiness but the agent does not use it. | `${workspaceFolder}` |
| `~/.aitk/prompts/d7525e90-…/N.yml` | Foundry Toolkit | The agent definition itself — system prompt + saved tool list. Each save creates a new version (v1, v2, …). | — |

## Key gotchas learned

1. **The Foundry Toolkit only reads `~/.aitk/mcp.json`.** Editing `.vscode/mcp.json` has no effect on the agent. If the toolkit shows "Server cora-ffe not found in config," the fix is in `~/.aitk/mcp.json`, not the workspace file.

2. **The agent stores its own tool list.** Adding a tool to `server.py` exposes it on the server, but the agent will not see it until you re-add/refresh tools in the Agent Builder and save a new version. This is why `annotate_image` (the 9th tool) was missing even though the server registered it.

3. **`~/.aitk/mcp.json` is user-global, not per-project.** If other AI Toolkit projects exist, their servers live in the same file. Don't blow away the whole file — edit the `cora-ffe` entry.

4. **Absolute paths required in `~/.aitk/mcp.json`.** The project path contains a space ("Masters AI"), so the Command (stdio) UI entry field mis-parses it. Editing the JSON file directly (with the full absolute path as a single JSON string) avoids the problem.

## Current correct contents

`~/.aitk/mcp.json` (the one that matters):

```json
{
  "servers": {
    "cora-ffe": {
      "type": "stdio",
      "command": "/path/to/your/checkout/mcp_server/.venv/bin/python",
      "args": [
        "/path/to/your/checkout/mcp_server/server.py"
      ],
      "env": {
        "CORA_DB_URL": "postgresql://cora:cora_dev@localhost:5432/cora"
      }
    }
  }
}
```

`.vscode/mcp.json` is the same definition but uses `${workspaceFolder}` and is only read by VS Code native MCP.

## Recovery checklist when tools go missing or stale

1. Confirm Postgres is up: `cd mcp_server && docker compose ps` (should say healthy).
2. Confirm the server lists 9 tools: `.venv/bin/python -c "import asyncio, server; print([t.name for t in asyncio.run(server.mcp.list_tools())])"`
3. Confirm `~/.aitk/mcp.json` has the `cora-ffe` entry with absolute paths.
4. Reload the VS Code window so the toolkit re-reads the config.
5. In `Local Resources → Tools`, confirm `cora-ffe` is started with 9 tools.
6. In the Agent Builder, re-add/refresh tools so all 9 (including `annotate_image`) are ticked, then Save (creates a new version).
