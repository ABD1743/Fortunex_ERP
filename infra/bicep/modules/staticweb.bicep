// Web client on Azure Static Web Apps. Its linked backend proxies /api/* to the API container
// app, so browser and API share one origin (no CORS) and the API keeps no browser cookies.
param prefix string
param tags object
param apiResourceId string

@description('Static Web Apps is offered in a few regions only; East Asia is closest to Dhaka and Hong Kong.')
param location string = 'eastasia'

resource site 'Microsoft.Web/staticSites@2023-12-01' = {
  name: 'swa-${prefix}'
  location: location
  tags: tags
  sku: { name: 'Standard', tier: 'Standard' }
  properties: {}
}

resource backend 'Microsoft.Web/staticSites/linkedBackends@2023-12-01' = {
  parent: site
  name: 'api'
  properties: {
    backendResourceId: apiResourceId
    region: resourceGroup().location
  }
}

output url string = 'https://${site.properties.defaultHostname}'
