// Container Apps environment, the API app and its jobs (migrations, audit sealing, approval
// deadlines, notification e-mail, partitions and retention).
param prefix string
param location string
param tags object
param isProd bool
param infrastructureSubnetId string
param logAnalyticsCustomerId string
@secure()
param logAnalyticsSharedKey string
param appInsightsConnectionString string
param identityId string
param identityClientId string
param registryServer string
param keyVaultUri string
param apiImage string
param dbHost string
param dbName string
param dbAdminLogin string
param entraTenantId string
param entraApiAudiences string
@description('Web app address for links in notification e-mails; empty disables e-mail')
param webBaseUrl string = ''
@description('Shared mailbox notification e-mails are sent from; empty disables e-mail')
param notifyMailbox string = ''
@description('Blob endpoint of the document storage account')
param documentAccountUrl string
param documentContainer string
@description('Azure AI Document Intelligence endpoint (OCR)')
param documentOcrEndpoint string
@description('Intake mailboxes: mailbox=COMPANY,…; empty disables mailbox intake')
param documentMailboxes string = ''
@description('AI model provider; gemini needs the ai-gemini-api-key secret in the key vault')
@allowed(['none', 'gemini'])
param aiProvider string = 'none'

var apiName = 'ca-${prefix}-api'

// E-mail needs both a sender mailbox and the web address for links; otherwise notifications stay in-app.
var emailEnabled = !empty(notifyMailbox) && !empty(webBaseUrl)

resource environment 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: 'cae-${prefix}'
  location: location
  tags: tags
  properties: {
    vnetConfiguration: { infrastructureSubnetId: infrastructureSubnetId, internal: false }
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: { customerId: logAnalyticsCustomerId, sharedKey: logAnalyticsSharedKey }
    }
    zoneRedundant: isProd
    workloadProfiles: [{ name: 'Consumption', workloadProfileType: 'Consumption' }]
  }
}

var apiHost = '${apiName}.${environment.properties.defaultDomain}'

// Key Vault references resolved by the managed identity at revision start.
var aiSecretNames = aiProvider == 'gemini' ? ['ai-gemini-api-key'] : []
var apiSecrets = map(concat(['django-secret-key', 'field-encryption-keys', 'db-app-password'], aiSecretNames), n => { name: n, keyVaultUrl: '${keyVaultUri}secrets/${n}', identity: identityId })
var jobSecrets = map(concat(['django-secret-key', 'field-encryption-keys', 'db-admin-password', 'db-app-password'], aiSecretNames), n => { name: n, keyVaultUrl: '${keyVaultUri}secrets/${n}', identity: identityId })

var commonEnv = concat([
  { name: 'DJANGO_SETTINGS_MODULE', value: 'config.settings.prod' }
  { name: 'DJANGO_SECRET_KEY', secretRef: 'django-secret-key' }
  { name: 'FIELD_ENCRYPTION_KEYS', secretRef: 'field-encryption-keys' }
  { name: 'DJANGO_ALLOWED_HOSTS', value: apiHost }
  { name: 'DB_HOST', value: dbHost }
  { name: 'DB_NAME', value: dbName }
  { name: 'DB_SSLMODE', value: 'require' }
  { name: 'ENTRA_TENANT_ID', value: entraTenantId }
  { name: 'ENTRA_API_AUDIENCES', value: entraApiAudiences }
  { name: 'APPLICATIONINSIGHTS_CONNECTION_STRING', value: appInsightsConnectionString }
  { name: 'AZURE_CLIENT_ID', value: identityClientId }
  { name: 'EMAIL_SENDER', value: emailEnabled ? 'fortunex.platform.notifications.channels.graph.GraphEmailSender' : '' }
  { name: 'NOTIFY_MAILBOX', value: emailEnabled ? notifyMailbox : '' }
  { name: 'WEB_BASE_URL', value: webBaseUrl }
  { name: 'DOCUMENT_STORAGE', value: 'azure' }
  { name: 'DOCUMENT_STORAGE_ACCOUNT_URL', value: documentAccountUrl }
  { name: 'DOCUMENT_CONTAINER', value: documentContainer }
  { name: 'DOCUMENT_SCANNER', value: 'defender' }
  { name: 'DOCUMENT_OCR', value: 'azure' }
  { name: 'DOCUMENT_OCR_ENDPOINT', value: documentOcrEndpoint }
  { name: 'DOCUMENT_MAILBOXES', value: documentMailboxes }
  { name: 'AI_PROVIDER', value: aiProvider }
], aiProvider == 'gemini' ? [{ name: 'AI_GEMINI_API_KEY', secretRef: 'ai-gemini-api-key' }] : [])

