-- cora-ffe Postgres schema
-- Run automatically by docker-compose via /docker-entrypoint-initdb.d/

CREATE TABLE IF NOT EXISTS suppliers (
    supplier_id      TEXT PRIMARY KEY,
    name             TEXT NOT NULL,
    category_primary TEXT,
    contact_name     TEXT,
    contact_email    TEXT,
    contact_phone    TEXT,
    city             TEXT,
    website          TEXT,
    notes            TEXT
);

CREATE TABLE IF NOT EXISTS products (
    product_id                       TEXT PRIMARY KEY,
    supplier_id                      TEXT REFERENCES suppliers(supplier_id),
    product_code                     TEXT,
    name                             TEXT NOT NULL,
    category                         TEXT,
    description                      TEXT,
    finishes_available               TEXT,
    dimensions_mm                    TEXT,
    weight_kg                        TEXT,
    unit_cost_aud_materials          NUMERIC(12,2),
    labour_multiplier_typical        NUMERIC(4,2),
    lead_time_weeks_stock            TEXT,
    lead_time_weeks_mto              INTEGER,
    moq                              INTEGER,
    image_url                        TEXT,
    embodied_carbon_kgco2e_per_unit  NUMERIC(10,2),
    carbon_source                    TEXT,
    slip_rating                      TEXT,
    fire_group                       TEXT,
    accessibility_as1428             TEXT,
    ncc_notes                        TEXT
);

CREATE TABLE IF NOT EXISTS projects (
    project_id                            TEXT PRIMARY KEY,
    name                                  TEXT NOT NULL,
    type                                  TEXT,
    client                                TEXT,
    location                              JSONB,
    ncc_classification                    TEXT,
    area_m2_total                         NUMERIC,
    practical_completion                  DATE,
    ffe_install_start                     DATE,
    ffe_install_end                       DATE,
    embodied_carbon_target_kgco2e_per_m2  NUMERIC,
    budget_aud_materials                  NUMERIC(14,2),
    contingency_aud_materials             NUMERIC(14,2),
    notes                                 TEXT,
    meta_json                             JSONB  -- full original YAML for flexibility
);

CREATE TABLE IF NOT EXISTS ffe_schedule (
    item_id                       TEXT PRIMARY KEY,
    project_id                    TEXT REFERENCES projects(project_id),
    unit_type                     TEXT,
    room                          TEXT,
    category                      TEXT,
    product_id                    TEXT REFERENCES products(product_id),
    finish_specified              TEXT,
    qty_per_unit                  NUMERIC,
    total_qty                     NUMERIC,
    total_cost_aud_materials      NUMERIC(14,2),
    status                        TEXT,
    install_date_required         DATE,
    notes                         TEXT
);

CREATE TABLE IF NOT EXISTS compliance_rules (
    rule_id        TEXT PRIMARY KEY,
    source         TEXT,
    jurisdiction   TEXT,
    category       TEXT,
    applies_when   JSONB,
    check_logic    JSONB,
    severity       TEXT,
    description    TEXT
);

-- Indexes
CREATE INDEX IF NOT EXISTS idx_ffe_project   ON ffe_schedule(project_id);
CREATE INDEX IF NOT EXISTS idx_ffe_room      ON ffe_schedule(room);
CREATE INDEX IF NOT EXISTS idx_ffe_category  ON ffe_schedule(category);
CREATE INDEX IF NOT EXISTS idx_ffe_unit_type ON ffe_schedule(unit_type);
CREATE INDEX IF NOT EXISTS idx_ffe_product   ON ffe_schedule(product_id);
CREATE INDEX IF NOT EXISTS idx_products_category ON products(category);
CREATE INDEX IF NOT EXISTS idx_products_supplier ON products(supplier_id);

-- Enriched view joining FF&E rows to products and suppliers — the agent's primary read surface
CREATE OR REPLACE VIEW v_ffe_enriched AS
SELECT
    f.item_id,
    f.project_id,
    f.unit_type,
    f.room,
    f.category,
    f.product_id,
    f.finish_specified,
    f.qty_per_unit,
    f.total_qty,
    f.total_cost_aud_materials,
    f.status,
    f.install_date_required,
    f.notes,
    p.name                            AS product_name,
    p.category                        AS product_category,
    p.description                     AS product_description,
    p.finishes_available              AS product_finishes,
    p.unit_cost_aud_materials         AS product_unit_cost,
    p.labour_multiplier_typical,
    p.embodied_carbon_kgco2e_per_unit,
    p.slip_rating,
    p.fire_group,
    p.accessibility_as1428,
    p.ncc_notes                       AS product_ncc_notes,
    p.lead_time_weeks_stock,
    p.lead_time_weeks_mto,
    p.image_url                       AS product_image_url,
    s.supplier_id,
    s.name                            AS supplier_name,
    s.contact_email                   AS supplier_email,
    s.contact_phone                   AS supplier_phone
FROM ffe_schedule f
LEFT JOIN products p  ON f.product_id  = p.product_id
LEFT JOIN suppliers s ON p.supplier_id = s.supplier_id;
