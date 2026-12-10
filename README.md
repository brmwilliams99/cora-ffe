# Cora: render-to-spec FF&E assistant

A multimodal assistant for architecture and interior design firms.
Upload an interior render or site photo; Cora identifies the fixtures, fittings and
finishes, matches each to the firm's approved product catalogue (codes and
suppliers), and marks them on the image with numbered, editable pins and a legend.

It is a consulting capability demonstration, not a product. The differentiator is
the multimodal render-to-spec angle (image straight to a catalogue-matched
schedule), which the link-and-schedule FF&E tools do not do.

This repo is also a worked example of a **fully passwordless Azure deployment**:
Postgres with Entra-only auth (no database password exists), the model called via
Entra (no API keys on the account), images pulled by managed identity, and exactly
one secret in the whole stack (the app's demo login), held in Key Vault. The
entire environment deploys from scratch into an empty resource group with two
commands.

## What it looks like

![Cora analysing an interior render: upload, analysis, then numbered pins, legend and catalogue matches](docs/images/cora-demo.gif)

*A real run on one of the sample renders (the analysis wait is sped up; it takes about 75 seconds).*

Each pin is coloured by confidence (green high, amber medium, red low) and can be
dragged or deleted in the browser. Items with no suitable catalogue product are
flagged rather than forced into a match.

<p>
  <img src="docs/images/cora-annotated.png" alt="Annotated render with 15 numbered pins and a legend of identified items and catalogue matches" width="49%">
  <img src="docs/images/cora-catalog-matches.png" alt="Catalogue matches table with product codes, suppliers and material costs" width="49%">
</p>

## How it works

A vision model (Claude Sonnet 4.6, hosted in Azure AI Foundry) identifies the
items and decides catalogue matches, calling the catalogue search as a tool. A
visual locator (Florence-2) places each pin. The app draws the pins and legend and
builds the on-page table; the pins are then editable in the browser.

```mermaid
flowchart LR
    user([Browser])
    ui["cora-ui<br/>(Gradio app + tool loop)"]
    foundry["Azure AI Foundry<br/>Claude Sonnet"]
    pg[("PostgreSQL<br/>product catalogue")]
    florence["florence<br/>(Florence-2 locator)"]

    user -- "upload render" --> ui
    ui <-- "Messages API + tool calls" --> foundry
    ui -- "find_products" --> pg
    ui -- "annotate_image" --> florence
    ui -- "pinned image + match table" --> user
```

The catalogue and pin tools run in-process inside `cora-ui`; the model drives
them through the tool loop. Every arrow into an Azure service authenticates as
the app's managed identity with an Entra token. There are no API keys or
connection strings on any of them.

## Design choices

- **Data stays in the tenant.** The model runs in Azure AI Foundry inside your
  own subscription. Renders and catalogue data are processed within your Azure
  boundary, not sent to a third-party API.
- **Identities, not credentials.** Postgres is Entra-only (no database password
  exists to leak or rotate), the Foundry account has key auth disabled, and
  image pulls use the managed identity. The stack holds exactly one secret, the
  demo login, in Key Vault.
- **Idle cost is close to zero.** Both apps scale to zero between uses; the
  standing cost is the database and registry, roughly US$20-25/month. Token
  spend is metered per use and the app reports each run's cost in the UI.
- **Everything is declared.** One Bicep template owns the whole resource group,
  previewable with `what-if` before any change. The two things a template
  cannot express (container images, database content) are idempotent scripts.
- **The model is a parameter.** The deployment swaps via template parameters and
  the app follows the model name automatically, within the stated constraint:
  multimodal with tool calling, prompts tuned against Claude Sonnet.

## Repository layout

| Path | What it is |
|---|---|
| `ui/` | The Gradio web app: upload, orchestration of the tool loop, pin overlay. |
| `mcp_server/` | The catalogue/FF&E tools and the pin pipeline, plus the Postgres schema and data loader. |
| `florence_test/` | The Florence-2 grounding service (the locator). |
| `infra/` | The Bicep template declaring the whole Azure stack. See `infra/README.md`. |
| `scripts/` | `deploy.sh` (all of Azure) and `seed-db.sh` (the database content). |
| `docs/`, `catalog/`, `data/`, `compliance/` | Data schema notes and the synthetic demo data. |

## Deploy to Azure from scratch

### What you need

1. **An Azure subscription with active billing.** The stack costs roughly
   US$20-25/month idle (Postgres B1ms and the registry are the main lines; the
   apps scale to zero) plus model tokens when you use it. Anthropic models are
   not available on free-trial or credit-only subscriptions.
2. **Owner on the subscription** (or Contributor plus User Access Administrator).
   The template creates role assignments, which plain Contributor cannot.
3. **A user account in the subscription's tenant.** The deploying user becomes
   the Postgres Entra administrator; guest accounts can behave inconsistently.
4. **On your machine:** Azure CLI (logged in), bash, git, python3. No Docker;
   images build in Azure.
5. **Model capacity.** The default model is Claude Sonnet, which requires your
   subscription to be eligible for Anthropic models on Azure. If that fails for
   you, deploy a different Foundry model instead (see below).

### Quickstart

```bash
export UI_PW='<choose the demo login password>'
export CLAUDE_ORGANIZATION_NAME='<your organisation's legal name>'
export CLAUDE_COUNTRY_CODE=US            # two-letter code for that organisation
# optional: export CLAUDE_INDUSTRY=technology   (lowercase; default technology)
# optional: export TAGS="project=cora owner=me environment=lab"

RG=rg-cora ./scripts/deploy.sh           # all Azure resources + container images
RG=rg-cora ./scripts/seed-db.sh          # database role, schema, demo catalogue
```

Deploying a Claude model accepts the [Anthropic marketplace terms](https://www.anthropic.com/legal/commercial-terms)
on behalf of your organisation; that is what the `CLAUDE_*` values attest, so they
must be accurate. Review the terms before deploying.

`deploy.sh` runs in four phases: the platform (everything except the two apps),
the two image builds in your fresh registry, the full stack again (retrying while
new role assignments propagate), then the outputs, including the app URL. Expect
15-25 minutes the first time; the Florence image is the slow part. `seed-db.sh`
takes a few minutes, connects as you with Entra tokens, and prints the app URL
when done.

Then open the URL, log in as `demo` with your `UI_PW`, upload a render from
`data/residential/renders/`, and watch it pin and match. Both apps scale from
zero, so the first load takes a minute.

Both scripts are idempotent: if a step fails (quota, propagation, network),
re-run the same command and it continues from where it left off.

### Choosing the model

`LLM_MODEL` defaults to Claude Sonnet. To deploy a different Foundry model, set
the three model variables before running `deploy.sh`:

```bash
LLM_MODEL=gpt-5.4-mini LLM_MODEL_FORMAT=OpenAI LLM_MODEL_VERSION=2026-03-17 \
  RG=rg-cora ./scripts/deploy.sh
```

The app picks its backend from the model name automatically. Two constraints:
the model must handle **images and tool calling** (a text-only model cannot run
this pipeline), and the prompts are tuned against Claude Sonnet, so expect to
iterate on quality with other models. If Claude capacity is refused, either
lower it (`export LLM_CAPACITY=25`) or switch models as above.

### Choosing your own names

Names default to `cora` plus a hash of your resource group id, so they are stable
for you and cannot collide with anyone else's. To brand the stack, set
`namePrefix` (3-9 lowercase alphanumeric characters) or override any individual
name; the four globally unique ones have their own rules, documented in
`infra/main.bicep`. Everything is a parameter.

### Tear it down

```bash
az group delete -n rg-cora --yes
az keyvault purge --name <keyVaultName from the outputs>
az cognitiveservices account purge -l <location> -g rg-cora --name <foundryName from the outputs>
```

The two purges matter: soft-deleted Key Vaults reserve their name, and a
soft-deleted Foundry account holds your model quota for up to 48 hours, which
blocks an immediate re-deploy.

## CI (optional, for forks)

The workflows preview infrastructure changes on every push (`plan`) and apply
them on a manual click (`deploy`). To activate them on your fork, after your
first local deploy:

- Repo **variables**: `AZURE_RG`, `ACR_NAME` (from the deploy outputs),
  `ENTRA_ADMIN_OID`, `ENTRA_ADMIN_UPN`.
- Repo **secrets**: `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID`
  (a workload identity federated for GitHub OIDC) and `UI_PW`.

## Run it locally

1. Postgres: `cd mcp_server && docker compose up -d`, then load data (see `mcp_server/README.md`).
2. Florence: `cd florence_test && .venv/bin/python florence_server.py`.
3. UI: `cd ui && .venv/bin/python app.py`, then open the printed local URL.

Configuration is read from `ui/.env`; copy `ui/.env.example` and fill it in.

## Notes

- The catalogue data is synthetic. In a real engagement it is replaced with the
  firm's own approved-product data.
- No secrets live in this repo, and the deployed stack holds exactly one (the
  demo login, in Key Vault). Everything else authenticates with Microsoft Entra
  identities.
