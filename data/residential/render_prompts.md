# Render generation prompts — Lygon Court Apartments

Three renders to generate. Each must match the FF&E schedule above so the agent can be tested against ground truth.

Suggested model: any of Sora, DALL-E 3 (via ChatGPT), FLUX 1.1 Pro, or Midjourney v6+. Architectural interiors are within range for all of these but may need 3–5 iterations to land. Prefer the model that gives best **fixture-level detail** since the agent needs to "see" the pendant, taps, tile pattern, etc.

Output target: 1600×900 (16:9) PNG, saved to `data/residential/renders/`.

---

## Render 1 — `living_kitchen_1B.png`

> Photorealistic architectural visualisation, 1-bedroom apartment open-plan living and kitchen, warm minimalist Australian interior. Vic Ash veneer kitchen joinery with brushed brass handles, Calacatta white quartz benchtop with waterfall ends, sage-green gloss subway tile splashback. Brushed brass gooseneck mixer at sink. Single domed glass pendant in brushed brass finish hanging above a small dining table. Trimless LED downlights washing the perimeter ceiling. Travertine-look porcelain tile flooring in cream. Mid-morning natural light from a single window left of frame. View looking from living area toward kitchen. Soft natural shadows, no people. Style: mid-tier Melbourne residential, calm and uncluttered.

## Render 2 — `bathroom_1B.png`

> Photorealistic architectural visualisation, compact 1-bedroom apartment bathroom, warm minimalist Australian interior. Floor and wall finished in cream travertine-look porcelain tile (large format 600×600). Shower alcove on the right with cream travertine-look mosaic tile on the shower floor. Wall-hung white ceramic basin on a Vic Ash floating vanity with brushed brass lever basin mixer. Concealed shower mixer with brushed brass lever and rainfall head. Frameless glass shower screen. Brushed brass mirror frame above vanity. Soft top-down LED lighting. No people. Style: mid-tier Melbourne residential.

## Render 3 — `living_kitchen_2B.png`

> Photorealistic architectural visualisation, larger 2-bedroom apartment open-plan living, dining, and kitchen, warm minimalist Australian interior. Same material palette as render 1 but more generous space — longer kitchen with island, separate dining table for 6 beneath two domed glass pendants in brushed brass. Vic Ash veneer joinery, Calacatta white quartz, sage subway splashback. Travertine-look porcelain flooring. Sliding glass door to a small balcony at rear, late afternoon light. Sofa visible in living area in oatmeal linen, low timber coffee table. No people. Style: mid-tier Melbourne residential.

---

## Site photos (2) — sourced from stock

For the **render vs reality** use case. Stock photo search terms / Unsplash queries:

1. `site_apartment_kitchen_install_matching.jpg` — "modern apartment kitchen install in progress oak cabinetry brass tap" — needs to roughly match the FF&E (Vic Ash–look cabinets, brass tap). Used as the *passing* example.

2. `site_apartment_kitchen_install_substitution.jpg` — "modern apartment kitchen install dark cabinetry chrome tap" — deliberately *doesn't* match (e.g. dark-stained cabinets and chrome tap where spec says natural Vic Ash and brushed brass). Used to trigger the agent's substitution flag.

Sources to try in order: Unsplash, Pexels, then ArchDaily (CC-licensed where available). Attribution noted in `data/residential/site_photos/ATTRIBUTION.md`.
