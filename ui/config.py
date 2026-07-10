"""Configuration for the Gradio UI, loaded from environment / .env.

Switch models by editing .env: set LLM_BACKEND (anthropic | azure) and LLM_MODEL
to the deployment name in your Foundry project. Nothing below the backend layer
changes.
"""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
UI_DIR = Path(__file__).resolve().parent

# ui/.env takes precedence; fall back to a project-root .env if present.
load_dotenv(UI_DIR / ".env")
load_dotenv(PROJECT_ROOT / ".env")

# The Foundry *deployment name* of the model (not necessarily the model id).
MODEL = os.environ.get("LLM_MODEL", "claude-sonnet-4-6").strip()

# Which backend drives the pipeline. By default it FOLLOWS the model, so
# switching LLM_MODEL is a single, safe change:
#   Claude models      -> anthropic backend (Foundry /anthropic Messages API)
#   any other model    -> azure backend     (Foundry /models inference API)
# Set LLM_BACKEND explicitly (anthropic | azure) only to override the auto choice,
# e.g. for an unusually named deployment.
_backend = os.environ.get("LLM_BACKEND", "auto").strip().lower()
if _backend in ("", "auto"):
    BACKEND = "anthropic" if MODEL.lower().startswith("claude") else "azure"
else:
    BACKEND = _backend

# Your Foundry resource name, e.g. "cora-ffe". Both backends derive their
# endpoint from this unless FOUNDRY_ENDPOINT is set explicitly.
FOUNDRY_RESOURCE = os.environ.get("FOUNDRY_RESOURCE", "").strip()

# API key for the Foundry resource. Leave blank to use Microsoft Entra ID
# (DefaultAzureCredential) instead.
FOUNDRY_API_KEY = os.environ.get("FOUNDRY_API_KEY", "").strip()

# Optional explicit endpoint override for the azure backend's /models route.
FOUNDRY_ENDPOINT = os.environ.get("FOUNDRY_ENDPOINT", "").strip()

# Use Entra ID instead of an API key when no key is supplied, or when forced.
USE_ENTRA = (not FOUNDRY_API_KEY) or os.environ.get(
    "FOUNDRY_USE_ENTRA", ""
).strip().lower() in ("1", "true", "yes")

MAX_TOKENS = int(os.environ.get("LLM_MAX_TOKENS", "8192"))

# Local Florence-2 grounding service (annotate_image calls this).
FLORENCE_URL = os.environ.get("FLORENCE_URL", "http://localhost:8900")

# Postgres connection for the catalog / FF&E tools.
CORA_DB_URL = os.environ.get(
    "CORA_DB_URL", "postgresql://cora:cora_dev@localhost:5432/cora"
)
# Make sure the imported MCP server module picks up the same DB URL.
os.environ.setdefault("CORA_DB_URL", CORA_DB_URL)
os.environ.setdefault("FLORENCE_URL", FLORENCE_URL)


# --- Cost estimation -------------------------------------------------------
# Per-million-token prices used to turn a run's token usage into a dollar figure.
# These track the Anthropic list price for Claude; Foundry bills at Azure's own
# rate card, which follows it closely — confirm the exact figure on the Azure
# pricing page for your deployment. Override per model with LLM_PRICE_INPUT /
# LLM_PRICE_OUTPUT (US dollars per 1M tokens). An unknown model reports token
# counts only, with no dollar figure, rather than guessing.
_PRICE_TABLE = {
    "claude-sonnet": (3.0, 15.0),
    "claude-opus": (5.0, 25.0),
    "claude-haiku": (1.0, 5.0),
    "claude": (3.0, 15.0),  # fallback for any other Claude deployment name
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.5, 10.0),
}


def _default_prices(model: str) -> tuple[float, float]:
    m = model.lower()
    for prefix, price in _PRICE_TABLE.items():  # specific prefixes first
        if m.startswith(prefix):
            return price
    return (0.0, 0.0)


_dp_in, _dp_out = _default_prices(MODEL)
PRICE_INPUT_PER_M = float(os.environ.get("LLM_PRICE_INPUT", _dp_in))
PRICE_OUTPUT_PER_M = float(os.environ.get("LLM_PRICE_OUTPUT", _dp_out))
# Whether we have a price at all — when false, show tokens but no dollar amount.
PRICING_KNOWN = PRICE_INPUT_PER_M > 0 or PRICE_OUTPUT_PER_M > 0


def estimate_cost(input_tokens: int, output_tokens: int) -> float:
    """Dollar cost of a run from its token counts. 0.0 if the model is unpriced."""
    return (
        input_tokens * PRICE_INPUT_PER_M + output_tokens * PRICE_OUTPUT_PER_M
    ) / 1_000_000


def backend_summary() -> str:
    auth = "Entra ID" if USE_ENTRA else "API key"
    return f"{BACKEND} backend / model '{MODEL}' / {auth}"
