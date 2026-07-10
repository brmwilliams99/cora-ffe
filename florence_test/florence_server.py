"""Florence-2 grounding service.

A small local HTTP service that loads Florence-2-large once and grounds text
labels to normalised pin locations. The MCP server's annotate_image calls this
so the LLM never has to produce coordinates — it just supplies labels.

Run it (in this venv) alongside Postgres + the MCP server:
    cd florence_test
    .venv/bin/python florence_server.py        # serves on http://localhost:8900

Endpoint:
    POST /ground   {"image_path": "...", "labels": ["pendant light", ...]}
    ->            {"results": {"pendant light": [0.27, 0.30], "splashback": null}}
    (centres are normalised 0-1; null = Florence could not ground that label)

This mirrors the production shape: in the cloud, Florence runs in a scale-to-zero
container and the MCP server calls it the same way.
"""
from __future__ import annotations

import os
from pathlib import Path

# Let unsupported MPS ops fall back to CPU instead of crashing.
os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")

import torch
import uvicorn
from fastapi import FastAPI
from pydantic import BaseModel
from PIL import Image
from transformers import AutoModelForCausalLM, AutoProcessor

MODEL_ID = "microsoft/Florence-2-large-ft"
TASK = "<OPEN_VOCABULARY_DETECTION>"
PROJECT_ROOT = Path(__file__).parent.parent
if torch.cuda.is_available():
    DEVICE = "cuda"           # cloud GPU
elif torch.backends.mps.is_available():
    DEVICE = "mps"            # local Apple GPU
else:
    DEVICE = "cpu"            # cloud CPU fallback

print(f"Loading {MODEL_ID} on {DEVICE} (one-time)...")
_model = AutoModelForCausalLM.from_pretrained(
    MODEL_ID, trust_remote_code=True, torch_dtype=torch.float32
).eval().to(DEVICE)
_processor = AutoProcessor.from_pretrained(MODEL_ID, trust_remote_code=True)
print(f"Florence-2 ready on {DEVICE}. Serving on http://localhost:8900")

app = FastAPI(title="florence-grounding")


class GroundRequest(BaseModel):
    labels: list[str]
    image_b64: str | None = None    # preferred: image bytes (works across hosts)
    image_path: str | None = None   # local fallback (same-filesystem callers)


def _ground_one(image: Image.Image, label: str):
    """Return the normalised centre [x, y] of the first box for `label`, or None."""
    prompt = TASK + label
    inputs = _processor(text=prompt, images=image, return_tensors="pt")
    inputs = {k: (v.to(DEVICE) if hasattr(v, "to") else v) for k, v in inputs.items()}
    with torch.no_grad():
        ids = _model.generate(
            input_ids=inputs["input_ids"],
            pixel_values=inputs["pixel_values"],
            max_new_tokens=256,   # detection output is short; was 1024
            num_beams=1,          # greedy is much faster than beams=3 on CPU
            do_sample=False,
        )
    text = _processor.batch_decode(ids, skip_special_tokens=False)[0]
    parsed = _processor.post_process_generation(
        text, task=TASK, image_size=(image.width, image.height)
    )
    boxes = parsed.get(TASK, {}).get("bboxes", [])
    if not boxes:
        return None
    x1, y1, x2, y2 = boxes[0]
    return [round((x1 + x2) / 2 / image.width, 4), round((y1 + y2) / 2 / image.height, 4)]


@app.post("/ground")
def ground(req: GroundRequest):
    if req.image_b64:
        import base64
        import io
        try:
            image = Image.open(io.BytesIO(base64.b64decode(req.image_b64))).convert("RGB")
        except Exception as e:  # noqa: BLE001
            return {"error": f"bad image_b64: {e}", "results": {}}
    else:
        path = Path(req.image_path or "")
        if not path.is_absolute():
            path = PROJECT_ROOT / (req.image_path or "")
        if not path.exists():
            return {"error": f"image not found: {path}", "results": {}}
        image = Image.open(path).convert("RGB")
    import time
    t0 = time.time()
    results = {}
    for label in req.labels:
        try:
            results[label] = _ground_one(image, label)
        except Exception as e:  # noqa: BLE001 - never fail the whole batch
            results[label] = None
            print(f"  ground error for {label!r}: {e}")
    found = sum(1 for v in results.values() if v)
    print(f"grounded {found}/{len(req.labels)} labels in {time.time() - t0:.1f}s")
    return {"results": results}


@app.get("/health")
def health():
    return {"status": "ok", "model": MODEL_ID}


if __name__ == "__main__":
    host = os.environ.get("HOST", "127.0.0.1")   # set HOST=0.0.0.0 in the container
    port = int(os.environ.get("PORT", "8900"))
    uvicorn.run(app, host=host, port=port, log_level="warning")