var ownerEnv = concat(commonEnv, [
  { name: 'DB_USER', value: dbAdminLogin }
  { name: 'DB_PASSWORD', secretRef: 'db-admin-password' }
  { name: 'DB_APPLICATION_NAME', value: 'fortunex-jobs' }
])

var registries = [{ server: registryServer, identity: identityId }]

resource api 'Microsoft.App/containerApps@2024-03-01' = {
  name: apiName
  location: location
  tags: tags
  identity: { type: 'UserAssigned', userAssignedIdentities: { '${identityId}': {} } }
  properties: {
    environmentId: environment.id
    workloadProfileName: 'Consumption'
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: { external: true, targetPort: 8000, transport: 'auto', allowInsecure: false }
      registries: registries
      secrets: apiSecrets
    }
    template: {
      containers: [
        {
          name: 'api'
          image: apiImage
          resources: { cpu: json('1.0'), memory: '2Gi' }
          env: concat(commonEnv, [
            { name: 'DB_USER', value: 'fx_app' }
            { name: 'DB_PASSWORD', secretRef: 'db-app-password' }
          ])
          probes: [
            // Host header set explicitly: probes otherwise use the pod IP, which ALLOWED_HOSTS rejects.
            {
              type: 'Liveness'
              httpGet: { path: '/health/live', port: 8000, httpHeaders: [{ name: 'Host', value: apiHost }] }
              periodSeconds: 15
            }
            {
              type: 'Readiness'
              httpGet: { path: '/health/ready', port: 8000, httpHeaders: [{ name: 'Host', value: apiHost }] }
              periodSeconds: 10
            }
          ]
        }
      ]
      scale: {
        minReplicas: isProd ? 2 : 1
        maxReplicas: isProd ? 10 : 3
        rules: [{ name: 'http', http: { metadata: { concurrentRequests: '50' } } }]
      }
    }
  }
}

// Pre-deploy job: roles, migrations, grants for new tables, partitions, tenancy seed. Idempotent.
resource migrateJob 'Microsoft.App/jobs@2024-03-01' = {
  name: 'caj-${prefix}-migrate'
  location: location
  tags: tags
  identity: { type: 'UserAssigned', userAssignedIdentities: { '${identityId}': {} } }
  properties: {
    environmentId: environment.id
    workloadProfileName: 'Consumption'
    configuration: {
      triggerType: 'Manual'
      replicaTimeout: 1800
      replicaRetryLimit: 0
      manualTriggerConfig: { parallelism: 1, replicaCompletionCount: 1 }
      registries: registries
      secrets: jobSecrets
    }
    template: {
      containers: [
        {
          name: 'migrate'
          image: apiImage
          resources: { cpu: json('0.5'), memory: '1Gi' }
          command: ['/bin/sh', '-c']
          args: [
            'python manage.py bootstrap_db_roles && python manage.py migrate --noinput && python manage.py bootstrap_db_roles && python manage.py ensure_audit_partitions && python manage.py bootstrap_group && python manage.py sync_permissions && python manage.py seed_access && python manage.py seed_approval_policies && python manage.py seed_document_types && python manage.py seed_ai_prompts'
          ]
          env: concat(ownerEnv, [{ name: 'DB_APP_PASSWORD', secretRef: 'db-app-password' }])
        }
      ]
    }
  }
}

