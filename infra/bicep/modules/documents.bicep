// Document storage, malware scanning and OCR for Attachment & Document Intake
// (docs/modules/document-intake.md §7–§8).
//
// * Private Blob container; no shared keys, no anonymous access; reachable only from the apps
//   subnet (service endpoint) and trusted Azure services (Defender's scanner).
// * Microsoft Defender for Storage malware scanning on upload; the verdict is written to the
//   blob's index tags, which the worker reads before anything opens the file.
// * Azure AI Document Intelligence (prebuilt-read) for OCR, Entra-only (local auth disabled).
// * The managed identity gets a custom role with exactly the blob actions the app uses.
param prefix string
param compactPrefix string
param location string
param tags object
param isProd bool
param principalId string
param appsSubnetId string
param logAnalyticsId string
@description('Malware scanning cap per month in GB (Defender bills per GB scanned); -1 = no cap')
param malwareScanCapGbPerMonth int = 500

var cognitiveServicesUserRoleId = 'a97b65f3-24c7-4388-baec-2e87ef77a6f2'

resource storage 'Microsoft.Storage/storageAccounts@2023-05-01' = {
  name: '${compactPrefix}docs'
  location: location
  tags: tags
  kind: 'StorageV2'
  sku: { name: isProd ? 'Standard_ZRS' : 'Standard_LRS' }
  properties: {
    accessTier: 'Hot'
    allowBlobPublicAccess: false
    allowSharedKeyAccess: false
    defaultToOAuthAuthentication: true
    minimumTlsVersion: 'TLS1_2'
    supportsHttpsTrafficOnly: true
    publicNetworkAccess: 'Enabled' // restricted by networkAcls below
    networkAcls: {
      defaultAction: 'Deny'
      bypass: 'AzureServices'
      virtualNetworkRules: [{ id: appsSubnetId, action: 'Allow' }]
    }
    encryption: {
      keySource: 'Microsoft.Storage'
      requireInfrastructureEncryption: true
      services: { blob: { enabled: true, keyType: 'Account' } }
    }
  }
}

resource blobService 'Microsoft.Storage/storageAccounts/blobServices@2023-05-01' = {
  parent: storage
  name: 'default'
  properties: {
    deleteRetentionPolicy: { enabled: true, days: isProd ? 30 : 7 }
    containerDeleteRetentionPolicy: { enabled: true, days: isProd ? 30 : 7 }
    isVersioningEnabled: false // blobs are content-addressed and never overwritten
  }
}

resource container 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-05-01' = {
  parent: blobService
  name: 'documents'
  properties: { publicAccess: 'None' }
}

resource defender 'Microsoft.Security/defenderForStorageSettings@2022-12-01-preview' = {
  scope: storage
  name: 'current'
  properties: {
    isEnabled: true
    overrideSubscriptionLevelSettings: true
    malwareScanning: { onUpload: { isEnabled: true, capGBPerMonth: malwareScanCapGbPerMonth } }
    sensitiveDataDiscovery: { isEnabled: false }
  }
}

// Least privilege: read, write and delete blobs, read their index tags (the Defender verdict).
resource blobRole 'Microsoft.Authorization/roleDefinitions@2022-04-01' = {
  name: guid(resourceGroup().id, 'fortunex-document-blobs')
  properties: {
    roleName: 'Fortunex document blobs (${prefix})'
    description: 'Read, write and delete document blobs and read their index tags.'
    type: 'CustomRole'
    assignableScopes: [resourceGroup().id]
    permissions: [
      {
        actions: ['Microsoft.Storage/storageAccounts/blobServices/containers/read']
        dataActions: [
          'Microsoft.Storage/storageAccounts/blobServices/containers/blobs/read'
          'Microsoft.Storage/storageAccounts/blobServices/containers/blobs/write'
          'Microsoft.Storage/storageAccounts/blobServices/containers/blobs/delete'
          'Microsoft.Storage/storageAccounts/blobServices/containers/blobs/tags/read'
        ]
      }
    ]
  }
}

resource blobAccess 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: container
  name: guid(container.id, principalId, blobRole.id)
  properties: {
    principalId: principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: blobRole.id
  }
}

resource ocr 'Microsoft.CognitiveServices/accounts@2024-10-01' = {
  name: 'di-${prefix}'
  location: location
  tags: tags
  kind: 'FormRecognizer'
  sku: { name: 'S0' }
  properties: {
    customSubDomainName: 'di-${prefix}'
    disableLocalAuth: true
    publicNetworkAccess: 'Enabled' // restricted by networkAcls below
    networkAcls: {
      defaultAction: 'Deny'
      virtualNetworkRules: [{ id: appsSubnetId, ignoreMissingVnetServiceEndpoint: false }]
    }
  }
}

resource ocrAccess 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: ocr
  name: guid(ocr.id, principalId, cognitiveServicesUserRoleId)
  properties: {
    principalId: principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', cognitiveServicesUserRoleId)
  }
}

resource storageDiagnostics 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  scope: blobService
  name: 'to-log-analytics'
  properties: {
    workspaceId: logAnalyticsId
    logs: [
      { category: 'StorageRead', enabled: true }
      { category: 'StorageWrite', enabled: true }
      { category: 'StorageDelete', enabled: true }
    ]
  }
}

output blobAccountUrl string = storage.properties.primaryEndpoints.blob
output containerName string = container.name
output ocrEndpoint string = ocr.properties.endpoint
