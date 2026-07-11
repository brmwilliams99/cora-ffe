#!/usr/bin/env bash
# One-time database setup after ./scripts/deploy.sh - the steps a template cannot
# do, because they happen inside Postgres, not in Azure Resource Manager:
#
#   1. allow this machine's IP through the server firewall (removed at the end)
#   2. create the managed identity's DB login role (pgaadauth_create_principal -
#      run against the `postgres` maintenance database; roles are cluster-wide)
#   3. apply the schema and load the demo catalogue (as you, the Entra admin)
#   4. grant the app identity access to the seeded tables
#
# Passwordless throughout: every connection authenticates with an Entra token
# from your az login. No database password exists.
#
#   RG=rg-cora-sample ./scripts/seed-db.sh
#
# Prereqs: az login (same user who ran deploy.sh), python3.
set -euo pipefail

RG="${RG:-rg-cora-sample}"
DEPLOYMENT_NAME="cora-sample"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

command -v az >/dev/null || { echo "ERROR: Azure CLI (az) not found"; exit 1; }
command -v python3 >/dev/null || { echo "ERROR: python3 not found"; exit 1; }
az account show >/dev/null 2>&1 || { echo "ERROR: not logged in. Run: az login"; exit 1; }

# ---------- read everything from the deployment outputs; nothing hardcoded ----------
outputs=$(az deployment group show -g "$RG" -n "$DEPLOYMENT_NAME" --query properties.outputs -o json)
PG_SERVER=$(echo "$outputs" | python3 -c "import sys,json;print(json.load(sys.stdin)['pgServerName']['value'])")
PG_HOST=$(echo "$outputs"   | python3 -c "import sys,json;print(json.load(sys.stdin)['pgHost']['value'])")
DB_NAME=$(echo "$outputs"   | python3 -c "import sys,json;print(json.load(sys.stdin)['databaseName']['value'])")
APP_ROLE=$(echo "$outputs"  | python3 -c "import sys,json;print(json.load(sys.stdin)['appsIdentityName']['value'])")
ADMIN_UPN=$(az ad signed-in-user show --query userPrincipalName -o tsv)

echo "== server: $PG_SERVER  db: $DB_NAME  app role: $APP_ROLE  admin: $ADMIN_UPN =="

# ---------- python env for the seed helpers ----------
if [[ ! -x "$ROOT/mcp_server/.venv/bin/python" ]]; then
  echo "== creating python venv for the seed helpers =="
  python3 -m venv "$ROOT/mcp_server/.venv"
  "$ROOT/mcp_server/.venv/bin/pip" install -q -r "$ROOT/mcp_server/requirements.txt"
fi
PYBIN="$ROOT/mcp_server/.venv/bin/python"

# ---------- 1. firewall: allow this machine, remove on exit ----------
MYIP=$(curl -s https://api.ipify.org)
echo "== allowing $MYIP through the Postgres firewall (temporary) =="
az postgres flexible-server firewall-rule create -g "$RG" -n "$PG_SERVER" \
  --rule-name seed-ip --start-ip-address "$MYIP" --end-ip-address "$MYIP" -o none
trap 'az postgres flexible-server firewall-rule delete -g "$RG" -n "$PG_SERVER" --rule-name seed-ip --yes -o none 2>/dev/null || true' EXIT

# Every connection below authenticates as you (the Entra admin) with a token.
export PG_USE_ENTRA=true
export PGHOST="$PG_HOST"
export PGUSER="$ADMIN_UPN"

# ---------- 2. the app identity's login role (cluster-wide -> `postgres` db) ----------
# Created by object ID, not display name: display names aren't unique in a
# tenant, and pgaadauth_create_principal refuses an ambiguous name.
APP_OID=$(az identity show -g "$RG" -n "$APP_ROLE" --query principalId -o tsv)
echo "== creating DB login role for '$APP_ROLE' ($APP_OID, idempotent) =="
PGDATABASE=postgres APP_ROLE="$APP_ROLE" APP_OID="$APP_OID" "$PYBIN" - "$ROOT/mcp_server" <<'PY'
import os, sys
sys.path.insert(0, sys.argv[1])
from db import get_db_connection

role, oid = os.environ["APP_ROLE"], os.environ["APP_OID"]
with get_db_connection(autocommit=True) as conn:
    exists = conn.execute(
        "SELECT 1 FROM pg_roles WHERE rolname = %s", (role,)
    ).fetchone()
    if exists:
        print(f"role '{role}' already exists - skipping")
    else:
        conn.execute(
            "SELECT * FROM pgaadauth_create_principal_with_oid(%s, %s, 'service', false, false)",
            (role, oid),
        )
        print(f"role '{role}' created for object id {oid}")
PY

# ---------- 3. schema + demo catalogue (idempotent) ----------
echo "== applying schema =="
PGDATABASE="$DB_NAME" "$PYBIN" "$ROOT/mcp_server/apply_schema.py"

echo "== loading demo catalogue =="
PGDATABASE="$DB_NAME" "$PYBIN" "$ROOT/mcp_server/load_data.py"

# ---------- 4. grants (tables exist now) ----------
echo "== granting '$APP_ROLE' access to the seeded tables =="
PGDATABASE="$DB_NAME" APP_ROLE="$APP_ROLE" "$PYBIN" - "$ROOT/mcp_server" <<'PY'
import os, sys
sys.path.insert(0, sys.argv[1])
from db import get_db_connection

role = os.environ["APP_ROLE"]
with get_db_connection(autocommit=True) as conn:
    for stmt in (
        f'GRANT USAGE ON SCHEMA public TO "{role}"',
        f'GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA public TO "{role}"',
        f'GRANT ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public TO "{role}"',
    ):
        conn.execute(stmt)
print(f"grants applied for '{role}'")
PY

echo
echo "== done. The firewall rule for $MYIP has been removed. =="
echo "Open the app:"
az deployment group show -g "$RG" -n "$DEPLOYMENT_NAME" \
  --query properties.outputs.uiUrl.value -o tsv
