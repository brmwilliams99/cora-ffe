// Cora sample infrastructure - the complete desired state for one resource group.
//
// Deploy into an EMPTY resource group with no pre-existing resources. The four
// globally-unique names (ACR, Postgres, Foundry, Key Vault) default to namePrefix
// plus a hash of the resource-group id, so they are stable across your own
// re-deploys and never collide with anyone else's. Override any name parameter
// to choose your own (each has its own Azure naming rules - see the comments).
//
// Container images are a bootstrap exception: the two Container Apps need their
// images to exist in ACR before they can be created, and ACR is created by this
// template. From scratch, deploy twice - first with deployApps=false, then
// `az acr build` both images, then again with deployApps=true (the default).
// scripts/deploy.sh does this sequencing for you.
//
// Preview before applying:
//   az deployment group what-if -g <rg> -f infra/main.bicep -p infra/sample.bicepparam

targetScope = 'resourceGroup'

// ---------- naming ----------
@description('Short prefix for every resource name. Lowercase letters and digits only: it is embedded in the ACR and Key Vault names, which forbid hyphens and cap length.')
@minLength(3)
@maxLength(9)
param namePrefix string = 'cora'

@description('Primary region for all resources.')
param location string = 'eastus2'

@description('Region of the user-assigned identities. Defaults to the primary region. Only pin it separately if your identities must live elsewhere - recreating an identity rotates its client ID and breaks OIDC federation and role assignments.')
param identityLocation string = location

// Globally-unique (DNS) names. uniqueString is deterministic per subscription +
// resource-group name: the same deployer gets the same names on every run, and
// two different deployers cannot collide. Override any of these to choose your own.
@description('Container registry: 5-50 chars, alphanumeric only, globally unique.')
param acrName string = '${namePrefix}acr${uniqueString(resourceGroup().id)}'
@description('Postgres server: 3-63 chars, lowercase letters/digits/hyphens, globally unique DNS name.')
param pgServerName string = '${namePrefix}-pg-${uniqueString(resourceGroup().id)}'
@description('Foundry account; also its subdomain, so globally unique.')
param foundryName string = '${namePrefix}-ai-${uniqueString(resourceGroup().id)}'
@description('Key Vault: 3-24 chars, globally unique - the reason namePrefix is capped at 9.')
param keyVaultName string = '${namePrefix}kv${uniqueString(resourceGroup().id)}'

// Resource-group-scoped names: only need to be unique within the group.
param appsIdentityName string = '${namePrefix}-apps-id'
param cicdIdentityName string = '${namePrefix}-cicd-id'
param logAnalyticsName string = '${namePrefix}-logs'
param envName string = '${namePrefix}-env'
param uiAppName string = '${namePrefix}-ui'
param florenceAppName string = 'florence'
param foundryProjectName string = '${namePrefix}-project'

// ---------- Postgres (Entra-only) ----------
// No administrator password exists anywhere in this stack. The app connects as
// the managed identity with a token; humans connect as the Entra admin below.
param databaseName string = namePrefix

@description('Object ID of the Entra admin for Postgres: az ad signed-in-user show --query id -o tsv')
param entraAdminObjectId string

@description('UPN of the Entra admin for Postgres: az ad signed-in-user show --query userPrincipalName -o tsv')
param entraAdminName string

// ---------- app config ----------
param imageTag string = 'latest'

// The model is a choice, not a fixture - but it must be a multimodal model with
// tool calling (the pipeline sends images and drives tools), and the prompts are
// tuned against Claude Sonnet. To use e.g. a GPT model instead, set llmModel,
// llmModelFormat ('OpenAI') and llmModelVersion together; the app picks its
// backend from the model name automatically.
@description('Foundry deployment name of the model, passed to the app as LLM_MODEL. The model deployment below is created under this name.')
param llmModel string = 'claude-sonnet-4-6'

@description('Publisher format of the Foundry model deployment: Anthropic, OpenAI, ...')
param llmModelFormat string = 'Anthropic'

@description('Model version of the Foundry deployment (Anthropic versions are \'1\'; OpenAI models use dated versions).')
param llmModelVersion string = '1'

@description('GlobalStandard capacity (thousands of tokens/min) for the model deployment. Modest by default so a fresh subscription\'s quota accepts it; raise it if yours allows.')
param llmCapacity int = 50

// Anthropic deployments carry a marketplace attestation: these values accept the
// Anthropic marketplace terms on your behalf (no portal click-through), so they
// must describe the REAL organisation deploying. Ignored for non-Anthropic models.
// Review before deploying: https://www.anthropic.com/legal/commercial-terms
@description('Legal entity name of the organisation deploying an Anthropic model. Required when llmModelFormat is Anthropic; no default on purpose.')
param modelProviderOrgName string = ''

@description('Two-letter country code of that organisation.')
param modelProviderCountryCode string = 'US'

@description('Industry of that organisation, lowercase: technology, finance, healthcare, education, retail, manufacturing, government, media, or other.')
param modelProviderIndustry string = 'technology'

