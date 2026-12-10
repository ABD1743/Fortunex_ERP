using '../main.bicep'

param environmentName = 'dev'
param apiImage = 'fxerpdevacr.azurecr.io/fortunex-api:latest'
param entraTenantId = readEnvironmentVariable('FX_ENTRA_TENANT_ID')
param entraApiAudiences = readEnvironmentVariable('FX_ENTRA_API_AUDIENCES', 'api://fortunex-erp-dev')
// Secrets come from the pipeline's environment (GitHub environment secrets), never from files.
param postgresAdminPassword = readEnvironmentVariable('FX_PG_ADMIN_PASSWORD')
param dbAppPassword = readEnvironmentVariable('FX_DB_APP_PASSWORD')
param djangoSecretKey = readEnvironmentVariable('FX_DJANGO_SECRET_KEY')
