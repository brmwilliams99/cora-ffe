# Model comparison test set

For use in the AI Toolkit Model Playground. Compare GPT-4.1 mini (the BRK441 recommendation, fast + cheap, Microsoft Foundry hosted) against Claude Sonnet 4.6 (best multimodal architectural reasoning currently available) side by side.

**Reminder:** These prompts test the *model's vision and reasoning in isolation* — no MCP tools, no system prompt yet. The goal is to find which model "sees" an architectural render or site photo more accurately. That is the foundation everything else builds on.

You need at least one rendered image to run these. Use a render from `data/residential/renders/` once generated (per `data/residential/render_prompts.md`), or any architectural interior render to hand.

## How to judge

For each prompt, look for:
- **Specificity** — does the model name specific fixtures (Aurora-style pendant, brushed brass, lever-handle mixer) or does it stay vague ("there is a light")?
- **Faithfulness** — does it identify only what is actually visible, or does it embellish?
- **Calibration** — when it is uncertain, does it say so, or does it bluff?
- **Australian context** — does it use AS/NCC vocabulary when prompted, or generic terms?

The winner is the one that gets *fewer hallucinations* and *more usable detail* for an architect. Speed is secondary — the BRK441 demo noted GPT-4.1 mini was slightly faster but the agent's quality comes from what the model can actually see.

---

## Prompt 1 — Spec the room (general identification)

> Attached is a 3D render of a residential apartment kitchen and living area. Without inventing anything you cannot see, list every fixture, fitting, finish, and item of joinery you can identify. For each, note: what it is, the material/finish, approximate dimensions if you can judge them from the image, and a confidence level (high / medium / low).

**What you are testing:** breadth and discipline. A model that hallucinates extra pendants or invents finishes is a problem. A model that lists only 3 items when there are clearly 10 is also a problem.

---

## Prompt 2 — Render vs schedule (substitution detection)

> Attached is a site photograph of a kitchen install in progress, taken at Cromwell House Apartments in Collingwood. The FF&E schedule for this kitchen specifies:
>
> - Joinery: Vic Ash veneer, natural finish
> - Benchtop: Engineered quartz, Calacatta white
> - Splashback: Sage gloss subway tile
> - Mixer: Brushed brass gooseneck single-lever
> - Cabinet pulls: Brushed brass, 90mm
>
> Compare what is installed in the photo against this spec. Flag any items that have been substituted, are missing, or do not match the specified finish. If everything matches, say so.

**What you are testing:** the comparative reasoning that drives the most valuable use case ("did they install what we specified?"). Should produce a clear pass/fail list with specific visual evidence.

---

## Prompt 3 — Compliance reasoning over imagery

> Attached is a render of a residential bathroom. Identify (a) the floor tile and (b) the shower floor finish if visible. For each, what slip rating would you expect under Australian Standard AS 4586 for the room's use? Are the visible finishes likely to meet NCC wet-area requirements? If you are unsure, say what additional information you would need to be sure.

**What you are testing:** can the model link visual finish characteristics (matte vs gloss, mosaic vs large format) to Australian compliance vocabulary. The right answer cites P3 minimum for wet-area floor, P4 minimum for shower floor, references AS 4586.

---

## Prompt 4 — Detail and finish discrimination

> Attached is a render of a kitchen. Look closely at the cabinet pull handles and the tapware. For each:
>
> 1. Estimate the finish (brushed brass vs polished brass vs matte black vs chrome).
> 2. Estimate the form (lever vs cross handle, bar pull vs knob vs edge pull).
> 3. Note whether the pulls and tap appear to be from the same finish family.
>
> Be specific about how you are reading the finish — texture, reflectance, colour temperature.

**What you are testing:** fine-grained visual discrimination. Brushed brass vs polished brass is a real distinction designers care about. A model that conflates them produces unhelpful results.

---

## Prompt 5 — "Spec this room" full output

> Attached is a render of a one-bedroom apartment living area and kitchen. Produce a draft FF&E line-item list for everything visible in the scene. Use this column format:
>
> | Room | Category | Description | Qty | Finish | Confidence |
>
> Be exhaustive — include lighting, joinery, stone, splashback, flooring, window treatments, hardware, and any appliances visible. Do not invent items that are not in the image. State confidence for each row.

**What you are testing:** the format-conformant, structured-output version of the killer demo moment. The model that produces a clean, plausible spec table without hallucinated rows wins.

---

## What "winning" looks like

After running these five prompts on both models, you should have a clear sense of:

- Which model identifies *more* of what is visible
- Which model invents *less* of what is not
- Which model handles Australian compliance vocabulary cleanly
- Which model formats structured output reliably

Note any other signal — speed, refusal patterns, weird tics — but those five are the substance.

The winning model goes into the Agent Builder for task #4 step 2.
