// Fortunex ERP — one environment (dev, staging or prod) in one resource group.
//
//   az deployment group create -g rg-fx-erp-dev -f infra/bicep/main.bicep -p infra/bicep/envs/dev.bicepparam
//
// Network: VNet with a Container Apps subnet and a delegated PostgreSQL subnet; PostgreSQL has
// no public endpoint. Secrets live in Key Vault and reach the apps through a user-assigned
// managed identity. Azure Front Door (WAF, custom domain) is added before production go-live (W4).

targetScope = 'resourceGroup'

@allowed(['dev', 'staging', 'prod'])
param environmentName string
param location string = resourceGroup().location

@description('Container image of the API, e.g. fxerpdevacr.azurecr.io/fortunex-api:1.0.0')
param apiImage string

@description('Microsoft Entra tenant id')
param entraTenantId string

@description('Accepted access-token audiences of the "Fortunex ERP API" app registration (comma-separated)')
param entraApiAudiences string

@description('PostgreSQL administrator login used for migrations (the table owner)')
param postgresAdminLogin string = 'fx_migrator'

@secure()
param postgresAdminPassword string

@secure()
@description('Password of the fx_app login role (RLS-bound API role), at least 24 characters')
param dbAppPassword string

@secure()
param djangoSecretKey string

@description('Fernet keys for encrypted columns such as bank account numbers, newest first, comma separated')
@secure()
param fieldEncryptionKeys string

@description('Web app address used in notification e-mail links, e.g. https://erp.fortunex.example. Empty: no e-mail.')
param webBaseUrl string = ''

@description('Shared mailbox notification e-mails are sent from (Mail.Send granted to the managed identity). Empty: in-app only.')
param notifyMailbox string = ''

@description('Intake mailboxes and their company, e.g. po@fortunex.example=FX (Mail.Read granted to the managed identity). Empty: no mailbox intake.')
param documentMailboxes string = ''

@description('AI model provider. gemini needs the secret ai-gemini-api-key in the key vault first. none: layout readers and people only.')
@allowed(['none', 'gemini'])
param aiProvider string = 'none'

var prefix = 'fx-erp-${environmentName}'
var compactPrefix = 'fxerp${environmentName}'
var isProd = environmentName == 'prod'
var tags = {
  application: 'fortunex-erp'
  environment: environmentName
}

module monitoring 'modules/monitoring.bicep' = {
  name: 'monitoring'
  params: {
    prefix: prefix
    location: location
    tags: tags
    retentionDays: isProd ? 90 : 30
  }
}

module network 'modules/network.bicep' = {
  name: 'network'
  params: {
    prefix: prefix
    location: location
    tags: tags
  }
}

module identity 'modules/identity.bicep' = {
  name: 'identity'
  params: {
    prefix: prefix
    compactPrefix: compactPrefix
    location: location
    tags: tags
  }
}

module secrets 'modules/keyvault.bicep' = {
  name: 'keyvault'
  params: {
    compactPrefix: compactPrefix
    location: location
    tags: tags
    readerPrincipalId: identity.outputs.principalId
    logAnalyticsId: monitoring.outputs.workspaceId
    isProd: isProd
    secrets: {
      'db-admin-password': postgresAdminPassword
      'db-app-password': dbAppPassword
      'django-secret-key': djangoSecretKey
      'field-encryption-keys': fieldEncryptionKeys
    }
  }
}

module database 'modules/postgres.bicep' = {
  name: 'postgres'
  params: {
    prefix: prefix
    location: location
    tags: tags
    adminLogin: postgresAdminLogin
    adminPassword: postgresAdminPassword
    subnetId: network.outputs.postgresSubnetId
    privateDnsZoneId: network.outputs.postgresDnsZoneId
    isProd: isProd
    logAnalyticsId: monitoring.outputs.workspaceId
  }
}

module documents 'modules/documents.bicep' = {
  name: 'documents'
  params: {
    prefix: prefix
    compactPrefix: compactPrefix
    location: location
    tags: tags
    isProd: isProd
    principalId: identity.outputs.principalId
    appsSubnetId: network.outputs.appsSubnetId
    logAnalyticsId: monitoring.outputs.workspaceId
  }
}

module apps 'modules/containerapps.bicep' = {
  name: 'containerapps'
  params: {
    prefix: prefix
    location: location
    tags: tags
    isProd: isProd
    infrastructureSubnetId: network.outputs.appsSubnetId
    logAnalyticsCustomerId: monitoring.outputs.customerId
    logAnalyticsSharedKey: monitoring.outputs.sharedKey
    appInsightsConnectionString: monitoring.outputs.appInsightsConnectionString
    identityId: identity.outputs.identityId
    identityClientId: identity.outputs.clientId
    registryServer: identity.outputs.registryLoginServer
    keyVaultUri: secrets.outputs.vaultUri
    apiImage: apiImage
    dbHost: database.outputs.fqdn
    dbName: database.outputs.databaseName
    dbAdminLogin: postgresAdminLogin
    entraTenantId: entraTenantId
    entraApiAudiences: entraApiAudiences
    webBaseUrl: webBaseUrl
    notifyMailbox: notifyMailbox
    documentAccountUrl: documents.outputs.blobAccountUrl
    documentContainer: documents.outputs.containerName
    documentOcrEndpoint: documents.outputs.ocrEndpoint
    documentMailboxes: documentMailboxes
    aiProvider: aiProvider
  }
}

module web 'modules/staticweb.bicep' = {
  name: 'web'
  params: {
    prefix: prefix
    tags: tags
    apiResourceId: apps.outputs.apiResourceId
  }
}

output apiUrl string = apps.outputs.apiUrl
output webUrl string = web.outputs.url
output registryLoginServer string = identity.outputs.registryLoginServer
output migrateJobName string = apps.outputs.migrateJobName
