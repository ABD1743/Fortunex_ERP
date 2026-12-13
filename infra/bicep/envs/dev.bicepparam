using '../main.bicep'

param environmentName = 'dev'
param apiImage = 'fxerpdevacr.azurecr.io/fortunex-api:latest'
param entraTenantId = readEnvironmentVariable('FX_ENTRA_TENANT_ID')
param entraApiAudiences = readEnvironmentVariable('FX_ENTRA_API_AUDIENCES', 'api://fortunex-erp-dev')
// Notification e-mail: both empty keeps notifications in-app only.
param webBaseUrl = readEnvironmentVariable('FX_WEB_BASE_URL', '')
param notifyMailbox = readEnvironmentVariable('FX_NOTIFY_MAILBOX', '')
param documentMailboxes = readEnvironmentVariable('FX_DOCUMENT_MAILBOXES', '')
param aiProvider = readEnvironmentVariable('FX_AI_PROVIDER', 'none')
// Secrets come from the pipeline's environment (GitHub environment secrets), never from files.
param postgresAdminPassword = readEnvironmentVariable('FX_PG_ADMIN_PASSWORD')
param dbAppPassword = readEnvironmentVariable('FX_DB_APP_PASSWORD')
param djangoSecretKey = readEnvironmentVariable('FX_DJANGO_SECRET_KEY')
param fieldEncryptionKeys = readEnvironmentVariable('FX_FIELD_ENCRYPTION_KEYS')
