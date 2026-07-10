"""Local Florence-2 pin test.

Runs Florence-2 open-vocabulary detection on an image for a list of item labels,
then drops a numbered pin at the centre of each detected box. Lets you compare
Florence-2's pin placement against the LLM's, on your own renders, locally, $0.

Usage:
    python florence_pins.py "<image.png>" [labels.txt]

  - image.png : path to the render/photo to annotate
  - labels.txt: optional; one item label per line. Defaults to labels_image2b.txt

First run downloads the model (~0.5GB for base-ft). Runs on CPU (safe on Apple
Silicon — Florence-2's custom ops have MPS gaps). A few seconds per label.
"""
from __future__ import annotations

import sys
from pathlib import Path

import torch
from PIL import Image, ImageDraw, ImageFont
from transformers import AutoModelForCausalLM, AutoProcessor

HERE = Path(__file__).parent
MODEL_ID = "microsoft/Florence-2-large-ft"   # large = best accuracy
TASK = "<OPEN_VOCABULARY_DETECTION>"

_CONFIDENCE_COLOURS = {"high": (74, 222, 128), "medium": (250, 204, 21), "low": (248, 113, 113)}
_FONT_CANDIDATES = [
    "/System/Library/Fonts/Helvetica.ttc",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
]


def load_font(size: int):
    for fp in _FONT_CANDIDATES:
        try:
            return ImageFont.truetype(fp, size)
        except (OSError, IOError):
            continue
    return ImageFont.load_default()


def detect(model, processor, image: Image.Image, label: str):
    """Run open-vocab detection for one label. Returns list of (x1,y1,x2,y2) pixel boxes."""
    prompt = TASK + label
    inputs = processor(text=prompt, images=image, return_tensors="pt")
    with torch.no_grad():
        ids = model.generate(
            input_ids=inputs["input_ids"],
            pixel_values=inputs["pixel_values"],
            max_new_tokens=1024,
            num_beams=3,
            do_sample=False,
        )
    text = processor.batch_decode(ids, skip_special_tokens=False)[0]
    parsed = processor.post_process_generation(
        text, task=TASK, image_size=(image.width, image.height)
    )
    result = parsed.get(TASK, {})
    boxes = result.get("bboxes", [])
    return boxes  # each is [x1, y1, x2, y2] in pixels


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    image_path = Path(sys.argv[1])
    labels_path = Path(sys.argv[2]) if len(sys.argv) > 2 else HERE / "labels_image2b.txt"
    if not image_path.exists():
        sys.exit(f"Image not found: {image_path}")

    labels = [l.strip() for l in labels_path.read_text().splitlines() if l.strip()]
    print(f"Loading {MODEL_ID} (first run downloads weights)...")
    model = AutoModelForCausalLM.from_pretrained(
        MODEL_ID, trust_remote_code=True, torch_dtype=torch.float32
    ).eval()
    processor = AutoProcessor.from_pretrained(MODEL_ID, trust_remote_code=True)

    image = Image.open(image_path).convert("RGB")
    print(f"\nDetecting {len(labels)} labels on {image_path.name} ({image.width}x{image.height}):\n")

    pins = []  # (label, cx, cy, found)
    for label in labels:
        boxes = detect(model, processor, image, label)
        if boxes:
            x1, y1, x2, y2 = boxes[0]
            cx, cy = int((x1 + x2) / 2), int((y1 + y2) / 2)
            pins.append((label, cx, cy, True))
            print(f"  ✓ {label:24} -> pin at ({cx},{cy})  [{len(boxes)} box(es)]")
        else:
            pins.append((label, None, None, False))
            print(f"  ✗ {label:24} -> NOT FOUND")

    # Draw pins on the image
    draw = ImageDraw.Draw(image)
    r = max(16, int(min(image.width, image.height) / 30))
    pin_font = load_font(int(r * 1.1))
    found = [p for p in pins if p[3]]
    for i, (label, cx, cy, _) in enumerate(found, start=1):
        colour = _CONFIDENCE_COLOURS["high"]
        cx = max(r, min(image.width - r, cx))
        cy = max(r, min(image.height - r, cy))
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=colour, outline=(30, 30, 30), width=3)
        tag = str(i)
        tb = draw.textbbox((0, 0), tag, font=pin_font)
        tw, th = tb[2] - tb[0], tb[3] - tb[1]
        draw.text((cx - tw // 2, cy - th // 2 - int(th * 0.2)), tag, fill=(20, 20, 20), font=pin_font)

    out = image_path.with_name(f"{image_path.stem}_florence.png")
    image.save(out)
    n_found = len(found)
    print(f"\nFound {n_found}/{len(labels)} labels. Saved: {out}")
    print("Legend (numbered pins):")
    for i, (label, cx, cy, _) in enumerate(found, start=1):
        print(f"  {i}. {label}")
    missing = [p[0] for p in pins if not p[3]]
    if missing:
        print(f"Not located by Florence-2: {', '.join(missing)}")


if __name__ == "__main__":
    main()
