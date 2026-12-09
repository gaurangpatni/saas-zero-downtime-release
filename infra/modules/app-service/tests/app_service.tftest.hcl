# Unit tests with a mocked azurerm provider: no Azure login needed.

mock_provider "azurerm" {
  mock_resource "azurerm_service_plan" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-test/providers/Microsoft.Web/serverFarms/asp-test"
    }
  }

  mock_resource "azurerm_linux_web_app" {
    defaults = {
      id               = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-test/providers/Microsoft.Web/sites/app-casewren-test"
      default_hostname = "app-casewren-test.azurewebsites.net"
    }
  }

  mock_resource "azurerm_linux_web_app_slot" {
    defaults = {
      id               = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-test/providers/Microsoft.Web/sites/app-casewren-test/slots/staging"
      default_hostname = "app-casewren-test-staging.azurewebsites.net"
    }
  }
}

variables {
  name                       = "app-casewren-test"
  service_plan_name          = "asp-casewren-test"
  resource_group_name        = "rg-casewren-test"
  location                   = "eastus2"
  identity_id                = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-test/providers/Microsoft.ManagedIdentity/userAssignedIdentities/id-test"
  log_analytics_workspace_id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-test/providers/Microsoft.OperationalInsights/workspaces/log-test"
  app_settings = {
    DATABASE_URL = "@Microsoft.KeyVault(SecretUri=https://kv-test.vault.azure.net/secrets/database-url)"
  }
  production_slot_settings = {
    SLOT_NAME       = "production"
    PUBLIC_BASE_URL = "https://app-casewren-test.azurewebsites.net"
  }
  staging_slot_settings = {
    SLOT_NAME       = "staging"
    PUBLIC_BASE_URL = "https://app-casewren-test-staging.azurewebsites.net"
  }
}

run "staging_slot_exists_on_a_plan_that_supports_slots" {
  command = plan

  assert {
    condition     = azurerm_linux_web_app_slot.staging.name == "staging"
    error_message = "The release pipeline deploys to a slot named staging."
  }

  assert {
    condition     = azurerm_service_plan.this.os_type == "Linux" && azurerm_service_plan.this.sku_name == "P0v3"
    error_message = "Default plan must be Linux P0v3."
  }
}

run "slot_specific_settings_are_sticky" {
  command = plan

  assert {
    condition     = toset(azurerm_linux_web_app.this.sticky_settings[0].app_setting_names) == toset(["PUBLIC_BASE_URL", "SLOT_NAME"])
    error_message = "SLOT_NAME and PUBLIC_BASE_URL must stay with their slot on a swap."
  }

  assert {
    condition     = azurerm_linux_web_app.this.app_settings["SLOT_NAME"] == "production" && azurerm_linux_web_app_slot.staging.app_settings["SLOT_NAME"] == "staging"
    error_message = "Each slot must get its own sticky values."
  }

  assert {
    condition     = !contains(azurerm_linux_web_app.this.sticky_settings[0].app_setting_names, "DATABASE_URL")
    error_message = "DATABASE_URL must NOT be sticky: both slots share the database during a release."
  }

  assert {
    condition     = azurerm_linux_web_app.this.app_settings["DATABASE_URL"] == azurerm_linux_web_app_slot.staging.app_settings["DATABASE_URL"]
    error_message = "Both slots must use the same database."
  }
}

run "swap_waits_for_readiness_and_health_check_is_on" {
  command = plan

  assert {
    condition     = azurerm_linux_web_app_slot.staging.app_settings["WEBSITE_SWAP_WARMUP_PING_PATH"] == "/readyz" && azurerm_linux_web_app_slot.staging.app_settings["WEBSITE_SWAP_WARMUP_PING_STATUSES"] == "200"
    error_message = "Swap warm-up must wait for /readyz to answer 200."
  }

  assert {
    condition     = azurerm_linux_web_app.this.site_config[0].health_check_path == "/healthz" && azurerm_linux_web_app_slot.staging.site_config[0].health_check_path == "/healthz"
    error_message = "Both slots need the liveness health check."
  }

  assert {
    condition     = azurerm_linux_web_app.this.client_affinity_enabled == false
    error_message = "ARR affinity must be off so a swap moves every user."
  }
}

run "secure_defaults_on_both_slots" {
  command = plan

  assert {
    condition     = azurerm_linux_web_app.this.https_only && azurerm_linux_web_app_slot.staging.https_only
    error_message = "HTTPS only on both slots."
  }

  assert {
    condition     = azurerm_linux_web_app.this.site_config[0].minimum_tls_version == "1.3" && azurerm_linux_web_app_slot.staging.site_config[0].ftps_state == "Disabled"
    error_message = "TLS 1.3 minimum and no FTP."
  }

  assert {
    condition     = azurerm_linux_web_app.this.key_vault_reference_identity_id == var.identity_id && azurerm_linux_web_app_slot.staging.key_vault_reference_identity_id == var.identity_id
    error_message = "Key Vault references must use the managed identity on both slots."
  }

  assert {
    condition     = length(azurerm_monitor_diagnostic_setting.app) == 2
    error_message = "Both slots must send logs to Log Analytics."
  }
}

run "both_slots_run_the_same_python_code_package" {
  command = plan

  assert {
    condition     = azurerm_linux_web_app.this.site_config[0].application_stack[0].python_version == "3.13" && azurerm_linux_web_app_slot.staging.site_config[0].application_stack[0].python_version == "3.13"
    error_message = "Both slots must run Python 3.13, the same as CI."
  }

  assert {
    condition     = azurerm_linux_web_app.this.site_config[0].app_command_line == azurerm_linux_web_app_slot.staging.site_config[0].app_command_line && strcontains(azurerm_linux_web_app_slot.staging.site_config[0].app_command_line, "gunicorn --config gunicorn.conf.py")
    error_message = "Both slots must start the package the same way, with gunicorn and gunicorn.conf.py."
  }

  assert {
    condition     = azurerm_linux_web_app_slot.staging.app_settings["SCM_DO_BUILD_DURING_DEPLOYMENT"] == "true"
    error_message = "App Service must install requirements.txt during the zip deployment."
  }
}

run "rejects_plans_without_slots" {
  command = plan

  variables {
    sku_name = "B1"
  }

  expect_failures = [var.sku_name]
}

run "rejects_mismatched_sticky_settings" {
  command = plan

  variables {
    staging_slot_settings = {
      SLOT_NAME = "staging"
    }
  }

  expect_failures = [azurerm_linux_web_app.this]
}
