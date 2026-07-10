"""MCP server backing the cora-ffe agent.

Exposes 8 tools that query the Postgres-backed FF&E + product + project data.
Run via:
    python server.py            # stdio mode for AI Toolkit
"""
from __future__ import annotations

import base64
import io
import logging
import math
import os
import re
import time
from pathlib import Path
from typing import Any

# Keep the Azure SDK's HTTP logging off stdout so it can't corrupt the MCP
# stdio (JSON-RPC) transport, and quieten request noise.
logging.getLogger("azure").setLevel(logging.WARNING)

import psycopg
from psycopg.rows import dict_row
from db import get_db_connection
from mcp.server.fastmcp import FastMCP, Image
from PIL import Image as PILImage, ImageDraw, ImageFont

DB_URL = os.environ.get(
    "CORA_DB_URL",
    "postgresql://cora:cora_dev@localhost:5432/cora",
)

mcp = FastMCP("cora-ffe")


# ----- DB helpers -------------------------------------------------------------

def db_query(sql: str, params: tuple = ()) -> list[dict]:
    """Run a SELECT, return list of JSON-safe dicts."""
    with get_db_connection(row_factory=dict_row) as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()
    return [{k: _serialize(v) for k, v in r.items()} for r in rows]


def _serialize(v: Any) -> Any:
    """Coerce dates and Decimals to JSON-friendly primitives."""
    if v is None:
        return None
    if hasattr(v, "isoformat"):  # date / datetime
        return v.isoformat()
    # psycopg returns Decimal — cast to float for JSON serialisation
    if v.__class__.__name__ == "Decimal":
        return float(v)
    return v


# ----- Tools ------------------------------------------------------------------

@mcp.tool()
def find_products(
    query_str: str,
    category: str | None = None,
    limit: int = 10,
) -> list[dict]:
    """Search the firm's approved product catalog.

    Use when the user asks "do we have X?", "find me a tap like Y", or
    "what {category} options are available?".

    Matches on the individual words in your query against product name,
    description, supplier, category, and available finishes — so natural
    descriptive phrases work (e.g. "brushed brass gooseneck mixer" finds the
    Loneragan kitchen mixer). Results are ranked by how many of your words match,
    best first. Narrow with the category filter when you can.

    Args:
        query_str: search words — product name, material, finish, supplier, or a
            free description. Words are matched independently, not as one phrase.
        category: optional filter — Tapware, Lighting, Tiles, Sanitaryware,
            Joinery, Stone, Hardware, Window-treatment, Appliances, Flooring,
            Finishes, Glazing, Furniture, Acoustic
        limit: max results (default 10)
    """
    sql = """
        SELECT p.product_id, p.name, p.category, p.description,
               p.finishes_available, p.unit_cost_aud_materials,
               p.labour_multiplier_typical,
               p.embodied_carbon_kgco2e_per_unit,
               p.lead_time_weeks_stock, p.lead_time_weeks_mto,
               p.slip_rating, p.fire_group, p.accessibility_as1428,
               p.ncc_notes, s.name AS supplier_name
        FROM products p
        LEFT JOIN suppliers s ON p.supplier_id = s.supplier_id
    """
    params: list[Any] = []
    if category:
        sql += " WHERE p.category = %s"
        params.append(category)
    rows = db_query(sql, tuple(params))

    # Tokenise the query and rank candidates by how many words match. This makes
    # verbose model queries ("pendant light smoked glass dome") match real
    # products ("Aurora Pendant ... domed glass") without prompt-level coaching.
    stop = {"the", "and", "with", "for", "look", "style", "that", "this",
            "from", "your", "are", "any"}
    tokens = [t for t in re.findall(r"[a-z0-9]+", query_str.lower())
              if len(t) >= 3 and t not in stop]
    if not tokens:
        tokens = [query_str.strip().lower()]

    def match_score(r: dict) -> int:
        haystack = " ".join(
            str(r.get(k) or "") for k in
            ("name", "description", "supplier_name", "category", "finishes_available")
        ).lower()
        return sum(1 for t in tokens if t in haystack)

    ranked = sorted(
        ((match_score(r), r) for r in rows),
        key=lambda sr: (-sr[0], sr[1]["name"]),
    )
    return [r for score, r in ranked if score > 0][:limit]