resource sealJob 'Microsoft.App/jobs@2024-03-01' = {
  name: 'caj-${prefix}-audit-seal'
  location: location
  tags: tags
  identity: { type: 'UserAssigned', userAssignedIdentities: { '${identityId}': {} } }
  properties: {
    environmentId: environment.id
    workloadProfileName: 'Consumption'
    configuration: {
      triggerType: 'Schedule'
      replicaTimeout: 300
      replicaRetryLimit: 1
      scheduleTriggerConfig: { cronExpression: '* * * * *', parallelism: 1, replicaCompletionCount: 1 }
      registries: registries
      secrets: jobSecrets
    }
    template: {
      containers: [
        {
          name: 'seal'
          image: apiImage
          resources: { cpu: json('0.25'), memory: '0.5Gi' }
          command: ['python', 'manage.py', 'seal_audit_log']
          env: ownerEnv
        }
      ]
    }
  }
}

// SOP approval deadlines (rule R41): reminder at the deadline, escalation the next business day.
resource approvalDeadlineJob 'Microsoft.App/jobs@2024-03-01' = {
  name: 'caj-${prefix}-approval-deadlines'
  location: location
  tags: tags
  identity: { type: 'UserAssigned', userAssignedIdentities: { '${identityId}': {} } }
  properties: {
    environmentId: environment.id
    workloadProfileName: 'Consumption'
    configuration: {
      triggerType: 'Schedule'
      replicaTimeout: 600
      replicaRetryLimit: 1
      scheduleTriggerConfig: { cronExpression: '*/15 * * * *', parallelism: 1, replicaCompletionCount: 1 }
      registries: registries
      secrets: jobSecrets
    }
    template: {
      containers: [
        {
          name: 'approval-deadlines'
          image: apiImage
          resources: { cpu: json('0.25'), memory: '0.5Gi' }
          command: ['python', 'manage.py', 'process_approval_deadlines']
          env: ownerEnv
        }
      ]
    }
  }
}

// Notification e-mail outbox (Microsoft Graph sendMail). At-least-once; each delivery in its own
// transaction, rows claimed with SKIP LOCKED so an overlapping run is harmless.
resource notifyDispatchJob 'Microsoft.App/jobs@2024-03-01' = if (emailEnabled) {
  name: 'caj-${prefix}-notify-dispatch'
  location: location
  tags: tags
  identity: { type: 'UserAssigned', userAssignedIdentities: { '${identityId}': {} } }
  properties: {
    environmentId: environment.id
    workloadProfileName: 'Consumption'
    configuration: {
      triggerType: 'Schedule'
      replicaTimeout: 300
      replicaRetryLimit: 0
      scheduleTriggerConfig: { cronExpression: '* * * * *', parallelism: 1, replicaCompletionCount: 1 }
      registries: registries
      secrets: jobSecrets
    }
    template: {
      containers: [
        {
          name: 'notify-dispatch'
          image: apiImage
          resources: { cpu: json('0.25'), memory: '0.5Gi' }
          command: ['python', 'manage.py', 'dispatch_notifications']
          env: ownerEnv
        }
      ]
    }
  }
}

// Document processing queue: scan, unpack, read/OCR, classify. Each run polls for 55 s so new
// uploads are picked up within seconds; jobs are leased with SKIP LOCKED, so overlaps are harmless.
resource documentJob 'Microsoft.App/jobs@2024-03-01' = {
  name: 'caj-${prefix}-documents'
  location: location
  tags: tags
  identity: { type: 'UserAssigned', userAssignedIdentities: { '${identityId}': {} } }
  properties: {
    environmentId: environment.id
    workloadProfileName: 'Consumption'
    configuration: {
      triggerType: 'Schedule'
      replicaTimeout: 900
      replicaRetryLimit: 0
      scheduleTriggerConfig: { cronExpression: '* * * * *', parallelism: 1, replicaCompletionCount: 1 }
      registries: registries
      secrets: jobSecrets
    }
    template: {
      containers: [
        {
          name: 'documents'
          image: apiImage
          // Reading large PDFs and workbooks needs memory; files are spooled to the replica's disk.
          resources: { cpu: json('1.0'), memory: '2Gi' }
          command: ['python', 'manage.py', 'process_documents', '--duration', '55']
          env: ownerEnv
        }
      ]
    }
  }
}

