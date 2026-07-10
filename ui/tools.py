"""Tool definitions exposed to the model, and the dispatch to the real functions.

We import the existing MCP server module and call its functions directly:
  - find_products  -> Postgres catalog search (executed for real)
  - annotate_image -> Florence grounding + pin/legend drawing (executed for real,
                      but on the path the UI owns, not anything the model supplies)

The same two ToolDefs are handed to whichever backend is active; each backend
translates them to its own schema.
"""
from __future__ import annotations

import sys

from config import PROJECT_ROOT
from base import ToolDef

# Reuse the proven pipeline code without running the MCP server as a subprocess.
sys.path.insert(0, str(PROJECT_ROOT / "mcp_server"))
import server  # noqa: E402  (path set above)

FIND_PRODUCTS = ToolDef(
    name="find_products",
    description=(
        "Search the firm's approved product catalog. Use when you need to match a "
        "visible item to a real product. Words are matched independently, so "
        "descriptive phrases work (e.g. 'brushed brass gooseneck mixer'). Results "
        "are ranked by how many of your words match. 'No match' is a valid answer."
    ),
    parameters={
        "type": "object",
        "properties": {
            "query_str": {
                "type": "string",
                "description": "Search words: product name, material, finish, supplier, or a free description.",
            },
            "category": {
                "type": "string",
                "description": (
                    "Optional category filter: Tapware, Lighting, Tiles, Sanitaryware, "
                    "Joinery, Stone, Hardware, Window-treatment, Appliances, Flooring, "
                    "Finishes, Glazing, Furniture, Acoustic."
                ),
            },
            "limit": {"type": "integer", "description": "Max results (default 10)."},
        },
        "required": ["query_str"],
    },
)

ANNOTATE_IMAGE = ToolDef(
    name="annotate_image",
    description=(
        "Mark the identified items on the uploaded image with numbered pins and a "
        "legend. Call this once, after identifying and matching every item. Provide "
        "ONLY the annotations array; the application supplies the image and saves the "
        "result. Start each label with the plain object word (the grounder uses it to "
        "place the pin), then the catalog match, e.g. 'Tap — Loneragan Gooseneck "
        "Mixer'. Give EVERY item a rough point [x, y] in 0-1 image fractions "
        "(0=left/top, 1=right/bottom) estimating where it sits; it is the fallback "
        "location used when the grounder can't resolve an item."
    ),
    parameters={
        "type": "object",
        "properties": {
            "annotations": {
                "type": "array",
                "description": "One entry per identified item.",
                "items": {
                    "type": "object",
                    "properties": {
                        "label": {
                            "type": "string",
                            "description": "Object word first, then catalog match, e.g. 'Pendant light — Aurora Pendant 300mm'.",
                        },
                        "confidence": {
                            "type": "string",
                            "enum": ["high", "medium", "low"],
                        },
                        "point": {
                            "type": "array",
                            "items": {"type": "number"},
                            "description": "Rough [x, y] in 0-1 image fractions (0=left/top, 1=right/bottom) estimating where the item sits. Give one for EVERY item; it is the fallback location when the grounder can't resolve the item.",
                        },
                    },
                    "required": ["label", "confidence"],
                },
            }
        },
        "required": ["annotations"],
    },
)

TOOLS = [FIND_PRODUCTS, ANNOTATE_IMAGE]

_FIND_KEYS = {"query_str", "category", "limit"}


def run_find_products(arguments: dict) -> list[dict]:
    args = {k: v for k, v in arguments.items() if k in _FIND_KEYS and v is not None}
    return server.find_products(**args)


def run_compute_pins(image_path: str, annotations: list[dict]) -> dict:
    """Ground the annotations to pin coordinates (no drawing). Returns
    {"width", "height", "pins": [{label, confidence, x, y}]}."""
    return server.compute_pins(image_path, annotations)


def run_render_pins(image_path: str, pins: list[dict], out_path: str | None = None) -> str:
    """Bake the final annotated PNG from (possibly edited) pin positions."""
    return server.render_pins(image_path, pins, out_path=out_path)
