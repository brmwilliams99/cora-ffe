# cora-ffe MCP server

MCP server backing the cora-ffe agent. Exposes 8 tools that query a Postgres database populated with the project's FF&E + product + supplier + compliance data.

## Quick start

```bash
cd mcp_server

# 1. Start Postgres (creates DB, runs init.sql automatically)
docker compose up -d

# Wait until healthy
docker compose ps

# 2. Install Python deps in a venv
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 3. Load all CSV/YAML data into Postgres
python load_data.py

# 4. Run the MCP server in stdio mode (for AI Toolkit)
python server.py
```

To reset and reload:

```bash
docker compose down -v   # wipes the volume
docker compose up -d
python load_data.py
```

## Available tools

| Tool | What it does | Typical question |
|---|---|---|
| `find_products` | Search the approved catalog | "Do we have a brushed-brass kitchen mixer?" |
| `lookup_ffe_items` | Filter FF&E rows by project / room / unit / category | "Show me all bathroom items in 2B units" |
| `get_project_overview` | Project metadata + headline totals | "Tell me about Cromwell House" |
| `get_cost_breakdown` | Sum costs grouped by category / room / supplier / unit_type, optionally with labour multiplier | "Where's the budget going in the kitchen?" |
| `get_carbon_total` | Sum embodied carbon vs per-m² target | "Are we under our carbon target?" |
| `find_alternatives` | Substitute products with cost / carbon / lead-time constraints | "Find a lower-carbon alternative tile under $120/m²" |
| `get_procurement_status` | Long-lead items flagged for ordering | "What should we order this week?" |
| `check_compliance` | Evaluate FF&E against NCC / AS / WELS rules | "Any compliance issues in this project?" |

## Connecting from AI Toolkit (VS Code)

Add to `.vscode/mcp.json` in the workspace root:

```json
{
  "servers": {
    "cora-ffe": {
      "type": "stdio",
      "command": "python",
      "args": ["${workspaceFolder}/mcp_server/server.py"],
      "env": {
        "CORA_DB_URL": "postgresql://cora:cora_dev@localhost:5432/cora"
      }
    }
  }
}
```

The agent in AI Toolkit will pick this up automatically and list the 8 tools.

## Schema

See [../docs/data_schema.md](../docs/data_schema.md). Tables:

- `suppliers` — 18 firm-approved trade suppliers
- `products` — 51 approved products with cost, carbon, compliance attributes
- `projects` — 4 synthetic projects (residential, hospitality, commercial, healthcare)
- `ffe_schedule` — 251 FF&E line items across the 4 projects
- `compliance_rules` — 15 Aus rules (NCC + AS + WELS)

Plus the view `v_ffe_enriched` that joins FF&E rows to their products and suppliers — the agent's primary read surface.

## Project IDs

| ID | Project | Type |
|---|---|---|
| `RES-CRO-2026` | Cromwell House | Residential apartment (30 units) |
| `HOS-EOR-2026` | Ember & Oak | Hospitality (60-seat restaurant + bar) |
| `COM-CRL-2026` | Cremorne Lane | Commercial (creative agency workplace) |
| `HCL-CFP-2026` | Carlton North Family Practice | Healthcare (GP clinic) |

## Compliance evaluation notes

The `check_compliance` tool handles three rule shapes:

1. **Attribute checks** — e.g. `slip_rating >= P3` on the products table
2. **Text pattern checks** — e.g. `ncc_notes contains "WELS 4-star"`. Checked against both the FF&E row's `notes` *and* the product's `ncc_notes` so either source can satisfy the rule.
3. **Cross-row aggregation** — e.g. "every Bath room must have an exhaust fan row". The tool finds every (unit_type, room) tuple that triggers the rule, then checks whether at least one matching row exists.

Adding a new rule means appending YAML to `../compliance/aus_rules_sample.yaml` and reloading the data — no Python or SQL change.

## Production notes (for task #7 — Azure deploy)

This is the dev setup. For Azure deployment:

- Swap local Postgres for Azure Database for PostgreSQL Flexible Server
- `CORA_DB_URL` already pulled from env — set in Azure Container App config
- Add psycopg connection pool (`psycopg_pool.ConnectionPool`) — current code opens a fresh connection per query
- Wrap each tool's body in a try/except with structured logging for Foundry observability
- Add row-level security if going multi-tenant (per-firm isolation)