@mcp.tool()
def lookup_ffe_items(
    project_id: str,
    room: str | None = None,
    unit_type: str | None = None,
    category: str | None = None,
    limit: int = 50,
) -> list[dict]:
    """Get FF&E schedule rows for a project, optionally filtered.

    Args:
        project_id: one of RES-CRO-2026 (Cromwell House residential),
            HOS-EOR-2026 (Ember & Oak hospitality),
            COM-CRL-2026 (Cremorne Lane commercial),
            HCL-CFP-2026 (Carlton North Family Practice healthcare)
        room: filter by room — Bath, Ensuite, Kitchen, Living, Bed-1, Bed-2,
            Bed-3, Powder, Entry, Lobby, Corridor, Mailroom, Bar, Dining,
            Office, Meeting, Reception, Consult, Waiting, Toilet, Clinic
        unit_type: filter by unit type — 1B, 2B, 3B, Common (residential);
            FOH, BOH, Amenities (hospitality); Open-office, Meeting, Breakout,
            Reception, Amenities (commercial); Consult, Common (healthcare)
        category: filter by product category
        limit: max rows (default 50)
    """
    sql = "SELECT * FROM v_ffe_enriched WHERE project_id = %s"
    params: list[Any] = [project_id]
    if room:
        sql += " AND room = %s"
        params.append(room)
    if unit_type:
        sql += " AND unit_type = %s"
        params.append(unit_type)
    if category:
        sql += " AND category = %s"
        params.append(category)
    sql += " ORDER BY unit_type, room, category LIMIT %s"
    params.append(limit)
    return db_query(sql, tuple(params))


@mcp.tool()
def get_project_overview(project_id: str) -> dict:
    """Project metadata plus headline totals (cost, carbon, item count).

    Use at the start of a conversation to ground the agent in project context.
    """
    proj = db_query(
        """
        SELECT project_id, name, type, location, ncc_classification,
               area_m2_total, embodied_carbon_target_kgco2e_per_m2,
               budget_aud_materials, contingency_aud_materials,
               practical_completion, meta_json
        FROM projects WHERE project_id = %s
        """,
        (project_id,),
    )
    if not proj:
        return {"error": f"Project {project_id} not found"}
    p = proj[0]

    totals = db_query(
        """
        SELECT COUNT(*) AS row_count,
               SUM(f.total_cost_aud_materials) AS total_cost_materials,
               SUM(f.total_qty * COALESCE(p.embodied_carbon_kgco2e_per_unit, 0))
                   AS total_carbon_kgco2e
        FROM ffe_schedule f
        LEFT JOIN products p ON f.product_id = p.product_id
        WHERE f.project_id = %s
        """,
        (project_id,),
    )
    t = totals[0] if totals else {}

    return {
        "project_id": p["project_id"],
        "name": p["name"],
        "type": p["type"],
        "location": p["location"],
        "ncc_classification": p["ncc_classification"],
        "area_m2": p["area_m2_total"],
        "practical_completion": p["practical_completion"],
        "ffe_row_count": t.get("row_count", 0),
        "total_cost_materials_aud": t.get("total_cost_materials") or 0,
        "budget_aud_materials": p["budget_aud_materials"],
        "contingency_aud_materials": p["contingency_aud_materials"],
        "total_carbon_kgco2e": t.get("total_carbon_kgco2e") or 0,
        "carbon_target_kgco2e_per_m2": p["embodied_carbon_target_kgco2e_per_m2"],
    }


@mcp.tool()
def get_cost_breakdown(
    project_id: str,
    group_by: str = "category",
    include_labour: bool = False,
) -> dict:
    """Sum costs across a project, grouped by one dimension.

    Args:
        project_id: project to summarise
        group_by: 'category', 'room', 'unit_type', or 'supplier'
        include_labour: when True, multiplies materials by each product's
            labour_multiplier_typical to estimate installed cost
    """
    valid = {"category", "room", "unit_type", "supplier"}
    if group_by not in valid:
        return {"error": f"group_by must be one of {sorted(valid)}"}

    if group_by == "supplier":
        sql = """
            SELECT s.name AS group_key,
                   SUM(f.total_cost_aud_materials) AS materials_cost,
                   SUM(f.total_cost_aud_materials
                       * COALESCE(p.labour_multiplier_typical, 1))
                       AS installed_cost_estimate,
                   COUNT(*) AS row_count
            FROM ffe_schedule f
            LEFT JOIN products p ON f.product_id = p.product_id
            LEFT JOIN suppliers s ON p.supplier_id = s.supplier_id
            WHERE f.project_id = %s
            GROUP BY s.name
            ORDER BY materials_cost DESC NULLS LAST
        """
    else:
        sql = f"""
            SELECT f.{group_by} AS group_key,
                   SUM(f.total_cost_aud_materials) AS materials_cost,
                   SUM(f.total_cost_aud_materials
                       * COALESCE(p.labour_multiplier_typical, 1))
                       AS installed_cost_estimate,
                   COUNT(*) AS row_count
            FROM ffe_schedule f
            LEFT JOIN products p ON f.product_id = p.product_id
            WHERE f.project_id = %s
            GROUP BY f.{group_by}
            ORDER BY materials_cost DESC NULLS LAST
        """
    rows = db_query(sql, (project_id,))

    total_materials = sum((r["materials_cost"] or 0) for r in rows)
    total_installed = sum((r["installed_cost_estimate"] or 0) for r in rows)

    return {
        "project_id": project_id,
        "group_by": group_by,
        "include_labour": include_labour,
        "breakdown": rows,
        "totals": {
            "materials_aud": total_materials,
            "installed_aud_estimate": total_installed if include_labour else None,
        },
    }


