# Azure deploy (CPU variant)

Ports the local demo to Azure in eastus2, next to the Foundry Sonnet deployment.
Sonnet stays in Foundry; this deploys the UI, Florence (CPU), and Postgres.

## Architecture

```
Azure Container Registry (Basic)            cora-ui:latest, florence:latest
Azure Container Apps environment (cora-env)
  ├── cora-ui    external ingress :7860   scale-to-zero   Gradio + orchestrator + server.py
  └── florence   internal ingress :8900   scale-to-zero   Florence-2 grounding (CPU)
Azure Database for PostgreSQL Flexible Server  Burstable B1ms, stoppable
Foundry: claude-sonnet-4-6 (already deployed)
```

cora-ui reaches florence over the environment-internal HTTPS URL, Postgres over its
connection string (SSL required), and Sonnet with the Foundry API key. All three are
injected as Container App secrets / env vars.

## One command

From the project root, with `az login` done and `ui/.env` filled in:

```bash
bash deploy/deploy.sh
```

It: registers providers, creates the ACR, builds both images in the cloud
(`az acr build`, no local Docker needed), creates the ACA environment, creates and
**seeds** Postgres (runs `load_data.py` against it), deploys both apps, and prints the
demo URL plus the generated login.

Override any name via environment, e.g. `ACR=mycoraacr PG=my-cora-pg bash deploy/deploy.sh`.
`ACR` and `PG` must be globally unique.

## Cost control

- **Both apps scale to zero** (`--min-replicas 0`): no compute charge when idle.
- **Stop Postgres between demos:** `az postgres flexible-server stop -g rg-cora-ffe -n cora-ffe-pg` (start it again before a demo).
- Idle cost is then ~ACR Basic ($5/mo) + a couple of dollars of Postgres storage. Sonnet is pay-per-token.
- Add a budget alert: `az consumption budget create ...` or in the portal on `rg-cora-ffe`.

## Warm before a live demo

Scale-to-zero means the first hit after idle cold-starts. The UI is quick; Florence
loads the model (~30-90s on CPU). Warm both a few minutes before:

```bash
curl -s https://<ui-fqdn>/ -o /dev/null      # wakes the UI
# then run one image through the UI to wake Florence, or hit its /health internally
```

## Known limits / gotchas

- **Florence on CPU is slow** (~40s grounding per image). Fine for a warmed demo. Upgrade
  to serverless GPU later (see below) if live latency matters.
- **Postgres firewall** here allows all Azure services (the `AllowAzure` 0.0.0.0 rule) so
  Container Apps can reach it. For tighter security, move to VNet integration with a private
  endpoint.
- **The demo URL is public**, gated by a basic-auth password (`deploy/.secrets`). Share the
  login only with the prospect, or restrict ingress further.
- **First `az acr build` of Florence is large** (torch + transformers + the baked ~1.5GB
  model). Expect several minutes.
- If the Florence build fails on a torch/transformers version, adjust the pins in
  `florence_test/requirements.txt` / `florence_test/Dockerfile` (transformers must stay 4.49).

## Upgrading Florence to GPU (later)

1. Confirm serverless GPU availability in your region (`az containerapp env workload-profile` /
   the portal). GPU is not in every region; eastus2 needs checking.
2. Rebuild the Florence image on a CUDA base with a CUDA torch wheel (the server already
   selects `cuda` automatically when available).
3. Recreate the florence app with a GPU workload profile and `--min-replicas 0`.

Nothing in the UI changes; it just calls the same internal Florence URL.