param llmBackend string = 'auto'
param uiUser string = 'demo'
@secure()
param uiPassword string

// ---------- bootstrap sequencing ----------
@description('Deploy the two Container Apps. Set false on the first pass of a from-scratch deploy, before the images exist in ACR; true thereafter.')
param deployApps bool = true

// ============================================================
// Platform tier
// ============================================================

resource acr 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  name: acrName
  location: location
  sku: { name: 'Basic' }
  properties: {
    adminUserEnabled: false // image pulls use the managed identity; builds use az acr build
  }
}
var acrLogin = acr.properties.loginServer

resource appsId 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: appsIdentityName
  location: identityLocation
}

// CI/CD identity for GitHub Actions OIDC (see .github/workflows). Unused until
// you wire up federation, but declared so the environment is complete.
resource cicdId 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: cicdIdentityName
  location: identityLocation
}

// Role-assignment names are guid(scope, principal, role): deterministic, so
// re-deploys converge instead of duplicating.
resource acrPull 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(acr.id, appsId.id, 'AcrPull')
  scope: acr
  properties: {
    principalId: appsId.properties.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '7f951dda-4ed3-4680-a7ca-43fe172d538d') // AcrPull
  }
}

// ----- Azure AI Foundry (AIServices) -----
resource foundry 'Microsoft.CognitiveServices/accounts@2025-06-01' = {
  name: foundryName
  location: location
  kind: 'AIServices'
  sku: { name: 'S0' }
  identity: { type: 'SystemAssigned' }
  properties: {
    customSubDomainName: foundryName
    allowProjectManagement: true // required for the project below; the portal sets this implicitly
    publicNetworkAccess: 'Enabled'
    networkAcls: { defaultAction: 'Allow' }
    disableLocalAuth: true // Entra-only; no API keys on this account
  }
}

resource modelDeployment 'Microsoft.CognitiveServices/accounts/deployments@2025-10-01-preview' = {
  parent: foundry
  name: llmModel
  sku: { name: 'GlobalStandard', capacity: llmCapacity }
  // Anthropic models additionally require the marketplace attestation block;
  // union() keeps it off non-Anthropic deployments, which would reject it.
  properties: union(
    {
      model: { format: llmModelFormat, name: llmModel, version: llmModelVersion }
    },
    llmModelFormat == 'Anthropic' ? {
      modelProviderData: {
        organizationName: modelProviderOrgName
        countryCode: modelProviderCountryCode
        industry: modelProviderIndustry
      }
    } : {}
  )
}

// Default AI Foundry project under the account. Declared so the template is a
// faithful reference and Complete mode keeps it.
resource foundryProject 'Microsoft.CognitiveServices/accounts/projects@2025-06-01' = {
  parent: foundry
  name: foundryProjectName
  location: location
  identity: { type: 'SystemAssigned' }
  properties: {}
}

// ============================================================
// Secrets + identity-based access
// ============================================================

// Key Vault holds the one irreducible secret: the app's demo-login password.
resource kv 'Microsoft.KeyVault/vaults@2023-07-01' = {
  name: keyVaultName
  location: location
  properties: {
    sku: { family: 'A', name: 'standard' }
    tenantId: tenant().tenantId
    enableRbacAuthorization: true
    publicNetworkAccess: 'Enabled'
  }
}

resource uiPwSecret 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: kv
  name: 'cora-ui-password'
  properties: { value: uiPassword } // sourced from env once at deploy; thereafter it lives only in KV
}

// apps identity can read KV secrets (the Container App references the secret by URI)
resource kvSecretsUser 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(kv.id, appsId.id, 'KeyVaultSecretsUser')
  scope: kv
  properties: {
    principalId: appsId.properties.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '4633458b-17de-408a-b874-0445c86b69e6') // Key Vault Secrets User
  }
}

// apps identity can call Foundry via Entra (the account has no keys)
resource foundryUser 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(foundry.id, appsId.id, 'CognitiveServicesUser')
  scope: foundry
  properties: {
    principalId: appsId.properties.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', 'a97b65f3-24c7-4388-baec-2e87135dc908') // Cognitive Services User
  }
}

// ============================================================
// App tier
// ============================================================

resource law 'Microsoft.OperationalInsights/workspaces@2022-10-01' = {
  name: logAnalyticsName
  location: location
  properties: {
    sku: { name: 'PerGB2018' }
    retentionInDays: 30
  }
}

resource env 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: envName
  location: location
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: law.properties.customerId
        sharedKey: law.listKeys().primarySharedKey
      }
    }
    // Workload-profiles environment: its Consumption profile allows up to
    // 4 CPU / 8Gi per app (florence needs that); a bare Consumption
    // environment caps at 2 CPU / 4Gi. Creation-time choice, not convertible.
    workloadProfiles: [
      { name: 'Consumption', workloadProfileType: 'Consumption' }
    ]
  }
}

