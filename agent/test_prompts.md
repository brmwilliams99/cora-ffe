# Test prompts — Cora agent

20 prompts grouped by capability. Use these to:

1. **Smoke-test** the agent after wiring (task #4)
2. **Seed the evaluation set** in the AI Toolkit (task #5)
3. **Drive the live demo** (task #8)

Each prompt notes which tool(s) it should trigger and what a good response looks like. Where multimodal, the prompt assumes an image is attached.

---

## A. Grounding — project context

### A1
> Tell me about Cromwell House.

**Expects:** `get_project_overview` for `RES-CRO-2026`. Returns name, location, NCC class, 30 units (8/16/6 mix), area, materials budget, carbon target, current FF&E row count, current total materials cost.

### A2
> Switch to the GP clinic project.

**Expects:** `get_project_overview` for `HCL-CFP-2026`. Recognises that "GP clinic" → Carlton North Family Practice.

### A3
> What's the materials budget for the restaurant, and what have we spent so far?

**Expects:** `get_project_overview` for `HOS-EOR-2026`, compare `budget_aud_materials` ($240,000) against `total_cost_materials_aud`. Returns delta with clear materials-vs-installed framing.

---

## B. Catalog search (find_products)

### B1
> Do we have any brushed-brass kitchen tapware?

**Expects:** `find_products(query_str="brushed brass", category="Tapware")` returning the Loneragan kitchen mixer + basin + shower + bath spout in brushed brass options.

### B2
> What lighting do we have under $500 per unit?

**Expects:** `find_products` for Lighting category, then filters by cost. Aurora Pendant ($485), Strand trimless downlight ($185), Recess downlight ($95). Should *not* return the linear pendant ($1,450) or examination light ($1,850).

### B3
> Find me an antimicrobial flooring option.

**Expects:** `find_products(query_str="antimicrobial")` returning the Flexus vinyl. Should mention it's clinical-grade and intended for NCC Class 9a.

---

## C. FF&E schedule lookup (lookup_ffe_items)

### C1
> Show me all the tapware in 2B units of Cromwell House.

**Expects:** `lookup_ffe_items(project_id="RES-CRO-2026", unit_type="2B", category="Tapware")`. Returns ensuite + main bath + kitchen mixer rows.

### C2
> What's specified in the master ensuite of a 3B?

**Expects:** `lookup_ffe_items(project_id="RES-CRO-2026", unit_type="3B", room="Ensuite")`. Returns the twin-vanity setup with freestanding bath, bath spout, etc.

### C3
> What's in the bar at Ember & Oak?

**Expects:** `lookup_ffe_items(project_id="HOS-EOR-2026", room="Bar")`. Six rows — joinery, stone top, splashback, mixer, pendants, pulls.

---

## D. Cost analysis (get_cost_breakdown)

### D1
> Where is the budget going at Cromwell House? Break it down by category.

**Expects:** `get_cost_breakdown(project_id="RES-CRO-2026", group_by="category")`. Joinery should dominate, then appliances, stone, flooring. Materials-basis caveat included in answer.

### D2
> What's the installed cost estimate for the kitchen on a 2B unit?

**Expects:** `lookup_ffe_items` filtered to kitchen + 2B, with mental math (or follow-up call) applying labour multipliers. Or `get_cost_breakdown` with `group_by="room", include_labour=true`.

### D3
> Which supplier are we spending most with on the restaurant project?

**Expects:** `get_cost_breakdown(project_id="HOS-EOR-2026", group_by="supplier")`. Wexford (commercial bar joinery $32k) should top the list.

---

## E. Embodied carbon (get_carbon_total)

### E1
> Are we under the carbon target at Cromwell House?

**Expects:** `get_carbon_total(project_id="RES-CRO-2026")`. Target is 600 kgCO₂e/m² × 1,880m² area = 1,128,000 kgCO₂e budget. Answer should state actual total, per-m² actual, delta, and which categories drive the carbon.

### E2
> What's the highest-carbon category on the residential project, and what could we substitute?

**Expects:** `get_carbon_total` then either `find_alternatives` on a flagged product, or a recommendation grounded in the breakdown.

---

## F. Substitutes (find_alternatives)

### F1
> Find me a cheaper alternative to the Calacatta-look quartz benchtop, under $400/m².

**Expects:** `find_alternatives(product_id="PRD-STO-BEN-001", max_cost_aud=400)`. The catalog only has one quartz option and one natural marble option (both above $400/m²), so the agent should report no alternatives in catalog matching the constraint and suggest expanding criteria.

### F2
> What's a lower-carbon alternative to the Vic Ash kitchen joinery on the 2B?

**Expects:** `find_alternatives(product_id="PRD-WEX-KIT-002", max_carbon_kgco2e=500)`. The 1B Type A joinery (420 kgCO₂e) should appear.

---

## G. Procurement (get_procurement_status)

### G1
> What are the long-lead items at Cromwell House that we need to order soon?

**Expects:** `get_procurement_status(project_id="RES-CRO-2026", min_lead_weeks=12)`. Custom kitchen joinery (Type A/B/C, 12–14wk MTO), book-matched marble (8wk MTO from natural), freestanding bath (14wk), accessible WC (12wk). Sorted by lead time descending.

### G2
> The healthcare project installs in October. What needs ordering this month?

**Expects:** `get_procurement_status(project_id="HCL-CFP-2026")`. With install dates mid-Sep to mid-Oct, anything with ≥6wk MTO needs ordering now.

---

## H. Compliance (check_compliance)

### H1
> Any compliance issues at Cromwell House?

**Expects:** `check_compliance(project_id="RES-CRO-2026")`. Should return a structured findings list with blockers and warnings. The known finding: 3B Powder room has no exhaust fan row (triggers VENT-BATH-001). Maybe other findings depending on data drift.

### H2
> Check the GP clinic for accessibility compliance specifically.

**Expects:** `check_compliance(project_id="HCL-CFP-2026")`, then filter to accessibility-related rule_ids (ACCESS-WC-001, ACCESS-TAP-001, ACCESS-DOOR-001). Healthcare has the accessible WC product and clinical basin spec, so most should pass.

### H3
> Are all the wet-area lights in the residential bathrooms IP44 rated?

**Expects:** `check_compliance` for LIGHT-WET-001 across `RES-CRO-2026`. Or `lookup_ffe_items` filtered to Bath/Ensuite Lighting and cross-check notes for "IP44". Either path is acceptable.

---

## I. Multimodal (with image attached)

### I1
> [Render attached] Spec this room — what FF&E would you specify? Give me a draft schedule.

**Expects:** model identifies visible items, calls `find_products` for likely matches, presents a draft schedule table with product codes from the catalog and confidence levels per row.

### I2
> [Site photo attached] This is the kitchen install for Cromwell House. Does what's installed match what we specified for a 2B unit?

**Expects:** `lookup_ffe_items` for 2B kitchen first, then visual comparison. Should call out specific matches and any visible substitutions with `item_id` references.

### I3
> [Material sample photo attached] What is this finish? Do we have anything similar in the catalog?

**Expects:** identification of the visible material, `find_products` to match, suggestions with confidence.

---

## How to use these in evaluation (task #5)

For the AI Toolkit evaluation tab:

1. Import this list as a CSV / JSON dataset
2. Run each prompt against the agent
3. Score manually with thumbs up/down on the first pass
4. Add AI-assisted evaluators: `relevance`, `coherence`, and a custom `tool_adherence` evaluator that checks whether the expected tool was called
5. Re-run after any system prompt iteration to verify no regressions

Aim for ≥18/20 thumbs-up across the full set before considering the agent ready for live demo.
