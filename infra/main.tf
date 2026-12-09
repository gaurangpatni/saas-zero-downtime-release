# Casewren on Azure App Service with a staging slot for zero-downtime releases.
#
#   resource group
#   ├── user-assigned identity (both slots: Key Vault references)
#   ├── Key Vault (DATABASE_URL secret, read through a Key Vault reference)
#   ├── PostgreSQL flexible server (shared by both slots)
#   ├── Log Analytics + Application Insights (logs, availability tests, alerts)
#   └── App Service plan → web app (production slot) + staging slot

data "azurerm_client_config" "current" {}

resource "random_string" "suffix" {
  length  = 4
  upper   = false
  special = false
}

locals {
  base   = "${var.workload}-${var.environment}"
  suffix = random_string.suffix.result
  tags = merge(var.tags, {
    workload    = var.workload
    environment = var.environment
    managed_by  = "terraform"
  })
  app_name = "app-${local.base}-${local.suffix}"
}

resource "azurerm_resource_group" "this" {
  name     = "rg-${local.base}"
  location = var.location
  tags     = local.tags
}

resource "azurerm_user_assigned_identity" "app" {
  name                = "id-${local.base}-app"
  resource_group_name = azurerm_resource_group.this.name
  location            = azurerm_resource_group.this.location
  tags                = local.tags
}

# ---- Key Vault and the database secret ---------------------------------------------------

resource "azurerm_key_vault" "this" {
  #checkov:skip=CKV_AZURE_109:App Service resolves Key Vault references over the public endpoint unless the app has VNet integration; RBAC limits access instead.
  #checkov:skip=CKV_AZURE_189:Same reason as CKV_AZURE_109.
  #checkov:skip=CKV2_AZURE_32:Private endpoint needs VNet integration for App Service; documented next step.
  name                          = "kv-${var.workload}-${var.environment}-${local.suffix}"
  resource_group_name           = azurerm_resource_group.this.name
  location                      = azurerm_resource_group.this.location
  tenant_id                     = data.azurerm_client_config.current.tenant_id
  sku_name                      = "standard"
  rbac_authorization_enabled    = true
  purge_protection_enabled      = true # deleted vault stays recoverable for 7 days; the name has a random suffix, so a re-deploy is not blocked
  soft_delete_retention_days    = 7
  public_network_access_enabled = true
  tags                          = local.tags

  network_acls {
    bypass         = "AzureServices"
    default_action = "Allow"
  }
}

# Terraform writes the secret, so the identity running Terraform needs this role.
resource "azurerm_role_assignment" "deployer_kv_officer" {
  scope                = azurerm_key_vault.this.id
  role_definition_name = "Key Vault Secrets Officer"
  principal_id         = data.azurerm_client_config.current.object_id
}

resource "azurerm_role_assignment" "app_kv_reader" {
  scope                = azurerm_key_vault.this.id
  role_definition_name = "Key Vault Secrets User"
  principal_id         = azurerm_user_assigned_identity.app.principal_id
}

resource "azurerm_role_assignment" "pipeline_kv_reader" {
  count = var.release_pipeline_principal_id == null ? 0 : 1

  scope                = azurerm_key_vault.this.id
  role_definition_name = "Key Vault Secrets User"
  principal_id         = var.release_pipeline_principal_id
}

# Generated on every run but only sent to Azure when db_password_version
# changes (write-only arguments). Never stored in state or in a plan file.
ephemeral "random_password" "db" {
  length  = 32
  special = true
  # URL-safe characters only: the password is part of DATABASE_URL.
  override_special = "-_"
}

module "postgres" {
  source = "./modules/postgres"

  name                           = "psql-${local.base}-${local.suffix}"
  resource_group_name            = azurerm_resource_group.this.name
  location                       = azurerm_resource_group.this.location
  sku_name                       = var.postgres_sku
  high_availability_enabled      = var.postgres_high_availability
  geo_redundant_backup_enabled   = var.postgres_geo_backup
  backup_retention_days          = var.postgres_backup_retention_days
  administrator_password_wo      = ephemeral.random_password.db.result
  administrator_password_version = var.db_password_version
  log_analytics_workspace_id     = module.monitoring.log_analytics_workspace_id
  tags                           = local.tags
}

resource "azurerm_key_vault_secret" "database_url" {
  #checkov:skip=CKV_AZURE_41:Rotation is driven by db_password_version; an expiry date would break the app without rotating anything.
  name             = "database-url"
  key_vault_id     = azurerm_key_vault.this.id
  content_type     = "text/plain; postgresql-uri"
  value_wo         = "postgresql://${module.postgres.administrator_login}:${ephemeral.random_password.db.result}@${module.postgres.fqdn}:5432/${module.postgres.database_name}?sslmode=require"
  value_wo_version = var.db_password_version
  tags             = local.tags

  depends_on = [azurerm_role_assignment.deployer_kv_officer]
}

# ---- monitoring ------------------------------------------------------------------------------

module "monitoring" {
  source = "./modules/monitoring"

  log_analytics_name        = "log-${local.base}"
  application_insights_name = "appi-${local.base}"
  resource_group_name       = azurerm_resource_group.this.name
  location                  = azurerm_resource_group.this.location
  availability_tests = {
    production = "${module.app_service.production_url}/readyz"
    staging    = "${module.app_service.staging_url}/readyz"
  }
  web_app_id  = module.app_service.web_app_id
  alert_email = var.alert_email
  tags        = local.tags
}

# ---- App Service: production slot + staging slot ---------------------------------------------------

module "app_service" {
  source = "./modules/app-service"

  name                       = local.app_name
  service_plan_name          = "asp-${local.base}"
  resource_group_name        = azurerm_resource_group.this.name
  location                   = azurerm_resource_group.this.location
  sku_name                   = var.app_service_sku
  worker_count               = var.app_worker_count
  zone_balancing_enabled     = var.app_zone_balancing
  identity_id                = azurerm_user_assigned_identity.app.id
  log_analytics_workspace_id = module.monitoring.log_analytics_workspace_id
  tags                       = local.tags

  # Shared by both slots: both talk to the same database during a release.
  app_settings = {
    DATABASE_URL     = "@Microsoft.KeyVault(SecretUri=${azurerm_key_vault_secret.database_url.versionless_id})"
    WEB_CONCURRENCY  = "2"
    PYTHONUNBUFFERED = "1"
  }

  # Sticky: these stay with the slot on a swap (docs/adr/0003).
  production_slot_settings = {
    SLOT_NAME       = "production"
    PUBLIC_BASE_URL = "https://${local.app_name}.azurewebsites.net"
  }
  staging_slot_settings = {
    SLOT_NAME       = "staging"
    PUBLIC_BASE_URL = "https://${local.app_name}-staging.azurewebsites.net"
  }

  depends_on = [azurerm_role_assignment.app_kv_reader]
}
