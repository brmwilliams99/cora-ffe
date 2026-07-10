# Restore / rebuild runbook

Rebuilds the entire `cora-ffe` environment. `infra/main.stage1.bicep` declares all
**Azure resources**; a few things can't live in a template and are explicit steps
here: the **container images**, the **database schema + seed data**, and the
**managed-identity database role grant**. Bicep + this runbook together are the
complete, reproducible definition of the environment.

> **Validation status.** The template is currently tuned to *adopt* the existing
> `rg-cora-ffe`. The adopt path is exercised and working. A pure from-scratch
> deploy into an **empty** resource group is documented below but not yet
> validated end to end — see the "From-scratch wrinkles" note. Validating it is a
> Stage 2 task.

## Prerequisites
- Azure CLI, logged in (`az login`) as a user with **Owner** on the target
  subscription — role assignments and the Entra Postgres admin need it.
- Docker running locally (only for the one `psql` step — everything else is `az`).
- Repo checked out, with `ui/.env` (LLM settings) and `deploy/.secrets`
  (`PG_PW`, `UI_PW` — used only at deploy time for the Key Vault secret value and
  the Postgres admin property).

## 1. Resource group + registry
```bash
az group create -n rg-cora-ffe -l eastus2
az acr create -g rg-cora-ffe -n coraffeacr --sku Basic --admin-enabled true
```

## 2. Build the container images into the (now-empty) registry
```bash
TAG=$(git rev-parse HEAD)
az acr build -r coraffeacr -t cora-ui:$TAG  -f ui/Dockerfile .
az acr build -r coraffeacr -t florence:$TAG -f florence_test/Dockerfile .
```

## 3. Deploy all Azure resources (Bicep, Incremental)
Images exist first, so the Container Apps can pull on creation.
```bash
set -a; source ui/.env; source deploy/.secrets; set +a
export ENTRA_ADMIN_OID=$(az ad signed-in-user show --query id -o tsv)
export IMAGE_TAG=$TAG
az deployment group create -g rg-cora-ffe \
  -f infra/main.stage1.bicep -p infra/main.stage1.bicepparam
```

## 4. Create the app identity's Postgres login role (non-declarative)
Passwordless, as the Entra admin (you). Allow your IP, create the role in the
`postgres` database (roles are cluster-wide), then continue.
```bash
MYIP=$(curl -s https://api.ipify.org)
az postgres flexible-server firewall-rule create -g rg-cora-ffe -n cora-ffe-pg \
  --rule-name seed-ip --start-ip-address "$MYIP" --end-ip-address "$MYIP"

export PGPASSWORD=$(az account get-access-token --resource https://ossrdbms-aad.database.windows.net --query accessToken -o tsv)
ADMIN=$(az account show --query user.name -o tsv)
docker run --rm -i -e PGPASSWORD postgres:16 \
  psql "host=cora-ffe-pg.postgres.database.azure.com port=5432 dbname=postgres user=$ADMIN sslmode=require" <<'SQL'
SELECT * FROM pgaadauth_create_principal('cora-apps-id', false, false);
SQL
```

## 5. Seed the schema + catalogue (passwordless, as you)
```bash
bash deploy/seed.sh
```

## 6. Grant the app identity access to the seeded tables
Tables exist now, so grant on them (in the `cora` database).
```bash
docker run --rm -i -e PGPASSWORD postgres:16 \
  psql "host=cora-ffe-pg.postgres.database.azure.com port=5432 dbname=cora user=$ADMIN sslmode=require" <<'SQL'
GRANT USAGE ON SCHEMA public TO "cora-apps-id";
GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA public TO "cora-apps-id";
GRANT ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public TO "cora-apps-id";
SQL

az postgres flexible-server firewall-rule delete -g rg-cora-ffe -n cora-ffe-pg --rule-name seed-ip --yes
```

## 7. Verify
```bash
az deployment group show -g rg-cora-ffe -n main.stage1 \
  --query properties.outputs.uiUrl.value -o tsv
```
Open the URL and run the annotate + match flow.

## From-scratch wrinkles (to validate in Stage 2)
- **Postgres admin vs Entra-only.** The template sets `administratorLoginPassword`
  *and* `passwordAuth: Disabled`. That combination is fine when adopting a server
  that already had a password admin, but a fresh create may reject or ignore the
  password property. A clean from-scratch deploy likely needs the admin-password
  property removed and the Entra admin set as the sole admin.
- **Role-assignment propagation.** On a brand-new deploy the managed-identity role
  grants (AcrPull, Cognitive Services User, Key Vault Secrets User) may need a few
  minutes to propagate before the apps and seed step succeed; a retry clears it.
- **Names are pinned** to the existing resources in `main.stage1.bicepparam`.
  Deploying a *second* copy needs unique names (ACR, Postgres, Foundry, Key Vault
  are globally/regionally unique) — that parameterisation is the core of Stage 2.
