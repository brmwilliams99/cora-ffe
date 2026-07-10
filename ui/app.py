"""Cora FF&E assistant — Gradio front-end with editable pins and batch upload.

Upload one or more interior renders or site photos. The pipeline identifies the
FF&E, matches it to the approved catalog, and returns an editable annotated image
(drag pins to reposition, click x to delete) plus a catalog-match table. Reuses
find_products + the split compute_pins / render_pins functions and the local
Florence-2 grounding service. The model and Florence see a downscaled copy; the
final downloaded PNG is baked at full resolution.

Run it:
    cd ui && .venv/bin/python app.py
"""
from __future__ import annotations

import base64
import json
import os
import shutil
import time
import traceback
from pathlib import Path

import gradio as gr
from PIL import Image

import config
import tools as tools_mod
from orchestrator import make_client, run_pipeline
from overlay import HEAD, overlay_html
from system_prompt import build_system_prompt
from table import HEADERS, build_table

_WORK = config.UI_DIR / "_work"
_WORK.mkdir(exist_ok=True)

SYSTEM_PROMPT = build_system_prompt()
DISPLAY_MAX_PX = 1280  # long edge for the image sent to the model / Florence / overlay

DEFAULT_PROMPT = (
    "This is an interior render. Identify every visible FF&E item, match each to "
    "our approved catalog, and annotate the image. State your confidence per item."
)


# ----- per-image processing ---------------------------------------------------

def _stage_full(src_path: str) -> Path:
    suffix = Path(src_path).suffix or ".png"
    dest = _WORK / f"upload_{int(time.time() * 1000)}_{Path(src_path).stem}{suffix}"
    shutil.copy(src_path, dest)
    return dest


def _downscaled(src_path: Path) -> tuple[str, str, int, int]:
    """Make a downscaled JPEG copy. Returns (path, data_uri, w, h)."""
    im = Image.open(src_path).convert("RGB")
    im.thumbnail((DISPLAY_MAX_PX, DISPLAY_MAX_PX))
    disp = _WORK / f"{src_path.stem}_disp.jpg"
    im.save(disp, format="JPEG", quality=85)
    uri = "data:image/jpeg;base64," + base64.b64encode(disp.read_bytes()).decode("ascii")
    return str(disp), uri, im.width, im.height


def _process_one(file_path: str, prompt: str) -> dict:
    """Run the pipeline for one image. Returns an item dict for the results state."""
    name = Path(file_path).name
    full = _stage_full(file_path)
    disp_path, data_uri, _, _ = _downscaled(full)
    pins: list[dict] = []
    find_rows: list[dict] = []
    table_rows: list[list[str]] = []
    cost = 0.0
    try:
        client = make_client()
        # Model sees the small image (fast); Florence grounds on the full-res
        # original (accurate pins).
        result = run_pipeline(client, disp_path, prompt, SYSTEM_PROMPT,
                              ground_path=str(full))
        pins = result.get("pins") or []
        find_rows = result.get("find_rows", [])
        summary = result.get("text") or "(no summary returned)"
        if not pins:
            summary += "\n\n(The model did not place any pins.)"
        table_rows = build_table(pins, find_rows)
        cost = result.get("cost") or 0.0
        summary += _cost_line(result.get("usage"), cost)
    except Exception as exc:
        summary = f"Error processing {name}:\n\n{exc}\n\n{traceback.format_exc()}"
    return {
        "name": name,
        "base": str(full),         # full-res, for the baked export
        "data_uri": data_uri,      # downscaled, for the overlay
        "pins": pins,
        "table": table_rows,
        "find_rows": find_rows,
        "summary": summary,
        "cost": cost,
    }


def _cost_line(usage, cost: float) -> str:
    """A one-line cost/usage footnote for the summary. Shows a dollar figure only
    when the model is priced (config.PRICING_KNOWN)."""
    if usage is None:
        return ""
    n = usage.calls
    detail = (f"{usage.input_tokens:,} input + {usage.output_tokens:,} output "
              f"tokens over {n} model call{'s' if n != 1 else ''}, {config.MODEL}")
    head = f"~${cost:.3f} — " if config.PRICING_KNOWN else ""
    return f"\n\n---\n*Estimated cost: {head}{detail}*"


def _choices(results: list[dict]) -> list[str]:
    return [f"{i + 1}. {it['name']}" for i, it in enumerate(results)]


def _view(results: list[dict], idx: int):
    """Outputs for showing image `idx`: overlay, table, summary, base, find_json."""
    if not results or not (0 <= idx < len(results)):
        return "", [], "", "", "[]"
    it = results[idx]
    overlay = overlay_html(it["data_uri"], it["pins"], idx)
    return overlay, it["table"], it["summary"], it["base"], json.dumps(it.get("find_rows", []))


# ----- event handlers ---------------------------------------------------------

def analyse(files, prompt):
    prompt = (prompt or "").strip() or DEFAULT_PROMPT
    if not files:
        return ([], 0, "", [], "Upload at least one image first.",
                gr.update(choices=[], value=None, visible=False), None,
                "", "[]", gr.update(value="", visible=False))

    paths = [f if isinstance(f, str) else f.name for f in files]
    results = [_process_one(p, prompt) for p in paths]

    overlay, table, summary, base, find = _view(results, 0)
    choices = _choices(results)
    selector = gr.update(choices=choices, value=choices[0], visible=len(results) > 1)

    n = len(results)
    msg = f"Analysed {n} image{'s' if n != 1 else ''}."
    if config.PRICING_KNOWN:
        total = sum(it.get("cost") or 0.0 for it in results)
        msg += f" Estimated cost ~${total:.3f}."
    if n > 1:
        msg += " Select an image above to view and edit it."
    status = gr.update(value=msg, visible=True)
    return (results, 0, overlay, table, summary, selector, None, base, find, status)