@mcp.tool()
def get_carbon_total(project_id: str) -> dict:
    """Total embodied carbon for a project compared to the per-m² target.

    Returns project total kgCO₂e, per-m² actual, per-m² target, and a
    breakdown by category.
    """
    row = db_query(
        """
        SELECT SUM(f.total_qty * COALESCE(p.embodied_carbon_kgco2e_per_unit, 0))
                   AS total_kgco2e,
               MAX(pr.area_m2_total) AS area_m2_total,
               MAX(pr.embodied_carbon_target_kgco2e_per_m2) AS target_per_m2
        FROM ffe_schedule f
        LEFT JOIN products p ON f.product_id = p.product_id
        LEFT JOIN projects pr ON f.project_id = pr.project_id
        WHERE f.project_id = %s
        """,
        (project_id,),
    )
    if not row or row[0]["total_kgco2e"] is None:
        return {"error": f"No data for project {project_id}"}
    r = row[0]

    total = r["total_kgco2e"] or 0
    area = r["area_m2_total"]
    target = r["target_per_m2"]
    per_m2 = (total / area) if area else None
    target_total = (target * area) if (target and area) else None

    breakdown = db_query(
        """
        SELECT f.category,
               SUM(f.total_qty * COALESCE(p.embodied_carbon_kgco2e_per_unit, 0))
                   AS kgco2e
        FROM ffe_schedule f
        LEFT JOIN products p ON f.product_id = p.product_id
        WHERE f.project_id = %s
        GROUP BY f.category
        ORDER BY kgco2e DESC NULLS LAST
        """,
        (project_id,),
    )

    return {
        "project_id": project_id,
        "total_kgco2e": total,
        "per_m2_actual": per_m2,
        "per_m2_target": target,
        "total_kgco2e_target": target_total,
        "delta_to_target_kgco2e": (total - target_total) if target_total is not None else None,
        "under_target": (per_m2 < target) if (per_m2 is not None and target is not None) else None,
        "breakdown_by_category": breakdown,
    }


@mcp.tool()
def find_alternatives(
    product_id: str,
    max_cost_aud: float | None = None,
    max_carbon_kgco2e: float | None = None,
    max_lead_weeks: int | None = None,
    limit: int = 10,
) -> list[dict]:
    """Find substitute products in the same category meeting constraints.

    Use for "find me a cheaper tile", "lower-carbon alternative",
    "what else can we use that ships in 4 weeks?"

    Args:
        product_id: the product to substitute
        max_cost_aud: optional cost ceiling on materials trade price
        max_carbon_kgco2e: optional embodied carbon ceiling per unit
        max_lead_weeks: optional max made-to-order lead time in weeks
        limit: max results
    """
    base = db_query("SELECT category FROM products WHERE product_id = %s", (product_id,))
    if not base:
        return [{"error": f"Product {product_id} not found"}]
    category = base[0]["category"]

    sql = """
        SELECT p.product_id, p.name, p.unit_cost_aud_materials,
               p.embodied_carbon_kgco2e_per_unit, p.finishes_available,
               p.lead_time_weeks_stock, p.lead_time_weeks_mto,
               s.name AS supplier_name
        FROM products p
        LEFT JOIN suppliers s ON p.supplier_id = s.supplier_id
        WHERE p.category = %s AND p.product_id != %s
    """
    params: list[Any] = [category, product_id]
    if max_cost_aud is not None:
        sql += " AND p.unit_cost_aud_materials <= %s"
        params.append(max_cost_aud)
    if max_carbon_kgco2e is not None:
        sql += " AND p.embodied_carbon_kgco2e_per_unit <= %s"
        params.append(max_carbon_kgco2e)
    if max_lead_weeks is not None:
        sql += " AND p.lead_time_weeks_mto <= %s"
        params.append(max_lead_weeks)
    sql += " ORDER BY p.unit_cost_aud_materials NULLS LAST LIMIT %s"
    params.append(limit)
    return db_query(sql, tuple(params))


@mcp.tool()
def get_procurement_status(
    project_id: str,
    min_lead_weeks: int = 8,
) -> list[dict]:
    """FF&E items needing procurement action, sorted by lead time risk.

    Returns items whose made-to-order lead time meets or exceeds the threshold,
    so the project team can prioritise ordering. Useful for "what should
    we order this week?" and "what are the long-lead items?"

    Args:
        project_id: project to check
        min_lead_weeks: items with MTO lead time >= this value are returned
            (default 8 — anything 8 weeks or longer)
    """
    return db_query(
        """
        SELECT f.item_id, f.unit_type, f.room, f.status,
               f.install_date_required, f.notes,
               p.name AS product_name, p.lead_time_weeks_mto,
               p.lead_time_weeks_stock,
               s.name AS supplier_name, s.contact_email, s.contact_phone
        FROM ffe_schedule f
        LEFT JOIN products p ON f.product_id = p.product_id
        LEFT JOIN suppliers s ON p.supplier_id = s.supplier_id
        WHERE f.project_id = %s
          AND p.lead_time_weeks_mto >= %s
        ORDER BY p.lead_time_weeks_mto DESC NULLS LAST,
                 f.install_date_required ASC NULLS LAST
        """,
        (project_id, min_lead_weeks),
    )


