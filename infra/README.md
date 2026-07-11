# Infrastructure (Bicep)

`main.bicep` declares the complete desired state of the stack for one resource
group. There is no resource created outside it; the only things it cannot express
are the container images and the database content, which `scripts/deploy.sh` and
`scripts/seed-db.sh` handle (see below).

## What it provisions

**Platform tier**
- Container registry (Basic, admin user disabled; pulls use the managed identity)
- Two user-assigned managed identities: `*-apps-id` (runtime identity of both
  apps) and `*-cicd-id` (for GitHub Actions OIDC, unused until you wire federation)
- Azure AI Foundry account (Entra-only: `disableLocalAuth: true`), one model
  deployment, and a Foundry project

**Secrets and access**
- Key Vault (RBAC mode) holding the stack's single secret, the app's demo-login
  password
- Three role assignments for the apps identity: AcrPull on the registry,
  Key Vault Secrets User on the vault, Cognitive Services User on Foundry.
  Assignment names are `guid(scope, principal, role)`, so re-deploys converge
  instead of duplicating.

**App tier**
- Log Analytics and a Container Apps environment with a Consumption workload
  profile (required: florence needs 4 CPU / 8Gi, and a bare Consumption
  environment caps at 2 / 4; this is a creation-time choice, not convertible)
- PostgreSQL Flexible Server (B1ms), **Entra-only**: password auth disabled, no
  administrator password parameter exists, and the deploying user is registered
  as the Entra admin
- The two Container Apps: `florence` (internal) and `*-ui` (external), both
  running as the apps identity, scale to zero

## Naming

Globally unique names (registry, Postgres, Foundry, Key Vault) default to
`namePrefix` + `uniqueString(resourceGroup().id)`. The hash is deterministic per
subscription and resource-group name: the same deployer gets the same names every
run, and two deployers cannot collide. Resource-group-scoped names are plain
prefix-derived. Every name is a parameter; override freely, subject to each
service's naming rules (noted on the parameters).

## The two-pass bootstrap

The Container Apps cannot be created before their images exist, and the registry
the images go into is created by this template. So a from-scratch deploy runs the
template twice: once with `deployApps=false` (everything except the apps), then
`az acr build` for both images, then the template again in full. `deploy.sh`
sequences this and retries the second pass, because role assignments created
minutes earlier can still be propagating.

## The model deployment

`llmModel`, `llmModelFormat`, `llmModelVersion` and `llmCapacity` define the
Foundry model deployment. Anthropic-format deployments additionally send a
`modelProviderData` attestation (organisation name, country, industry) that
accepts the Anthropic marketplace terms; the template only attaches it for
Anthropic models, and `deploy.sh` refuses to run without the organisation name.

## What the template cannot declare

Two things live outside ARM's reach, both in `scripts/seed-db.sh`:

- the managed identity's Postgres login role, created with
  `pgaadauth_create_principal_with_oid` against the `postgres` maintenance
  database (by object id, because display names are not unique in a tenant)
- the schema, demo catalogue, and grants, applied as the Entra admin over a
  temporary firewall rule that the script removes on exit

## Previewing changes

Always preview before applying. `sample.bicepparam` reads its values from the
environment, so export them first (any placeholder works for a preview):

```bash
export UI_PW=placeholder
export ENTRA_ADMIN_OID=$(az ad signed-in-user show --query id -o tsv)
export ENTRA_ADMIN_UPN=$(az ad signed-in-user show --query userPrincipalName -o tsv)
export CLAUDE_ORGANIZATION_NAME=preview

az deployment group what-if -g <rg> -f infra/main.bicep -p infra/sample.bicepparam
```

Into an empty resource group this should show 19 creates and nothing else.