def on_select(results, selected):
    choices = _choices(results)
    try:
        idx = choices.index(selected)
    except (ValueError, AttributeError):
        idx = 0
    overlay, table, summary, base, find = _view(results, idx)
    return idx, overlay, table, summary, base, find


def refresh_matches(find_json, pins_json):
    """Rebuild the table from the live pins (passed in by the event's js) and the
    active image's find_products rows (kept server-side in find_io)."""
    try:
        pins = json.loads(pins_json) if pins_json else []
        find_rows = json.loads(find_json) if find_json else []
    except Exception:
        pins, find_rows = [], []
    return build_table(pins, find_rows)


def on_download(base, pins_json):
    if not base:
        return None
    try:
        pins = json.loads(pins_json) if pins_json else []
    except Exception:
        pins = []
    if not pins:
        return None
    out = _WORK / f"{Path(base).stem}_annotated.png"
    return tools_mod.run_render_pins(base, pins, out_path=str(out))


def on_clear():
    return ([], 0, "", [], "",
            gr.update(choices=[], value=None, visible=False), None,
            "", "[]", gr.update(value="", visible=False))


# ----- UI ---------------------------------------------------------------------

with gr.Blocks(title="Cora — FF&E assistant", head=HEAD) as demo:
    results_state = gr.State([])
    active_state = gr.State(0)

    gr.Markdown(
        "# Cora — FF&E assistant\n"
        "Upload one or more interior renders or site photos. Cora identifies the "
        "fixtures, fittings and finishes, matches them to the firm's approved "
        "catalog, and marks them with numbered pins you can drag or delete."
    )
    gr.Markdown(f"*Running: {config.backend_summary()}*")
    batch_status = gr.Markdown(visible=False)

    with gr.Row():
        with gr.Column(scale=1):
            images_in = gr.File(
                file_count="multiple",
                file_types=["image"],
                label="Upload image(s)",
            )
            prompt_in = gr.Textbox(label="Instruction (optional)",
                                   value=DEFAULT_PROMPT, lines=3)
            with gr.Row():
                analyse_btn = gr.Button("Analyse", variant="primary")
                clear_btn = gr.Button("Clear")
        with gr.Column(scale=2):
            selector = gr.Radio(label="Images (click to switch)",
                                 choices=[], visible=False)
            overlay_out = gr.HTML()

    # Hidden inputs. base_io / find_io are set by the server (reliable). pins_io is
    # a placeholder whose value each event's js overrides with the live pins, so JS
    # never has to push a value into a Gradio component.
    base_io = gr.Textbox(visible=False)
    find_io = gr.Textbox(visible=False)
    pins_io = gr.Textbox(visible=False)

    with gr.Row():
        gr.Markdown("### Catalog matches")
        refresh_btn = gr.Button("Refresh catalog matches", size="sm",
                                 elem_id="cora-refresh")
    table_out = gr.Dataframe(headers=HEADERS, label="Catalog matches",
                             wrap=True, interactive=False)
    summary_out = gr.Markdown()

    with gr.Row():
        download_btn = gr.Button("Download annotated image")
        download_file = gr.File(label="Annotated PNG (full resolution)")

    _INIT_JS = "() => { setTimeout(function(){ if(window.coraInit) window.coraInit(); }, 60); }"
    _RESET_JS = ("() => { if(window.coraReset) window.coraReset(); "
                 "setTimeout(function(){ if(window.coraInit) window.coraInit(); }, 60); }")
    _LIVE_PINS = "JSON.stringify((window.__coraPins) || [])"

    analyse_btn.click(
        analyse,
        inputs=[images_in, prompt_in],
        outputs=[results_state, active_state, overlay_out, table_out, summary_out,
                 selector, download_file, base_io, find_io, batch_status],
    ).then(None, None, None, js=_RESET_JS)

    selector.input(
        on_select,
        inputs=[results_state, selector],
        outputs=[active_state, overlay_out, table_out, summary_out, base_io, find_io],
    ).then(None, None, None, js=_INIT_JS)

    # The js returns [find_io, live pins] so the handler always gets the current
    # browser pins, no dispatched-event channel needed.
    refresh_btn.click(
        refresh_matches,
        inputs=[find_io, pins_io],
        outputs=[table_out],
        js="(f, p) => [f, " + _LIVE_PINS + "]",
    )
    download_btn.click(
        on_download,
        inputs=[base_io, pins_io],
        outputs=[download_file],
        js="(b, p) => [b, " + _LIVE_PINS + "]",
    )

    clear_btn.click(
        on_clear,
        outputs=[results_state, active_state, overlay_out, table_out, summary_out,
                 selector, download_file, base_io, find_io, batch_status],
    ).then(None, None, None, js="() => { if(window.coraClear) window.coraClear(); }")


if __name__ == "__main__":
    # Optional basic-auth gate for the public demo URL (set both env vars).
    _user = os.environ.get("CORA_UI_USER")
    _pw = os.environ.get("CORA_UI_PASSWORD")
    _auth = (_user, _pw) if _user and _pw else None
    demo.launch(
        server_name=os.environ.get("GRADIO_SERVER_NAME", "0.0.0.0"),
        server_port=int(os.environ.get("GRADIO_SERVER_PORT", "7860")),
        allowed_paths=[str(_WORK)],
        auth=_auth,
    )