@mcp.tool()
def check_compliance(project_id: str) -> dict:
    """Evaluate the project's FF&E against the Aus compliance rule set.

    Returns blockers and warnings with the rows that triggered them.
    Covers slip ratings, fire group, WELS, ventilation aggregation,
    wet-area IP rating, accessibility, low-VOC finishes.
    """
    rules = db_query("SELECT * FROM compliance_rules", ())
    findings: list[dict] = []

    for rule in rules:
        aw = rule["applies_when"] or {}
        ck = rule["check_logic"] or {}

        if "aggregation" in aw:
            findings.extend(_check_aggregation_rule(rule, project_id, aw, ck))
            continue

        # Build candidate filter
        sql = "SELECT * FROM v_ffe_enriched WHERE project_id = %s"
        params: list[Any] = [project_id]
        if "category" in aw:
            sql += " AND (category = %s OR product_category = %s)"
            params.extend([aw["category"], aw["category"]])
        if "room_in" in aw:
            sql += " AND room = ANY(%s)"
            params.append(aw["room_in"])
        if "notes_contains" in aw:
            pat = f"%{aw['notes_contains']}%"
            sql += " AND (notes ILIKE %s OR product_ncc_notes ILIKE %s)"
            params.extend([pat, pat])

        candidates = db_query(sql, tuple(params))
        for row in candidates:
            if not _evaluate_check(row, ck):
                findings.append({
                    "rule_id": rule["rule_id"],
                    "severity": rule["severity"],
                    "source": rule["source"],
                    "description": rule["description"],
                    "item_id": row["item_id"],
                    "room": row["room"],
                    "unit_type": row["unit_type"],
                    "product_name": row["product_name"],
                })

    return {
        "project_id": project_id,
        "findings_count": len(findings),
        "blockers": [f for f in findings if f["severity"] == "blocker"],
        "warnings": [f for f in findings if f["severity"] == "warning"],
    }


# ----- Compliance evaluation helpers ------------------------------------------

def _evaluate_check(row: dict, ck: dict) -> bool:
    """Return True if the row complies with this check."""
    attr = ck.get("attribute")
    if attr is None:
        return True

    # ncc_notes is fuzzy — check both the FF&E row note and the product ncc_notes
    if attr == "ncc_notes":
        haystack = " ".join([
            str(row.get("notes") or ""),
            str(row.get("product_ncc_notes") or ""),
        ]).lower()
        if "contains" in ck:
            return str(ck["contains"]).lower() in haystack
        return True

    actual = row.get(attr.lower())
    if actual is None:
        return False

    if "minimum" in ck:
        # Slip rating P-number compare
        target = str(ck["minimum"])
        actual_s = str(actual)
        if actual_s.startswith("P") and target.startswith("P"):
            try:
                return int(actual_s[1:]) >= int(target[1:])
            except ValueError:
                return False
        # Numeric compare
        try:
            return float(actual) >= float(ck["minimum"])
        except (TypeError, ValueError):
            return False

    if "expected" in ck:
        return str(actual).lower() == str(ck["expected"]).lower()

    if "allowed" in ck:
        return str(actual) in [str(v) for v in ck["allowed"]]

    if "contains" in ck:
        return str(ck["contains"]).lower() in str(actual).lower()

    return True


def _check_aggregation_rule(rule: dict, project_id: str, aw: dict, ck: dict) -> list[dict]:
    """Cross-row rules: e.g. every Bath room needs an Appliances row mentioning AS 1668.2."""
    findings: list[dict] = []
    if aw.get("aggregation") != "every_unit_room":
        return findings

    target_rooms = aw.get("unit_room_categories", [])
    if not target_rooms:
        return findings

    units_with_room = db_query(
        """
        SELECT DISTINCT unit_type, room FROM ffe_schedule
        WHERE project_id = %s AND room = ANY(%s)
        """,
        (project_id, target_rooms),
    )

    req = ck.get("requires_row_with", {}) or {}
    req_category = req.get("category")
    req_notes_contains = req.get("ncc_notes_contains") or req.get("notes_contains")

    for ur in units_with_room:
        sql = """
            SELECT COUNT(*) AS c FROM v_ffe_enriched
            WHERE project_id = %s AND unit_type = %s AND room = %s
        """
        params: list[Any] = [project_id, ur["unit_type"], ur["room"]]
        if req_category:
            sql += " AND (category = %s OR product_category = %s)"
            params.extend([req_category, req_category])
        if req_notes_contains:
            pat = f"%{req_notes_contains}%"
            # Aggregation checks are forgiving — match against row notes,
            # product ncc_notes, product name, and product description so e.g.
            # "rangehood" matches a row whose product is "Concealed Undermount
            # Rangehood 600mm" even when neither notes field mentions the word.
            sql += (" AND (notes ILIKE %s OR product_ncc_notes ILIKE %s"
                    " OR product_name ILIKE %s OR product_description ILIKE %s)")
            params.extend([pat, pat, pat, pat])

        result = db_query(sql, tuple(params))
        if result and result[0]["c"] == 0:
            findings.append({
                "rule_id": rule["rule_id"],
                "severity": rule["severity"],
                "source": rule["source"],
                "description": rule["description"],
                "missing_in": f"{ur['unit_type']} / {ur['room']}",
            })

    return findings


