"""Apply the SQL schema (mcp_server/sql/init.sql) to Postgres.

Connection is handled by db.get_db_connection — an Entra token when PG_USE_ENTRA
is set (your az login when seeding, the managed identity in the cloud), otherwise
CORA_DB_URL for local docker. Idempotent.

Run:  python apply_schema.py [path/to/init.sql]
"""
from __future__ import annotations

import sys
from pathlib import Path

from db import get_db_connection

sql_path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent / "sql" / "init.sql"
sql = sql_path.read_text()
# drop full-line comments, then run each ';'-terminated statement (no $$ in this file)
body = "\n".join(l for l in sql.splitlines() if not l.strip().startswith("--"))
stmts = [s.strip() for s in body.split(";") if s.strip()]
with get_db_connection(autocommit=True) as conn:
    for st in stmts:
        conn.execute(st)
print(f"schema applied ({len(stmts)} statements)")
