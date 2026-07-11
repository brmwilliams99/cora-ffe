#!/usr/bin/env bash
# Deploy the whole Cora stack into a fresh (or existing) resource group.
#
#   UI_PW=<demo-login password> ./scripts/deploy.sh
#
# Optional environment overrides:
#   RG        resource group name       (default rg-cora-sample)
#   LOCATION  Azure region              (default eastus2)
#   LLM_MODEL / LLM_MODEL_FORMAT / LLM_MODEL_VERSION
#             deploy a different Foundry model - the fallback if your
#             subscription has no Claude quota. Must be a multimodal model
#             with tool calling, e.g.:
#               LLM_MODEL=gpt-5.4-mini LLM_MODEL_FORMAT=OpenAI \
#               LLM_MODEL_VERSION=2026-03-17 ./scripts/deploy.sh
#
# What it does, and why it is more than one `az deployment` call:
#   1. creates the resource group
#   2. deploys the template with deployApps=false - everything except the two
#      Container Apps, which cannot be created until their images exist
#   3. builds both container images in Azure (az acr build; no local Docker)
#   4. deploys the template again in full; retries, because role assignments
#      made minutes ago (AcrPull, Key Vault) can still be propagating
#
# After this: ./scripts/seed-db.sh loads the schema and demo catalogue.
set -euo pipefail

RG="${RG:-rg-cora-sample}"
LOCATION="${LOCATION:-eastus2}"
DEPLOYMENT_NAME="cora-sample"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# ---------- preflight ----------
command -v az >/dev/null || { echo "ERROR: Azure CLI (az) not found - https://aka.ms/azure-cli"; exit 1; }
az account show >/dev/null 2>&1 || { echo "ERROR: not logged in. Run: az login"; exit 1; }

if [[ -z "${UI_PW:-}" ]]; then
  echo "ERROR: UI_PW is not set. This becomes the app's demo-login password (stored in Key Vault)."
  echo "  export UI_PW=\$(openssl rand -base64 12)   # or choose your own"
  exit 1
fi

# Anthropic deployments carry a marketplace attestation that accepts Anthropic's
# terms as your organisation - so the organisation name is required, with no
# default. Review first: https://www.anthropic.com/legal/commercial-terms
if [[ "${LLM_MODEL_FORMAT:-Anthropic}" == "Anthropic" && -z "${CLAUDE_ORGANIZATION_NAME:-}" ]]; then
  echo "ERROR: CLAUDE_ORGANIZATION_NAME is not set."
  echo "  Deploying a Claude model accepts the Anthropic marketplace terms on behalf of"
  echo "  your organisation, so Azure requires its legal name, country and industry:"
  echo "    export CLAUDE_ORGANIZATION_NAME='Your Company Pty Ltd'"
  echo "    export CLAUDE_COUNTRY_CODE=AU        # default US"
  echo "    export CLAUDE_INDUSTRY=technology    # default technology (lowercase)"
  exit 1
fi

# The deploying user becomes the Postgres Entra admin.
ENTRA_ADMIN_OID=$(az ad signed-in-user show --query id -o tsv)
ENTRA_ADMIN_UPN=$(az ad signed-in-user show --query userPrincipalName -o tsv)
export UI_PW ENTRA_ADMIN_OID ENTRA_ADMIN_UPN

# Tag images with the commit they were built from; 'latest' only outside a checkout.
IMAGE_TAG=$(git -C "$ROOT" rev-parse --short HEAD 2>/dev/null || echo latest)
export IMAGE_TAG

SUB=$(az account show --query name -o tsv)
echo "== deploying to resource group '$RG' ($LOCATION) in subscription '$SUB' =="
echo "== image tag: $IMAGE_TAG =="

# ---------- 1. resource group ----------
# TAGS is optional, e.g. TAGS="project=cora owner=me environment=lab".
# shellcheck disable=SC2086
az group create -n "$RG" -l "$LOCATION" ${TAGS:+--tags $TAGS} -o none

# ---------- 2. first pass: everything except the Container Apps ----------
echo "== deploy pass 1/2: platform (no apps - their images do not exist yet) =="
DEPLOY_APPS=false az deployment group create -g "$RG" -n "$DEPLOYMENT_NAME" \
  -f "$ROOT/infra/main.bicep" -p "$ROOT/infra/sample.bicepparam" -o none

ACR=$(az deployment group show -g "$RG" -n "$DEPLOYMENT_NAME" \
  --query properties.outputs.acrName.value -o tsv)

# ---------- 3. build the images in Azure ----------
# Skips a build when the tag already exists (a re-run after a later step failed).
# Set FORCE_BUILD=true to rebuild anyway, e.g. after editing code without committing.
build_if_missing() {
  local repo=$1 dockerfile=$2
  if [[ "${FORCE_BUILD:-}" != "true" ]] && \
     az acr repository show-tags -n "$ACR" --repository "$repo" -o tsv 2>/dev/null | grep -qx "$IMAGE_TAG"; then
    echo "== $repo:$IMAGE_TAG already in ACR - skipping build =="
  else
    az acr build -r "$ACR" -t "$repo:$IMAGE_TAG" -f "$dockerfile" "$ROOT"
  fi
}
echo "== building images in ACR '$ACR' (cloud build; no local Docker needed) =="
build_if_missing cora-ui  "$ROOT/ui/Dockerfile"
build_if_missing florence "$ROOT/florence_test/Dockerfile"

# ---------- 4. second pass: the full stack ----------
# Fresh role assignments (AcrPull, Key Vault Secrets User) can take a few
# minutes to propagate; the app creation fails until they have. Retry.
echo "== deploy pass 2/2: full stack =="
for attempt in 1 2 3; do
  if DEPLOY_APPS=true az deployment group create -g "$RG" -n "$DEPLOYMENT_NAME" \
       -f "$ROOT/infra/main.bicep" -p "$ROOT/infra/sample.bicepparam" -o none; then
    break
  fi
  if [[ $attempt -eq 3 ]]; then
    echo "ERROR: deploy failed after 3 attempts. See the deployment in the portal for details."
    exit 1
  fi
  echo "-- attempt $attempt failed; waiting 90s for role assignments to propagate, then retrying --"
  sleep 90
done

# ---------- done ----------
echo
echo "== deployed. Outputs: =="
az deployment group show -g "$RG" -n "$DEPLOYMENT_NAME" \
  --query properties.outputs -o table
echo
echo "Next: RG=$RG ./scripts/seed-db.sh   # create the app's DB role, schema and demo catalogue"