# ----- Image annotation -------------------------------------------------------

PROJECT_ROOT = Path(__file__).parent.parent

# Cache of the most recent detect_objects() result per image path, so
# annotate_image can pull Vision's exact boxes by region id. This keeps the model
# from re-typing (and scrambling) coordinates it already has from Vision.
_last_detection: dict[str, list[dict]] = {}

_CONFIDENCE_COLOURS = {
    "high": (74, 222, 128),    # green
    "medium": (250, 204, 21),  # yellow
    "low": (248, 113, 113),    # red
}

_FONT_CANDIDATES = [
    "/System/Library/Fonts/Helvetica.ttc",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/Library/Fonts/Arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
]


def _load_font(size: int):
    for font_path in _FONT_CANDIDATES:
        try:
            return ImageFont.truetype(font_path, size)
        except (OSError, IOError):
            continue
    return ImageFont.load_default()


# Local Florence-2 grounding service (see florence_test/florence_server.py).
FLORENCE_URL = os.environ.get("FLORENCE_URL", "http://localhost:8900")


def _ground_via_florence(image_path: str, labels: list[str]) -> dict:
    """Ground labels to normalised centres [x, y] via the Florence service.

    Sends the image BYTES (base64), not a path, so it works when Florence runs in
    a separate container/host from the caller (the cloud deployment) as well as
    locally. Returns {label: [x, y] or None}, or {} if the service is unreachable.
    Failures are logged (not silently swallowed) and retried a few times so a cold
    Florence has time to wake.
    """
    if not labels:
        return {}
    import requests
    import urllib3
    urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

    log = logging.getLogger("cora")
    try:
        data = base64.b64encode(Path(image_path).read_bytes()).decode("ascii")
    except Exception as exc:
        log.error("florence: cannot read image %s: %r", image_path, exc)
        return {}

    url = f"{FLORENCE_URL}/ground"
    payload = {"image_b64": data, "labels": labels}
    last = None
    for attempt in range(3):
        try:
            # verify=False: the Azure-internal ingress cert isn't in the trust store;
            # this is an env-internal call, so skipping verification is fine.
            resp = requests.post(url, json=payload, timeout=180, verify=False)
            resp.raise_for_status()
            return resp.json().get("results", {}) or {}
        except Exception as exc:
            last = exc
            log.warning("florence ground attempt %d/3 failed (url=%s): %r",
                        attempt + 1, url, exc)
            time.sleep(2)
    log.error("florence grounding gave up after retries: %r", last)
    return {}


def _declutter(centres: list[list[float]], min_dist: float) -> None:
    """Nudge overlapping pin centres apart in place so stacked pins stay readable."""
    for _ in range(40):
        moved = False
        for i in range(len(centres)):
            for j in range(i + 1, len(centres)):
                dx = centres[j][0] - centres[i][0]
                dy = centres[j][1] - centres[i][1]
                d = math.hypot(dx, dy)
                if d < min_dist:
                    if d == 0:
                        dx, dy, d = 1.0, 0.0, 1.0
                    push = (min_dist - d) / 2 + 1
                    ux, uy = dx / d, dy / d
                    centres[i][0] -= ux * push
                    centres[i][1] -= uy * push
                    centres[j][0] += ux * push
                    centres[j][1] += uy * push
                    moved = True
        if not moved:
            break


# Florence-2 is the authoritative locator for OBJECTS. We take the object words
# at the start of a label (before "— catalog match"), strip any leading numbering,
# and ground that. Surface FINISHES (floor, wall, splashback, etc.) are skipped —
# Florence can't ground them — and fall back to the caller's point.
_FINISH_HINTS = ("floor", "wall", "ceiling", "paint", "splashback",
                 "cove", "plaster", "render", "glazing")

# Trade terms the open-vocabulary detector doesn't know, mapped to words it does.
# Applied to the grounding query only (the label/legend keep the trade term).
_FLORENCE_SYNONYMS = {
    "joinery": "cabinet", "cabinetry": "cabinet", "benchtop": "countertop",
    "cooktop": "stovetop", "tap": "faucet", "mixer": "faucet",
    "rangehood": "range hood", "vanity": "bathroom cabinet", "wc": "toilet",
    "splashback": "backsplash", "pendant": "pendant light",
    "downlight": "ceiling light", "joinery unit": "cabinet",
}


