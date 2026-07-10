# Azure AI Vision setup — accurate bounding boxes

The `detect_objects` MCP tool uses Azure AI Vision (Image Analysis 4.0) to produce
accurate bounding boxes for the annotation workflow. This is the "right tool for
the job" — a purpose-built computer-vision model does spatial localisation far
better than an LLM estimating coordinates. The LLM still does the FF&E
identification and catalog matching; Vision just supplies the boxes.

## What it does and doesn't do

- **Does:** tight boxes for discrete objects — furniture, fixtures, appliances
  (sofa, dining table, pendant, sink, oven, potted plant). Plus short dense
  captions ("a wooden kitchen cabinet") with boxes.
- **Doesn't:** box surface finishes — flooring, wall finish, tile, cove lighting
  are not discrete "objects" in its taxonomy. The agent estimates those itself.
- **Labels are generic** ("sink", "cabinet"), not trade names. The LLM maps each
  detected region to the specific FF&E item and catalog product.

For FF&E-aware boxes (labelling pendants/tapware/joinery directly), you would
train **Azure Custom Vision** on labelled renders — a larger effort, phase 2.

## 1. Provision the resource

In the Azure Portal:

1. Create a **Computer Vision** (Azure AI Vision) resource, or use an existing
   **Azure AI Services multi-service** resource.
2. **Region matters:** Image Analysis 4.0 features (object detection, dense
   captions) are only available in certain regions — e.g. East US, West US 2,
   West Europe, Southeast Asia. Pick a supported region. (Your Foundry project is
   in East US 2, which is supported.)
3. **Pricing tier:** the free tier (F0) is enough for demo use — 20 calls/minute,
   5,000/month. Standard (S1) is ~AUD $1.50 per 1,000 transactions if you exceed
   the free tier. Demo-scale cost is effectively zero.
4. Once created, open the resource → **Keys and Endpoint** → copy the **Endpoint**
   (e.g. `https://your-resource.cognitiveservices.azure.com/`) and **KEY 1**.

## 2. Configure the MCP server

Put the endpoint and key in the MCP server's env block in `~/.aitk/mcp.json`
(the Foundry Toolkit's config — see `docs/mcp_config_map.md`):

```json
"env": {
  "CORA_DB_URL": "postgresql://cora:cora_dev@localhost:5432/cora",
  "AZURE_VISION_ENDPOINT": "https://your-resource.cognitiveservices.azure.com/",
  "AZURE_VISION_KEY": "your-key-1-here"
}
```

The placeholders are already in the file — just fill in the two values.

## 3. Install the SDK

```bash
cd mcp_server
source .venv/bin/activate
pip install -r requirements.txt   # installs azure-ai-vision-imageanalysis
```

## 4. Restart and test

1. Restart the MCP server (reload the VS Code window so the Foundry Toolkit
   respawns it with the new env vars and SDK).
2. In the Agent Builder, re-add / refresh the `cora-ffe` tools so `detect_objects`
   appears (the server now exposes 10 tools). Tick it. Save.
3. Quick standalone test from the terminal:

```bash
cd mcp_server
AZURE_VISION_ENDPOINT="https://your-resource.cognitiveservices.azure.com/" \
AZURE_VISION_KEY="your-key" \
.venv/bin/python -c "
import server
r = server.detect_objects('data/demo renders/image2b.png')
for d in r[:10]:
    print(d['source'], round(d['confidence'] or 0,2), d['label'], d['bbox'])
"
```

You should see detected objects/captions with normalised boxes.

## 5. The agent flow

With `detect_objects` wired in, the annotation flow becomes:

1. `detect_objects(image_path)` → accurate boxes for objects/fixtures
2. LLM maps each region to an FF&E item, calls `find_products` to match the catalog
3. LLM estimates boxes for surface finishes Vision didn't return
4. `annotate_image(image_path, annotations)` → saved annotated image with legend

This is the hybrid: CV for localisation, LLM for identification and matching.

## Cost

- Free tier (F0): 5,000 calls/month free — demo use is free.
- Standard (S1): ~AUD $1.50 / 1,000 calls beyond that.
- One annotation run = one `detect_objects` call. Negligible at demo scale.

## Troubleshooting

- **"Azure AI Vision is not configured"** — the env vars are empty. Fill them in
  `~/.aitk/mcp.json` and restart.
- **"azure-ai-vision-imageanalysis is not installed"** — run `pip install -r requirements.txt` in the venv.
- **400 / feature-not-supported** — your resource's region doesn't support Image
  Analysis 4.0 object detection or dense captions. Recreate in a supported region.
- **401** — wrong key or endpoint. Re-copy from the portal's Keys and Endpoint page.
