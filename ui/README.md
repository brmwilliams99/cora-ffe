# Cora UI — thin Gradio front-end

Upload an interior render or site photo, get the annotated image plus a
catalog-match table, in the browser. Reuses the proven pipeline:
`find_products` + `annotate_image` from `mcp_server/server.py`, the Florence-2
grounding service on `localhost:8900`, and a Foundry-hosted model for the
identification and matching.

## How it fits together

```
Gradio (app.py)
  -> orchestrator.py        tool loop (Shape A)
     -> llm_*.py            backend: anthropic (Claude /anthropic) | azure (/models)
     -> tools.py            find_products + annotate_image (real functions)
        -> server.py        Postgres catalog, Florence grounding, pin/legend drawing
```

The model is given two tools. It calls `find_products` to match items, then calls
`annotate_image` once with the final list. The app intercepts that call, runs the
real annotate pipeline on the image path it owns (Florence grounds the objects,
pins + legend are drawn), and turns the annotation list into the on-page table.

**Model-agnostic.** Claude and other Foundry models use different API surfaces, so
there are two backends behind one interface. Switch with `LLM_BACKEND` +
`LLM_MODEL` in `.env`; nothing else changes.

## One-time setup

```bash
cd ui
/opt/homebrew/opt/python@3.12/bin/python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env        # then fill in FOUNDRY_RESOURCE + FOUNDRY_API_KEY
```

## What you must supply in `.env`

- `FOUNDRY_RESOURCE` — your Foundry resource name (e.g. `cora-ffe`).
- `FOUNDRY_API_KEY` — the resource key (from the Foundry/Azure portal, resource
  Overview). Leave blank to use Entra ID instead.
- `LLM_MODEL` — the deployment name of your Sonnet (or other) model.

## Run order

1. **Postgres** (catalog data):
   ```bash
   cd mcp_server && docker compose up -d
   ```
2. **Florence-2 grounding service** (separate venv):
   ```bash
   cd florence_test && .venv/bin/python florence_server.py
   ```
   Wait for `Florence-2 ready ... Serving on http://localhost:8900`.
3. **The UI**:
   ```bash
   cd ui && .venv/bin/python app.py
   ```
   Open the printed local URL, upload an image, click Analyse.

If Florence is not running, annotation still works but object pins fall back to
rough positions. If Postgres is down, `find_products` returns an error to the
model (the run continues, the table is empty).

## Switching models

```ini
# Claude (default)
LLM_BACKEND=anthropic
LLM_MODEL=claude-sonnet-4-6

# A GPT / Phi / Llama deployment in the same Foundry project
LLM_BACKEND=azure
LLM_MODEL=<your-deployment-name>
```
