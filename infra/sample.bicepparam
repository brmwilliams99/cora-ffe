// Deploy-time values, read from the environment. Resource names are NOT pinned
// here - the template derives stable, globally-unique names from your resource
// group, so this file works unchanged for every deployer.
//
//   UI_PW             the app's demo-login password (stored in Key Vault)
//   ENTRA_ADMIN_OID   az ad signed-in-user show --query id -o tsv
//   ENTRA_ADMIN_UPN   az ad signed-in-user show --query userPrincipalName -o tsv
//
// scripts/deploy.sh exports these for you.
using './main.bicep'

param uiPassword = readEnvironmentVariable('UI_PW')
param entraAdminObjectId = readEnvironmentVariable('ENTRA_ADMIN_OID')
param entraAdminName = readEnvironmentVariable('ENTRA_ADMIN_UPN')
param imageTag = readEnvironmentVariable('IMAGE_TAG', 'latest')
param llmModel = readEnvironmentVariable('LLM_MODEL', 'claude-sonnet-4-6')
param llmModelFormat = readEnvironmentVariable('LLM_MODEL_FORMAT', 'Anthropic')
param llmModelVersion = readEnvironmentVariable('LLM_MODEL_VERSION', '1')

// Anthropic marketplace attestation - accepts the Anthropic terms on deploy, so
// these must describe YOUR organisation (deploy.sh refuses to run without the
// name). Ignored when deploying a non-Anthropic model.
param modelProviderOrgName = readEnvironmentVariable('CLAUDE_ORGANIZATION_NAME', '')
param modelProviderCountryCode = readEnvironmentVariable('CLAUDE_COUNTRY_CODE', 'US')
param modelProviderIndustry = readEnvironmentVariable('CLAUDE_INDUSTRY', 'technology')
param deployApps = bool(readEnvironmentVariable('DEPLOY_APPS', 'true'))
