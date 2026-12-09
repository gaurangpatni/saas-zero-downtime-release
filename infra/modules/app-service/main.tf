# App Service plan (Linux), web app (production slot) and a staging slot.
#
# Release flow (pipelines/azure-devops): deploy the new zip package to "staging",
# run the expand migration, smoke-test the slot, start a swap with preview,
# wait for approval, complete the swap. Rollback = swap the slots back.

locals {
  # Sticky settings: same names on both slots, different values per slot.
  sticky_names = sort(keys(var.production_slot_settings))

  # Applied to both slots. Settings that differ per slot are sticky (above).
  common_settings = merge(var.app_settings, {
    # Zip deploy: App Service installs requirements.txt (hash-locked) during
    # the deployment, before the slot starts the new code.
    SCM_DO_BUILD_DURING_DEPLOYMENT = "true"
    # Before a swap, App Service sends requests to this path on every
    # instance of the source slot and swaps only after it answers 200.
    WEBSITE_SWAP_WARMUP_PING_PATH     = "/readyz"
    WEBSITE_SWAP_WARMUP_PING_STATUSES = "200"
  })
}

resource "azurerm_service_plan" "this" {
  #checkov:skip=CKV_AZURE_212:Instance count is a variable; envs/prod sets 3. Dev runs 1 instance to keep cost down.
  #checkov:skip=CKV_AZURE_225:Zone balancing is a variable; prod enables it. Dev does not need zone redundancy.
  name                   = var.service_plan_name
  resource_group_name    = var.resource_group_name
  location               = var.location
  os_type                = "Linux"
  sku_name               = var.sku_name
  worker_count           = var.worker_count
  zone_balancing_enabled = var.zone_balancing_enabled
  tags                   = var.tags
}

resource "azurerm_linux_web_app" "this" {
  #checkov:skip=CKV_AZURE_13:Customer-facing SaaS with its own sign-in; App Service Authentication would also block health probes and the public pages.
  #checkov:skip=CKV_AZURE_17:Browsers do not present client certificates to a public SaaS site.
  #checkov:skip=CKV_AZURE_88:Stateless app; no Azure Files share is mounted.
  #checkov:skip=CKV_AZURE_222:Public website by design. Private endpoint + Front Door is a documented next step.
  name                                           = var.name
  resource_group_name                            = var.resource_group_name
  location                                       = var.location
  service_plan_id                                = azurerm_service_plan.this.id
  https_only                                     = true
  client_affinity_enabled                        = false # no ARR cookie: any instance serves any request, so a swap moves everyone
  ftp_publish_basic_authentication_enabled       = false
  webdeploy_publish_basic_authentication_enabled = false
  key_vault_reference_identity_id                = var.identity_id
  tags                                           = var.tags

  identity {
    type         = "UserAssigned"
    identity_ids = [var.identity_id]
  }

  site_config {
    always_on                         = true
    http2_enabled                     = true
    ftps_state                        = "Disabled"
    minimum_tls_version               = "1.3"
    health_check_path                 = var.health_check_path
    health_check_eviction_time_in_min = 5
    app_command_line                  = var.startup_command

    application_stack {
      python_version = var.python_version
    }
  }

  app_settings = merge(local.common_settings, var.production_slot_settings)

  sticky_settings {
    app_setting_names = local.sticky_names
  }

  logs {
    detailed_error_messages = true
    failed_request_tracing  = true

    http_logs {
      file_system {
        retention_in_days = 7
        retention_in_mb   = 35
      }
    }
  }

  lifecycle {
    precondition {
      condition     = toset(keys(var.production_slot_settings)) == toset(keys(var.staging_slot_settings))
      error_message = "production_slot_settings and staging_slot_settings must have the same keys."
    }
  }
}

resource "azurerm_linux_web_app_slot" "staging" {
  #checkov:skip=CKV_AZURE_13:Same as the production slot: the app handles sign-in itself.
  #checkov:skip=CKV_AZURE_17:Same as the production slot.
  #checkov:skip=CKV_AZURE_88:Same as the production slot.
  #checkov:skip=CKV_AZURE_222:The staging slot must be reachable by the pipeline smoke test from a hosted agent.
  name                                           = "staging"
  app_service_id                                 = azurerm_linux_web_app.this.id
  https_only                                     = true
  client_affinity_enabled                        = false
  ftp_publish_basic_authentication_enabled       = false
  webdeploy_publish_basic_authentication_enabled = false
  key_vault_reference_identity_id                = var.identity_id
  tags                                           = var.tags

  identity {
    type         = "UserAssigned"
    identity_ids = [var.identity_id]
  }

  site_config {
    always_on                         = true
    http2_enabled                     = true
    ftps_state                        = "Disabled"
    minimum_tls_version               = "1.3"
    health_check_path                 = var.health_check_path
    health_check_eviction_time_in_min = 5
    app_command_line                  = var.startup_command

    application_stack {
      python_version = var.python_version
    }
  }

  app_settings = merge(local.common_settings, var.staging_slot_settings)

  logs {
    detailed_error_messages = true
    failed_request_tracing  = true

    http_logs {
      file_system {
        retention_in_days = 7
        retention_in_mb   = 35
      }
    }
  }
}

# Platform logs of both slots to Log Analytics.
resource "azurerm_monitor_diagnostic_setting" "app" {
  for_each = {
    production = azurerm_linux_web_app.this.id
    staging    = azurerm_linux_web_app_slot.staging.id
  }

  name                       = "to-log-analytics"
  target_resource_id         = each.value
  log_analytics_workspace_id = var.log_analytics_workspace_id

  enabled_log {
    category = "AppServiceHTTPLogs"
  }

  enabled_log {
    category = "AppServiceConsoleLogs"
  }

  enabled_log {
    category = "AppServicePlatformLogs"
  }

  enabled_metric {
    category = "AllMetrics"
  }
}