def _florence_query(phrase: str) -> str:
    """Rewrite a trade phrase into words the detector is more likely to know."""
    p = phrase.lower().strip()
    if p in _FLORENCE_SYNONYMS:
        return _FLORENCE_SYNONYMS[p]
    return " ".join(_FLORENCE_SYNONYMS.get(w, w) for w in p.split())


def _resolve_image(image_path: str) -> Path:
    path = Path(image_path)
    if not path.is_absolute():
        path = PROJECT_ROOT / image_path
    if not path.exists():
        raise FileNotFoundError(
            f"Image not found at '{path}'. Use the exact path the user provided."
        )
    return path


def _query_phrase(lbl: str) -> str:
    head = re.split(r"\s+[—–-]\s+", str(lbl), maxsplit=1)[0]
    head = re.sub(r"^\s*\d+[.)]\s*", "", head)   # drop leading "1. "
    return head.split(",")[0].strip()             # drop trailing descriptors


def _is_finish(phrase: str) -> bool:
    p = phrase.lower()
    return any(h in p for h in _FINISH_HINTS)


def compute_pins(image_path: str, annotations: list[dict]) -> dict:
    """Ground each annotation to a normalised pin centre. No drawing.

    This is the slow half (it calls Florence) and is meant to run once. The UI
    then renders an editable overlay from the result, so moving or deleting pins
    never re-grounds.

    Returns ``{"width", "height", "pins": [{"label", "confidence", "x", "y"}]}``
    where x, y are 0-1 image fractions. Florence grounds objects; finishes and
    misses fall back to the caller's ``point`` (or image centre). Overlapping
    pins are nudged apart so the initial layout reads cleanly.
    """
    path = _resolve_image(image_path)
    img = PILImage.open(path)
    width, height = img.size
    pin_r = max(16, int(min(width, height) / 30))

    queries: dict[str, str] = {}
    for a in annotations:
        lbl = str(a.get("label", ""))
        ph = _query_phrase(lbl)
        if ph and not _is_finish(ph):
            queries[lbl] = _florence_query(ph)   # trade term -> detector-friendly
    grounded = _ground_via_florence(str(path), sorted(set(queries.values())))

    centres: list[list[float]] = []
    for ann in annotations:
        label = str(ann.get("label", ""))
        pt = grounded.get(queries.get(label))            # Florence (objects)
        if not pt:
            pt = ann.get("point")                        # caller point (finishes / misses)
        if not pt:
            bb = ann.get("bbox")
            if bb:
                pt = [(float(bb[0]) + float(bb[2])) / 2, (float(bb[1]) + float(bb[3])) / 2]
            else:
                pt = [0.5, 0.5]
        centres.append([float(pt[0]) * width, float(pt[1]) * height])

    _declutter(centres, min_dist=pin_r * 2.2)

    pins: list[dict] = []
    for ann, (cx, cy) in zip(annotations, centres):
        pins.append({
            "label": str(ann.get("label", "")),
            "confidence": str(ann.get("confidence", "medium")).lower(),
            "x": round(min(max(cx / width, 0.0), 1.0), 4),
            "y": round(min(max(cy / height, 0.0), 1.0), 4),
        })
    return {"width": width, "height": height, "pins": pins}


