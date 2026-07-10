# Data schema — cora-zava-demo

This document defines the data model the agent and MCP server operate on. The same schema is used across all four synthetic projects (residential, hospitality, commercial, healthcare) so the agent and tools generalise.

## Three tables, one rule set

```
suppliers (firm-wide)
   1 ──────< products (firm-wide approved catalog)
                1 ──────< ffe_schedule (per-project)

project_meta (per-project)
compliance_rules (jurisdictional, reusable)
```

The agent reads from all five via the MCP server.

---

## 1. `suppliers`

Firm-wide approved supplier list. Roughly 30 suppliers in the full build.

| Column | Type | Notes |
|---|---|---|
| supplier_id | str (PK) | e.g. `SUP-HAL-001` |
| name | str | "Halcyon Lighting" |
| category_primary | enum | Lighting / Tapware / Joinery / Tiles / Stone / Furniture / Sanitaryware / Hardware / Appliances / Window-treatment |
| contact_name | str | |
| contact_email | str | |
| contact_phone | str | |
| city | str | Melbourne / Sydney / Brisbane / overseas |
| website | str (URL) | |
| notes | str | "Made in VIC; family-owned" |

## 2. `products`

The firm's approved catalog — every product they're willing to specify. Rich attributes so the agent can do compliance, carbon, and procurement reasoning without external calls. ~30 in the deep build, ~100 across all four projects.

| Column | Type | Notes |
|---|---|---|
| product_id | str (PK) | e.g. `PRD-HAL-PND-001` |
| supplier_id | str (FK) | |
| product_code | str | Supplier's own code |
| name | str | "Aurora Pendant 300mm" |
| category | enum | Same as supplier category enum |
| description | str | Free text |
| finishes_available | list[str] | ["Brushed brass", "Matte black"] |
| dimensions_mm | str | "Ø300 × H400" |
| weight_kg | float | |
| unit_cost_aud_materials | float | **Materials trade price only.** Excludes labour, builder margin, freight, GST. |
| labour_multiplier_typical | float | Typical installed-cost multiplier to apply to materials. E.g. tiles ≈ 1.9, paint ≈ 2.5, hardware ≈ 1.2. Agent uses this to compute installed cost on demand. |
| lead_time_weeks_stock | int | If in stock |
| lead_time_weeks_mto | int | Made-to-order |
| moq | int | Min order qty (1 for most things) |
| image_url | str | Placeholder; replace with real image URLs |
| **Carbon attrs** | | |
| embodied_carbon_kgco2e_per_unit | float | A1-A3 cradle-to-gate |
| carbon_source | str | EPD reference, ICE v3.0 generic, or "estimated" |
| **Compliance attrs** | | |
| slip_rating | str | P0–P5 (flooring only), null otherwise |
| fire_group | str | "Group 1/2/3" for linings, null otherwise |
| accessibility_AS1428 | enum | Yes / No / NA |
| ncc_notes | str | Free text |

## 3. `ffe_schedule` (per-project)

The familiar architect's spreadsheet. One row per item specified for a project. ~100 rows for the residential build (24 apartments across 2 unit types).

| Column | Type | Notes |
|---|---|---|
| item_id | str (PK) | `RES-1B-LR-LGT-001` |
| project_id | str (FK) | |
| unit_type | str | "1B" / "2B" / "Common" |
| room | enum | Living / Kitchen / Bath / Ensuite / Powder / Bed-1 / Bed-2 / Bed-3 / Entry / Balcony / Apartment (covers-all, e.g. paint) / Lobby / Corridor / Mailroom |
| category | enum | Same enum as products |
| product_id | str (FK) | Links to approved catalog |
| finish_specified | str | One of the finishes_available |
| qty_per_unit | int | |
| total_qty | int | qty_per_unit × number_of_units |
| total_cost_aud_materials | float | total_qty × unit_cost_aud_materials. Materials trade price only — see Cost basis section below. |
| status | enum | Specified / Tendered / Approved / Ordered / Delivered / Installed |
| install_date_required | date | |
| notes | str | |

## 4. `project_meta`

YAML, one per project.

```yaml
project_id: RES-LYG-2026
name: Lygon Court Apartments
type: Residential apartment fit-out
client: (fictional)
location: Carlton, Melbourne VIC
units: 24
unit_types:
  - id: 1B
    count: 16
    area_m2: 52
  - id: 2B
    count: 8
    area_m2: 78
practical_completion: 2026-11-30
ffe_install_start: 2026-09-15
embodied_carbon_target_kgco2e_per_m2: 600
architect: Studio Albers (fictional)
builder: Fenton Construction (fictional)
```

## 5. `compliance_rules`

YAML, one file per jurisdiction. Rules are *data*, not code — the agent reads them and applies them via the MCP server's `check_compliance` tool.

```yaml
- rule_id: SLIP-WET-001
  source: AS 4586-2013 / NCC Vol 1 Part D3
  jurisdiction: AU
  category: Flooring
  applies_when:
    category: Tiles
    room_in: [Bath, Ensuite, WC, Lobby-external]
  check:
    attribute: slip_rating
    minimum: P3
  severity: blocker
  description: Wet area floor tiles must achieve minimum P3 slip rating.
```

## Cost basis

**All `_aud_materials` fields are materials at trade price only.** This is the standard "specifier's column" in an architect's FF&E schedule — what the architect signs off, before the QS or builder layers everything else on top.

Excluded from materials cost:
- Installation labour (electrician, plumber, tiler, joiner, painter, etc.)
- Substrate works (waterproofing, screeds, framing, noggings)
- Delivery and freight
- Builder margin and preliminaries
- GST
- Design and project management fees
- Site allowances, scaffolding, hoarding, disposal

To compute installed cost per item, the agent multiplies `total_cost_aud_materials × products.labour_multiplier_typical`. To estimate all-in fit-out (incl. builder margin + prelims + GST), apply a further ~1.5–1.7×.

Typical labour multipliers by category (encoded per-product for precision):

| Category | Typical multiplier | Why |
|---|---|---|
| Hardware | 1.2 | Quick carpentry install |
| Appliances | 1.2–1.4 | Electrical/plumbing connection; rangehood ducting higher |
| Window treatments | 1.3 | Mostly install only |
| Lighting | 1.3–1.4 | Sparky labour |
| Joinery (custom) | 1.2 | Quoted price typically includes most install |
| Stone | 1.4 | Template + fab + install; fab priced into product |
| Glazing | 1.3–1.5 | Glazier install |
| Sanitaryware | 1.4–1.6 | Plumbing; concealed cisterns higher |
| Tapware | 1.6–1.7 | Plumbing labour heavy |
| Flooring (timber) | 1.7 | Floorer + finishing |
| Flooring (carpet) | 1.4 | Layer + underlay |
| Tiles | 1.9–2.2 | Tiler + setting bed + grout + waterproofing prep |
| Finishes (paint) | 2.5 | Paint material cheap, labour dominates |

## Why this shape

- **Three normalised tables** (suppliers / products / ffe_schedule) lets the agent answer "what other tapware does this supplier offer?" and "find alternatives in the same category under $X with similar carbon" cheaply.
- **Carbon and compliance attributes live on `products`**, not on schedule rows — they're properties of the item, not the spec. This means a single product update propagates.
- **Compliance rules are data** — adding a new NCC rule means editing YAML, not the agent. The agent's MCP tool just walks the rules and reports.
- **Project metadata captured** so the agent can reason about install dates vs lead times (procurement use case) and per-m² carbon (sustainability use case) without the architect repeating themselves.
