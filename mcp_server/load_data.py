"""Load the project's CSV/YAML data into Postgres.

Run after `docker compose up -d` and once the container reports healthy:
    python load_data.py

Idempotent — uses ON CONFLICT DO UPDATE everywhere, safe to re-run.
"""
from __future__ import annotations

import csv
import json
import os
from pathlib import Path

import psycopg
import yaml

from db import get_db_connection

DB_URL = os.environ.get(
    "CORA_DB_URL",
    "postgresql://cora:cora_dev@localhost:5432/cora",
)
DATA_ROOT = Path(__file__).parent.parent


# ----- safe coercion helpers --------------------------------------------------

def safe_numeric(v):
    if v in (None, "", "N/A"):
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def safe_int(v):
    if v in (None, "", "N/A"):
        return None
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def safe_date(v):
    if v in (None, "", "N/A"):
        return None
    return v  # ISO YYYY-MM-DD; Postgres accepts as text


def safe_text(v):
    if v in (None, ""):
        return None
    return v


# ----- loaders ----------------------------------------------------------------

def load_suppliers(conn) -> int:
    path = DATA_ROOT / "catalog" / "suppliers_sample.csv"
    with open(path, newline="") as f:
        rows = list(csv.DictReader(f))
    with conn.cursor() as cur:
        for r in rows:
            cur.execute(
                """
                INSERT INTO suppliers (
                    supplier_id, name, category_primary,
                    contact_name, contact_email, contact_phone,
                    city, website, notes
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (supplier_id) DO UPDATE SET
                    name             = EXCLUDED.name,
                    category_primary = EXCLUDED.category_primary,
                    contact_name     = EXCLUDED.contact_name,
                    contact_email    = EXCLUDED.contact_email,
                    contact_phone    = EXCLUDED.contact_phone,
                    city             = EXCLUDED.city,
                    website          = EXCLUDED.website,
                    notes            = EXCLUDED.notes
                """,
                (
                    r["supplier_id"], r["name"], r["category_primary"],
                    r["contact_name"], r["contact_email"], r["contact_phone"],
                    r["city"], r["website"], r["notes"],
                ),
            )
    print(f"  suppliers       : {len(rows)} rows")
    return len(rows)


def load_products(conn) -> int:
    path = DATA_ROOT / "catalog" / "products_sample.csv"
    with open(path, newline="") as f:
        rows = list(csv.DictReader(f))
    with conn.cursor() as cur:
        for r in rows:
            cur.execute(
                """
                INSERT INTO products (
                    product_id, supplier_id, product_code, name, category,
                    description, finishes_available, dimensions_mm, weight_kg,
                    unit_cost_aud_materials, labour_multiplier_typical,
                    lead_time_weeks_stock, lead_time_weeks_mto, moq, image_url,
                    embodied_carbon_kgco2e_per_unit, carbon_source,
                    slip_rating, fire_group, accessibility_as1428, ncc_notes
                ) VALUES (
                    %s, %s, %s, %s, %s, %s, %s, %s, %s,
                    %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
                )
                ON CONFLICT (product_id) DO UPDATE SET
                    name                            = EXCLUDED.name,
                    category                        = EXCLUDED.category,
                    description                     = EXCLUDED.description,
                    finishes_available              = EXCLUDED.finishes_available,
                    unit_cost_aud_materials         = EXCLUDED.unit_cost_aud_materials,
                    labour_multiplier_typical       = EXCLUDED.labour_multiplier_typical,
                    embodied_carbon_kgco2e_per_unit = EXCLUDED.embodied_carbon_kgco2e_per_unit,
                    ncc_notes                       = EXCLUDED.ncc_notes
                """,
                (
                    r["product_id"], r["supplier_id"], r["product_code"],
                    r["name"], r["category"], r["description"],
                    r["finishes_available"], r["dimensions_mm"], r["weight_kg"],
                    safe_numeric(r["unit_cost_aud_materials"]),
                    safe_numeric(r["labour_multiplier_typical"]),
                    r["lead_time_weeks_stock"],
                    safe_int(r["lead_time_weeks_mto"]),
                    safe_int(r["moq"]),
                    r["image_url"],
                    safe_numeric(r["embodied_carbon_kgco2e_per_unit"]),
                    r["carbon_source"], r["slip_rating"], r["fire_group"],
                    r["accessibility_AS1428"], r["ncc_notes"],
                ),
            )
    print(f"  products        : {len(rows)} rows")
    return len(rows)


