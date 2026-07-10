"""Load the agent's system prompt and add a small web-UI addendum.

We reuse agent/system_prompt.md verbatim (everything after the first '---'
separator) so the model's identify -> find_products -> annotate_image behaviour
is exactly what was tuned in the AI Toolkit. The addendum only tells it that the
application owns the image path, so it passes annotations alone.
"""
from __future__ import annotations

from pathlib import Path

from config import PROJECT_ROOT

_PROMPT_FILE = PROJECT_ROOT / "agent" / "system_prompt.md"

_UI_ADDENDUM = """

## Application context (web UI)

You are running inside a web application, not a chat tool. The user has uploaded
one image, already provided to you above as vision input. Work in a single pass:

1. Identify every visible FF&E item.
2. Match each to the catalog with `find_products`.
3. Call `annotate_image` exactly once with the full item list.

When you call `annotate_image`, pass ONLY the `annotations` array. The application
already holds the image and supplies its path, saves the marked result, and shows
it to the user. Do not ask for, or guess, a file path. After the tool returns,
give a brief plain summary of what you identified and matched.

**Give every item a `point`.** For each annotation include a rough `point` [x, y]
as fractions of the image (0 = left/top, 1 = right/bottom) estimating where the
item sits. A precise locator refines object pins automatically, but your point is
the fallback when it can't resolve an item, so a sensible estimate for every item
(including objects, not just finishes) keeps the pin near the right place rather
than defaulting to the centre. Estimate from where the item actually appears in
the image (e.g. a kitchen oven low on the right, a sofa lower-left).
"""


def build_system_prompt() -> str:
    text = _PROMPT_FILE.read_text(encoding="utf-8")
    # Keep everything after the first horizontal-rule separator line.
    lines = text.splitlines()
    body_start = 0
    for i, line in enumerate(lines):
        if line.strip() == "---":
            body_start = i + 1
            break
    body = "\n".join(lines[body_start:]).strip()
    return body + _UI_ADDENDUM