def render_pins(image_path: str, pins: list[dict], out_path: str | None = None) -> str:
    """Draw numbered pins + a legend from explicit pin positions and save a PNG.

    Positions are taken as given (no grounding, no de-collision) so a user's
    edits are honoured exactly. ``pins`` is the list compute_pins returns,
    optionally edited: each is ``{"label", "confidence", "x", "y"}`` with x, y in
    0-1 fractions. Pins are numbered 1..N in list order. Returns the saved path.
    """
    path = _resolve_image(image_path)
    img = PILImage.open(path).convert("RGB")
    width, height = img.size
    draw = ImageDraw.Draw(img)
    pin_r = max(16, int(min(width, height) / 30))
    pin_font = _load_font(int(pin_r * 1.1))

    centres = [[float(p.get("x", 0.5)) * width, float(p.get("y", 0.5)) * height] for p in pins]
    colours = [
        _CONFIDENCE_COLOURS.get(str(p.get("confidence", "medium")).lower(),
                                _CONFIDENCE_COLOURS["medium"])
        for p in pins
    ]

    for index, ((cxf, cyf), colour) in enumerate(zip(centres, colours), start=1):
        cx = max(pin_r, min(width - pin_r, int(cxf)))
        cy = max(pin_r, min(height - pin_r, int(cyf)))
        draw.ellipse(
            [cx - pin_r, cy - pin_r, cx + pin_r, cy + pin_r],
            fill=colour, outline=(30, 30, 30), width=3,
        )
        tag = str(index)
        try:
            tb = draw.textbbox((0, 0), tag, font=pin_font)
            tw, th = tb[2] - tb[0], tb[3] - tb[1]
        except AttributeError:
            tw, th = draw.textsize(tag, font=pin_font)
        draw.text((cx - tw // 2, cy - th // 2 - int(th * 0.2)), tag, fill=(20, 20, 20), font=pin_font)

    # Structured legend panel to the right: visual item (black) and catalog match
    # (blue, prefixed →) on separate lines. Text wraps and the canvas sizes to fit.
    item_colour = (25, 25, 25)
    match_colour = (28, 92, 150)

    def _clean_label(lbl: str) -> str:
        return re.sub(r"^\s*\d+[.)]\s*", "", str(lbl)).strip()

    def _split_match(lbl: str) -> tuple[str, str | None]:
        parts = re.split(r"\s+[—–-]\s+", lbl, maxsplit=1)
        return parts[0].strip(), (parts[1].strip() if len(parts) > 1 else None)

    margin = max(22, int(min(width, height) / 36))
    panel_w = max(560, int(width * 0.46))
    title_font = _load_font(max(22, int(min(width, height) / 30)))
    entry_font = _load_font(max(18, int(min(width, height) / 34)))
    efs = getattr(entry_font, "size", 20)
    tfs = getattr(title_font, "size", 26)
    line_h = int(efs * 1.4)
    swatch = int(efs * 1.0)
    item_x = swatch + 16
    match_x = item_x + int(efs * 0.9)

    scratch = ImageDraw.Draw(PILImage.new("RGB", (8, 8)))

    def _wrap(text: str, x_offset: int) -> list[str]:
        max_w = panel_w - margin - x_offset - margin
        lines, cur = [], ""
        for word in text.split():
            trial = (cur + " " + word).strip()
            if not cur or scratch.textlength(trial, font=entry_font) <= max_w:
                cur = trial
            else:
                lines.append(cur)
                cur = word
        if cur:
            lines.append(cur)
        return lines or [""]

    laid = []
    for i, p in enumerate(pins):
        item, match = _split_match(_clean_label(p.get("label", "")))
        conf = str(p.get("confidence", "medium")).lower()
        item_lines = _wrap(f"{i + 1}. {item}  ({conf})", item_x)
        match_lines = _wrap(f"→ {match}", match_x) if match else []
        laid.append((conf, item_lines, match_lines))

    title_h = int(tfs * 1.6)
    legend_h = margin + title_h
    for _, il, ml in laid:
        legend_h += max(swatch, (len(il) + len(ml)) * line_h) + int(line_h * 0.5)
    legend_h += margin

    canvas = PILImage.new("RGB", (width + panel_w, max(height, legend_h)), (255, 255, 255))
    canvas.paste(img, (0, 0))
    ldraw = ImageDraw.Draw(canvas)

    lx = width + margin
    ldraw.text((lx, margin), "Legend", fill=(20, 20, 20), font=title_font)

    ry = margin + title_h
    for conf, il, ml in laid:
        colour = _CONFIDENCE_COLOURS.get(conf, _CONFIDENCE_COLOURS["medium"])
        ldraw.rectangle([lx, ry, lx + swatch, ry + swatch], fill=colour, outline=(120, 120, 120))
        ty = ry
        for ln in il:
            ldraw.text((lx + item_x, ty), ln, fill=item_colour, font=entry_font)
            ty += line_h
        for ln in ml:
            ldraw.text((lx + match_x, ty), ln, fill=match_colour, font=entry_font)
            ty += line_h
        ry += max(swatch, (len(il) + len(ml)) * line_h) + int(line_h * 0.5)

    out = Path(out_path) if out_path else path.with_name(f"{path.stem}_annotated.png")
    canvas.save(out, format="PNG", optimize=True)
    return str(out)


@mcp.tool()
def annotate_image(image_path: str, annotations: list[dict]) -> str:
    """Mark identified items on an image with numbered pins and a legend.

    Use this AFTER you have identified items in a user-uploaded image. Draws a
    numbered pin at each item's approximate location and a legend panel listing
    each number, the item, and its catalog match. Pins (not boxes) are used
    deliberately — a pin marks roughly where an item is without implying a
    precise outline, so an approximate location reads cleanly.

    IMPORTANT: a drag-and-dropped image is given to you as vision input, not as a
    file path — you do not know its real disk location, so do NOT guess a path
    like /mnt/data/0.png. Use the exact file path the user gives you in their
    message. If they have not given one, ask for it before calling this tool.

    Returns a short text message with the path to the saved image.

    Args:
        image_path: The full path to the source image, as provided by the user.
            Absolute paths are used as-is; a relative path resolves from project root.
        annotations: List of items to mark. Each item is a dict:
            - label (str): item name plus catalog match, e.g.
              "Pendant light — Aurora Pendant 300mm". Start the label with the
              plain object word (pendant, tap, sofa, oven, basin, mirror...) — the
              vision grounder uses it to locate the item, so a clear object word
              up front gives the most accurate pin.
            - confidence (str): "high", "medium", or "low" — sets the pin colour
            - point (list[float], OPTIONAL): [x, y] as fractions of image
              dimensions. Only supply for surface finishes the grounder can't find.
    """
    data = compute_pins(image_path, annotations)
    out = render_pins(image_path, data["pins"])
    return (
        f"Annotated image (with legend) saved to: {out}\n"
        f"({len(data['pins'])} item(s) marked; green = high, yellow = medium, "
        f"red = low confidence.) Open this file to view it."
    )


# ----- Azure AI Vision object detection ---------------------------------------

def _norm_box(bb, w: int, h: int) -> list[float]:
    """Convert an Azure Vision pixel bounding box to normalised [x1,y1,x2,y2]."""
    x = getattr(bb, "x", 0)
    y = getattr(bb, "y", 0)
    bw = getattr(bb, "width", 0)
    bh = getattr(bb, "height", 0)
    w = w or 1
    h = h or 1
    return [
        round(x / w, 4), round(y / h, 4),
        round((x + bw) / w, 4), round((y + bh) / h, 4),
    ]


@mcp.tool()
def detect_objects(image_path: str) -> list[dict]:
    """Detect objects and regions in an image using Azure AI Vision.

    Azure AI Vision is a purpose-built computer-vision model that localises
    discrete objects (furniture, fixtures, appliances) far more accurately than
    you can by estimating coordinates yourself. Call this BEFORE annotate_image
    to get precise bounding boxes, then map each detected region to the firm's
    catalog with find_products and pass the boxes on to annotate_image.

    It returns generic labels ("chair", "sink", "potted plant") and short dense
    captions ("a wooden kitchen cabinet"), not trade-specific names — you do the
    FF&E identification and catalog matching. It detects discrete OBJECTS, not
    surface finishes: it will box furniture/fixtures/appliances well but not
    flooring, wall finishes, tile, or cove lighting. For those, estimate the
    bbox yourself as before.

    Args:
        image_path: full path to the image, as provided by the user.

    Returns a list of detected regions, each a dict:
        - label (str): generic object tag or dense caption text
        - confidence (float): 0-1
        - bbox (list[float]): [x1, y1, x2, y2] normalised 0-1 (feeds annotate_image)
        - source (str): "object" or "caption"
    """
    path = Path(image_path)
    if not path.is_absolute():
        path = PROJECT_ROOT / image_path
    if not path.exists():
        raise FileNotFoundError(
            f"Image not found at '{path}'. Use the exact path the user provided."
        )

    endpoint = os.environ.get("AZURE_VISION_ENDPOINT")
    key = os.environ.get("AZURE_VISION_KEY")
    if not endpoint or not key:
        raise RuntimeError(
            "Azure AI Vision is not configured. Set AZURE_VISION_ENDPOINT and "
            "AZURE_VISION_KEY in the MCP server env. See docs/azure_vision_setup.md."
        )

    try:
        from azure.ai.vision.imageanalysis import ImageAnalysisClient
        from azure.ai.vision.imageanalysis.models import VisualFeatures
        from azure.core.credentials import AzureKeyCredential
    except ImportError as e:
        raise RuntimeError(
            "azure-ai-vision-imageanalysis is not installed. "
            "Run: pip install -r requirements.txt"
        ) from e

    client = ImageAnalysisClient(endpoint=endpoint, credential=AzureKeyCredential(key))
    with open(path, "rb") as f:
        image_data = f.read()
    result = client.analyze(
        image_data=image_data,
        visual_features=[VisualFeatures.OBJECTS, VisualFeatures.DENSE_CAPTIONS],
    )

    meta = getattr(result, "metadata", None)
    w = getattr(meta, "width", 0)
    h = getattr(meta, "height", 0)

    regions: list[dict] = []

    objects = getattr(result, "objects", None)
    if objects is not None:
        for obj in objects.list:
            tags = getattr(obj, "tags", None) or []
            tag = tags[0] if tags else None
            regions.append({
                "label": getattr(tag, "name", "object") if tag else "object",
                "confidence": round(getattr(tag, "confidence", 0.0), 3) if tag else None,
                "bbox": _norm_box(obj.bounding_box, w, h),
                "source": "object",
            })

    captions = getattr(result, "dense_captions", None)
    if captions is not None:
        for cap in captions.list:
            box = _norm_box(cap.bounding_box, w, h)
            # Skip the near-full-frame caption (Vision's overall image description).
            if (box[2] - box[0]) * (box[3] - box[1]) > 0.85:
                continue
            regions.append({
                "label": cap.text,
                "confidence": round(getattr(cap, "confidence", 0.0), 3),
                "bbox": box,
                "source": "caption",
            })

    for idx, r in enumerate(regions):
        r["id"] = idx
    _last_detection[str(path)] = regions
    return regions


# ----- Entrypoint -------------------------------------------------------------

if __name__ == "__main__":
    mcp.run()