// AI Platform Core queue: classify, extract, validate, rules, drafts. Drafts only: nothing here saves
// to a business table. Runs are leased with SKIP LOCKED, so overlaps are harmless.
resource aiJob 'Microsoft.App/jobs@2024-03-01' = {
  name: 'caj-${prefix}-ai-runs'
  location: location
  tags: tags
  identity: { type: 'UserAssigned', userAssignedIdentities: { '${identityId}': {} } }
  properties: {
    environmentId: environment.id
    workloadProfileName: 'Consumption'
    configuration: {
      triggerType: 'Schedule'
      replicaTimeout: 900
      replicaRetryLimit: 0
      scheduleTriggerConfig: { cronExpression: '* * * * *', parallelism: 1, replicaCompletionCount: 1 }
      registries: registries
      secrets: jobSecrets
    }
    template: {
      containers: [
        {
          name: 'ai-runs'
          image: apiImage
          resources: { cpu: json('0.5'), memory: '1Gi' }
          command: ['python', 'manage.py', 'process_ai_runs', '--duration', '55']
          env: ownerEnv
        }
      ]
    }
  }
}

// Mailbox intake (Microsoft Graph delta query). Idempotent: an e-mail is taken in once.
resource mailboxJob 'Microsoft.App/jobs@2024-03-01' = if (!empty(documentMailboxes)) {
  name: 'caj-${prefix}-mailboxes'
  location: location
  tags: tags
  identity: { type: 'UserAssigned', userAssignedIdentities: { '${identityId}': {} } }
  properties: {
    environmentId: environment.id
    workloadProfileName: 'Consumption'
    configuration: {
      triggerType: 'Schedule'
      replicaTimeout: 600
      replicaRetryLimit: 0
      scheduleTriggerConfig: { cronExpression: '*/5 * * * *', parallelism: 1, replicaCompletionCount: 1 }
      registries: registries
      secrets: jobSecrets
    }
    template: {
      containers: [
        {
          name: 'mailboxes'
          image: apiImage
          resources: { cpu: json('0.5'), memory: '1Gi' }
          command: ['python', 'manage.py', 'poll_document_mailboxes']
          env: ownerEnv
        }
      ]
    }
  }
}

resource partitionJob 'Microsoft.App/jobs@2024-03-01' = {
  name: 'caj-${prefix}-audit-maint'
  location: location
  tags: tags
  identity: { type: 'UserAssigned', userAssignedIdentities: { '${identityId}': {} } }
  properties: {
    environmentId: environment.id
    workloadProfileName: 'Consumption'
    configuration: {
      triggerType: 'Schedule'
      replicaTimeout: 900
      replicaRetryLimit: 1
      scheduleTriggerConfig: { cronExpression: '15 1 * * *', parallelism: 1, replicaCompletionCount: 1 }
      registries: registries
      secrets: jobSecrets
    }
    template: {
      containers: [
        {
          name: 'maint'
          image: apiImage
          resources: { cpu: json('0.25'), memory: '0.5Gi' }
          command: ['/bin/sh', '-c']
          args: ['python manage.py ensure_audit_partitions && python manage.py verify_audit_chain && python manage.py purge_notifications']
          env: ownerEnv
        }
      ]
    }
  }
}

output apiUrl string = 'https://${apiHost}'
output apiResourceId string = api.id
output migrateJobName string = migrateJob.name
