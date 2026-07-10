# db.py — Postgres connection: Entra token in the cloud, password URL for local dev.
import os
import psycopg

_PG_SCOPE = "https://ossrdbms-aad.database.windows.net/.default"

def get_db_connection(**kwargs):
    """Entra token when PG_USE_ENTRA is set (managed identity in the cloud,
    your az login when seeding locally); otherwise CORA_DB_URL for local docker."""
    if os.environ.get("PG_USE_ENTRA", "").lower() in ("1", "true", "yes"):
        from azure.identity import DefaultAzureCredential
        token = DefaultAzureCredential().get_token(_PG_SCOPE).token
        return psycopg.connect(
            host=os.environ["PGHOST"],
            dbname=os.environ.get("PGDATABASE", "cora"),
            user=os.environ["PGUSER"],           # cora-apps-id in the app; your UPN when seeding
            password=token,
            sslmode="require",
            **kwargs,
        )
    return psycopg.connect(os.environ["CORA_DB_URL"], **kwargs)   # local dev, unchanged