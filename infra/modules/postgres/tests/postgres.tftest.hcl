# Unit tests with a mocked azurerm provider: no Azure login needed.

mock_provider "azurerm" {
  mock_resource "azurerm_postgresql_flexible_server" {
    defaults = {
      id   = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-test/providers/Microsoft.DBforPostgreSQL/flexibleServers/psql-test"
      fqdn = "psql-test.postgres.database.azure.com"
    }
  }
}

variables {
  name                       = "psql-casewren-test"
  resource_group_name        = "rg-casewren-test"
  location                   = "eastus2"
  administrator_password_wo  = "test-only-not-a-secret"
  log_analytics_workspace_id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-test/providers/Microsoft.OperationalInsights/workspaces/log-test"
}

run "same_major_version_as_ci" {
  command = plan

  # .github/workflows/ci.yml runs the tests and the release test on PostgreSQL 17 (PG_MAJOR).
  assert {
    condition     = azurerm_postgresql_flexible_server.this.version == "17"
    error_message = "Keep the Azure PostgreSQL major version equal to CI (PG_MAJOR 17 in .github/workflows/ci.yml)."
  }
}

run "tls_required_and_slow_queries_logged" {
  command = plan

  assert {
    condition     = azurerm_postgresql_flexible_server_configuration.require_tls.value == "on"
    error_message = "require_secure_transport must be on."
  }

  assert {
    condition     = azurerm_postgresql_flexible_server_configuration.log_min_duration.value == "1000"
    error_message = "Statements slower than 1 s must be logged."
  }

  assert {
    condition     = azurerm_monitor_diagnostic_setting.this.log_analytics_workspace_id == var.log_analytics_workspace_id
    error_message = "Server logs must go to the workspace."
  }
}

run "password_is_write_only" {
  command = plan

  assert {
    condition     = azurerm_postgresql_flexible_server.this.administrator_password == null
    error_message = "Use administrator_password_wo so the password never reaches state."
  }

  assert {
    condition     = azurerm_postgresql_flexible_server.this.administrator_password_wo_version == 1
    error_message = "Password version must default to 1."
  }
}

run "dev_defaults_no_ha_one_firewall_rule" {
  command = plan

  assert {
    condition     = length(azurerm_postgresql_flexible_server.this.high_availability) == 0
    error_message = "No HA by default."
  }

  assert {
    condition     = length(azurerm_postgresql_flexible_server_firewall_rule.azure_services) == 1
    error_message = "Azure services rule expected by default."
  }
}

run "prod_settings" {
  command = plan

  variables {
    sku_name                     = "GP_Standard_D2ds_v5"
    high_availability_enabled    = true
    geo_redundant_backup_enabled = true
    backup_retention_days        = 35
    allow_azure_services         = false
  }

  assert {
    condition     = azurerm_postgresql_flexible_server.this.high_availability[0].mode == "ZoneRedundant"
    error_message = "Prod uses a zone-redundant standby."
  }

  assert {
    condition     = length(azurerm_postgresql_flexible_server_firewall_rule.azure_services) == 0
    error_message = "No firewall rule when allow_azure_services is false."
  }
}

run "rejects_short_backup_window" {
  command = plan

  variables {
    backup_retention_days = 3
  }

  expect_failures = [var.backup_retention_days]
}
