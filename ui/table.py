"""Build the on-page catalog-match table from the harvested annotations.

Each annotation label is 'Item — Catalog match'. We split it, then enrich with
real product code / supplier / cost by matching the catalog-match text against the
rows find_products actually returned during the run.
"""
from __future__ import annotations

import re

HEADERS = ["#", "Item", "Confidence", "Catalog match", "Code", "Supplier", "Cost (materials, AUD)"]

_SPLIT = re.compile(r"\s+[—–\-]\s+", flags=re.UNICODE)
_LEADING_NUM = re.compile(r"^\s*\d+[.)]\s*")


def _split_label(label: str) -> tuple[str, str]:
    clean = _LEADING_NUM.sub("", str(label)).strip()
    parts = _SPLIT.split(clean, maxsplit=1)
    item = parts[0].strip()
    match = parts[1].strip() if len(parts) > 1 else ""
    return item, match


def _index_rows(find_rows: list[dict]) -> list[tuple[str, dict]]:
    seen: dict[str, dict] = {}
    for r in find_rows:
        name = str(r.get("name") or "").strip()
        if name:
            seen.setdefault(name.lower(), r)
    # Longest names first so the most specific match wins.
    return sorted(seen.items(), key=lambda kv: -len(kv[0]))


def _enrich(match_text: str, indexed: list[tuple[str, dict]]) -> dict | None:
    if not match_text:
        return None
    hay = match_text.lower()
    for name_lower, row in indexed:
        if name_lower in hay or hay in name_lower:
            return row
    return None


def _fmt_cost(value) -> str:
    try:
        return f"${float(value):,.0f}"
    except (TypeError, ValueError):
        return ""


def build_table(annotations: list[dict] | None, find_rows: list[dict]) -> list[list[str]]:
    if not annotations:
        return []
    indexed = _index_rows(find_rows or [])
    rows: list[list[str]] = []
    for i, ann in enumerate(annotations, start=1):
        item, match = _split_label(ann.get("label", ""))
        conf = str(ann.get("confidence", "")).lower()
        row = _enrich(match, indexed)
        code = str(row.get("product_id")) if row else ""
        supplier = str(row.get("supplier_name") or "") if row else ""
        cost = _fmt_cost(row.get("unit_cost_aud_materials")) if row else ""
        rows.append([str(i), item, conf, match, code, supplier, cost])
    return rows