def load_project(conn, project_dir: Path) -> tuple[int, int]:
    """Load one project_meta.yaml and its ffe_schedule_sample.csv."""
    meta_path = project_dir / "project_meta.yaml"
    ffe_path = project_dir / "ffe_schedule_sample.csv"
    if not meta_path.exists():
        return (0, 0)

    with open(meta_path) as f:
        meta = yaml.safe_load(f)

    schedule = meta.get("schedule", {}) or {}
    targets = meta.get("targets", {}) or {}

    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO projects (
                project_id, name, type, client, location, ncc_classification,
                area_m2_total, practical_completion, ffe_install_start,
                ffe_install_end, embodied_carbon_target_kgco2e_per_m2,
                budget_aud_materials, contingency_aud_materials, notes, meta_json
            ) VALUES (
                %s, %s, %s, %s, %s::jsonb, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb
            )
            ON CONFLICT (project_id) DO UPDATE SET
                name                                 = EXCLUDED.name,
                type                                 = EXCLUDED.type,
                client                               = EXCLUDED.client,
                location                             = EXCLUDED.location,
                ncc_classification                   = EXCLUDED.ncc_classification,
                area_m2_total                        = EXCLUDED.area_m2_total,
                practical_completion                 = EXCLUDED.practical_completion,
                ffe_install_start                    = EXCLUDED.ffe_install_start,
                ffe_install_end                      = EXCLUDED.ffe_install_end,
                embodied_carbon_target_kgco2e_per_m2 = EXCLUDED.embodied_carbon_target_kgco2e_per_m2,
                budget_aud_materials                 = EXCLUDED.budget_aud_materials,
                contingency_aud_materials            = EXCLUDED.contingency_aud_materials,
                notes                                = EXCLUDED.notes,
                meta_json                            = EXCLUDED.meta_json
            """,
            (
                meta["project_id"], meta["name"], meta.get("type"),
                meta.get("client"),
                json.dumps(meta.get("location", {}) or {}),
                meta.get("ncc_classification"),
                safe_numeric(meta.get("area_m2_total")),
                safe_date(schedule.get("practical_completion")),
                safe_date(schedule.get("ffe_install_start")),
                safe_date(schedule.get("ffe_install_end")),
                safe_numeric(targets.get("embodied_carbon_kgco2e_per_m2")),
                safe_numeric(targets.get("budget_aud_materials")),
                safe_numeric(targets.get("contingency_aud_materials")),
                meta.get("notes"),
                json.dumps(meta, default=str),
            ),
        )

    with open(ffe_path, newline="") as f:
        ffe_rows = list(csv.DictReader(f))
    with conn.cursor() as cur:
        for r in ffe_rows:
            cur.execute(
                """
                INSERT INTO ffe_schedule (
                    item_id, project_id, unit_type, room, category, product_id,
                    finish_specified, qty_per_unit, total_qty,
                    total_cost_aud_materials, status, install_date_required, notes
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (item_id) DO UPDATE SET
                    finish_specified         = EXCLUDED.finish_specified,
                    qty_per_unit             = EXCLUDED.qty_per_unit,
                    total_qty                = EXCLUDED.total_qty,
                    total_cost_aud_materials = EXCLUDED.total_cost_aud_materials,
                    status                   = EXCLUDED.status,
                    install_date_required    = EXCLUDED.install_date_required,
                    notes                    = EXCLUDED.notes
                """,
                (
                    r["item_id"], r["project_id"], r["unit_type"], r["room"],
                    r["category"], r["product_id"], r["finish_specified"],
                    safe_numeric(r["qty_per_unit"]),
                    safe_numeric(r["total_qty"]),
                    safe_numeric(r["total_cost_aud_materials"]),
                    r["status"],
                    safe_date(r["install_date_required"]),
                    r["notes"],
                ),
            )
    print(f"  project {meta['project_id']:<14}: {len(ffe_rows)} FF&E rows")
    return (1, len(ffe_rows))


def load_compliance(conn) -> int:
    path = DATA_ROOT / "compliance" / "aus_rules_sample.yaml"
    with open(path) as f:
        rules = yaml.safe_load(f)
    with conn.cursor() as cur:
        for r in rules:
            cur.execute(
                """
                INSERT INTO compliance_rules (
                    rule_id, source, jurisdiction, category,
                    applies_when, check_logic, severity, description
                ) VALUES (%s, %s, %s, %s, %s::jsonb, %s::jsonb, %s, %s)
                ON CONFLICT (rule_id) DO UPDATE SET
                    source       = EXCLUDED.source,
                    jurisdiction = EXCLUDED.jurisdiction,
                    category     = EXCLUDED.category,
                    applies_when = EXCLUDED.applies_when,
                    check_logic  = EXCLUDED.check_logic,
                    severity     = EXCLUDED.severity,
                    description  = EXCLUDED.description
                """,
                (
                    r["rule_id"], r["source"], r["jurisdiction"], r["category"],
                    json.dumps(r["applies_when"]),
                    json.dumps(r["check"]),
                    r["severity"], r["description"],
                ),
            )
    print(f"  compliance rules: {len(rules)} rows")
    return len(rules)


# ----- entrypoint -------------------------------------------------------------

def main():
    _entra = os.environ.get("PG_USE_ENTRA", "").lower() in ("1", "true", "yes")
    print(f"Connecting to {os.environ.get('PGHOST') if _entra else DB_URL}")
    with get_db_connection(autocommit=False) as conn:
        load_suppliers(conn)
        load_products(conn)
        n_projects = 0
        n_ffe = 0
        for project_dir in sorted((DATA_ROOT / "data").iterdir()):
            if project_dir.is_dir():
                p, f = load_project(conn, project_dir)
                n_projects += p
                n_ffe += f
        load_compliance(conn)
        conn.commit()
    print(f"\nDone. Loaded {n_projects} projects with {n_ffe} FF&E rows total.")


if __name__ == "__main__":
    main()
