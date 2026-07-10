# Cora: render-to-spec FF&E assistant

A multimodal assistant for Australian architecture and interior design firms.
Upload an interior render or site photo; Cora identifies the fixtures, fittings and
finishes, matches each to the firm's approved product catalogue (codes and
suppliers), and marks them on the image with numbered, editable pins and a legend.

It is a consulting capability demonstration, not a product. The differentiator is
the multimodal render-to-spec angle (image straight to a catalogue-matched
schedule), which the link-and-schedule FF&E tools do not do.

## How it works

A vision model (Claude Sonnet 4.6, hosted in Azure Foundry) identifies the items
and decides catalogue matches, calling the catalogue search as a tool. A visual
locator (Florence-2) places each pin. The app draws the pins and legend and builds
the on-page table; the pins are then editable in the browser.

## Repository layout

| Path | What it is |
|---|---|
| `ui/` | The Gradio web app: upload, orchestration of the tool loop, pin overlay. Imports the tools below. |
| `mcp_server/` | The catalogue/FF&E tools and the pin pipeline (`server.py`), plus the Postgres schema and data loader. |
| `florence_test/` | The Florence-2 grounding service (the locator). |
| `infra/` | Infrastructure as code (Bicep) for the Azure deployment. |
| `deploy/` | The original imperative deploy script and helpers. |
| `docs/` | Architecture, data schema, and the Azure deploy runbook. |
| `catalog/`, `data/`, `compliance/` | The synthetic demo data (products, suppliers, FF&E, rules). |

## Run it locally

1. Postgres: `cd mcp_server && docker compose up -d` then load data (see `mcp_server`).
2. Florence: `cd florence_test && .venv/bin/python florence_server.py`.
3. UI: `cd ui && .venv/bin/python app.py`, then open the printed local URL.

Each component has its own README with detail. Configuration (the Foundry model,
the database, the locator address) is read from `ui/.env`; see `ui/.env.example`.

## Deploy to Azure

The stack runs on Azure Container Apps (UI + locator), Postgres Flexible Server,
and the model in Foundry. The declarative path is `infra/` (Bicep, with a
`what-if` preview before apply); see `infra/README.md`. The runbook and cost
controls are in `docs/AZURE_DEPLOY.md`.

## Notes

- The catalogue data here is synthetic. In a real engagement it is replaced with
  the firm's own approved-product data.
- Secrets (`ui/.env`, `deploy/.secrets`) are gitignored and never committed.