resource pg 'Microsoft.DBforPostgreSQL/flexibleServers@2023-12-01-preview' = {
  name: pgServerName
  location: location
  sku: { name: 'Standard_B1ms', tier: 'Burstable' }
  properties: {
    version: '16'
    storage: { storageSizeGB: 32 }
    backup: { backupRetentionDays: 7, geoRedundantBackup: 'Disabled' }
    highAvailability: { mode: 'Disabled' }
    authConfig: {
      activeDirectoryAuth: 'Enabled'
      passwordAuth: 'Disabled' // token-only; no password login exists
      tenantId: tenant().tenantId
    }
  }
}

resource pgDb 'Microsoft.DBforPostgreSQL/flexibleServers/databases@2023-12-01-preview' = {
  parent: pg
  name: databaseName
}

resource pgFw 'Microsoft.DBforPostgreSQL/flexibleServers/firewallRules@2023-12-01-preview' = {
  parent: pg
  name: 'AllowAzure'
  properties: { startIpAddress: '0.0.0.0', endIpAddress: '0.0.0.0' }
}

// Entra admin on the server - lets a human manage Entra DB roles.
resource pgEntraAdmin 'Microsoft.DBforPostgreSQL/flexibleServers/administrators@2023-12-01-preview' = {
  parent: pg
  name: entraAdminObjectId
  properties: {
    principalType: 'User'
    principalName: entraAdminName
    tenantId: tenant().tenantId
  }
  dependsOn: [ pgDb ]
}

// >>> MANUAL (non-declarative) one-time step - the managed identity's DB login role
// cannot be declared in ARM. After deploy, scripts/seed-db.sh creates it with
// pgaadauth_create_principal (against the `postgres` database; roles are
// cluster-wide), applies the schema, seeds the catalogue, and grants access.

resource florence 'Microsoft.App/containerApps@2024-03-01' = if (deployApps) {
  name: florenceAppName
  location: location
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: { '${appsId.id}': {} }
  }
  properties: {
    managedEnvironmentId: env.id
    workloadProfileName: 'Consumption'
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: { external: false, targetPort: 8900, transport: 'auto' }
      registries: [ { server: acrLogin, identity: appsId.id } ]
    }
    template: {
      containers: [
        {
          name: florenceAppName
          image: '${acrLogin}/florence:${imageTag}'
          resources: { cpu: 4, memory: '8Gi' }
          env: [
            { name: 'HOST', value: '0.0.0.0' }
            { name: 'PORT', value: '8900' }
            { name: 'AZURE_CLIENT_ID', value: appsId.properties.clientId } // binds DefaultAzureCredential to the apps identity
          ]
        }
      ]
      scale: { minReplicas: 0, maxReplicas: 1 }
    }
  }
}

resource ui 'Microsoft.App/containerApps@2024-03-01' = if (deployApps) {
  name: uiAppName
  location: location
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: { '${appsId.id}': {} }
  }
  properties: {
    managedEnvironmentId: env.id
    workloadProfileName: 'Consumption'
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: { external: true, targetPort: 7860, transport: 'auto' }
      registries: [ { server: acrLogin, identity: appsId.id } ]
      secrets: [
        { name: 'ui-pw', keyVaultUrl: uiPwSecret.properties.secretUri, identity: appsId.id }
      ]
    }
    template: {
      containers: [
        {
          name: uiAppName
          image: '${acrLogin}/cora-ui:${imageTag}'
          resources: { cpu: 1, memory: '2Gi' }
          env: [
            { name: 'LLM_BACKEND', value: llmBackend }
            { name: 'LLM_MODEL', value: llmModel }
            { name: 'FOUNDRY_RESOURCE', value: foundryName }
            // florence is gated by the same deployApps condition, so the ! is safe
            { name: 'FLORENCE_URL', value: 'https://${florence!.properties.configuration.ingress.fqdn}' }
            { name: 'CORA_UI_USER', value: uiUser }
            { name: 'CORA_UI_PASSWORD', secretRef: 'ui-pw' }
            { name: 'AZURE_CLIENT_ID', value: appsId.properties.clientId } // binds DefaultAzureCredential to the apps identity
            { name: 'PGHOST', value: pg.properties.fullyQualifiedDomainName }
            { name: 'PGUSER', value: appsIdentityName }
            { name: 'PGDATABASE', value: databaseName }
            { name: 'PG_USE_ENTRA', value: 'true' }
          ]
        }
      ]
      scale: { minReplicas: 0, maxReplicas: 1 }
    }
  }
}

// ---------- outputs (consumed by scripts/deploy.sh and scripts/seed-db.sh) ----------
output acrName string = acr.name
output acrLoginServer string = acrLogin
output pgHost string = pg.properties.fullyQualifiedDomainName
output pgServerName string = pg.name
output databaseName string = databaseName
output keyVaultName string = kv.name
output appsIdentityName string = appsId.name
output foundryName string = foundry.name
output uiUrl string = deployApps ? 'https://${ui!.properties.configuration.ingress.fqdn}' : '(apps not deployed yet: deployApps=false)'
output florenceUrl string = deployApps ? 'https://${florence!.properties.configuration.ingress.fqdn}' : '(apps not deployed yet: deployApps=false)'
