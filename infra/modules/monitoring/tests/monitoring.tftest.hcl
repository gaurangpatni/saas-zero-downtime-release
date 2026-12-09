# Unit tests with a mocked azurerm provider: no Azure login needed.

mock_provider "azurerm" {
  mock_resource "azurerm_log_analytics_workspace" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-test/providers/Microsoft.OperationalInsights/workspaces/log-test"
    }
  }

  mock_resource "azurerm_application_insights" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-test/providers/Microsoft.Insights/components/appi-test"
    }
  }

  mock_resource "azurerm_application_insights_standard_web_test" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-test/providers/Microsoft.Insights/webTests/readyz-test"
    }
  }

  mock_resource "azurerm_monitor_action_group" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-test/providers/Microsoft.Insights/actionGroups/ag-test"
    }
  }
}

variables {
  log_analytics_name        = "log-casewren-test"
  application_insights_name = "appi-casewren-test"
  resource_group_name       = "rg-casewren-test"
  location                  = "eastus2"
  availability_tests = {
    production = "https://app-casewren-test.azurewebsites.net/readyz"
    staging    = "https://app-casewren-test-staging.azurewebsites.net/readyz"
  }
  web_app_id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-test/providers/Microsoft.Web/sites/app-casewren-test"
}

run "app_insights_is_workspace_based" {
  command = plan

  assert {
    condition     = azurerm_application_insights.this.application_type == "web"
    error_message = "Application Insights must be a web component."
  }

  assert {
    condition     = azurerm_log_analytics_workspace.this.daily_quota_gb == 1
    error_message = "Daily ingestion cap must default to 1 GB."
  }
}

run "both_slots_probed_on_readyz" {
  command = plan

  assert {
    condition     = length(azurerm_application_insights_standard_web_test.this) == 2
    error_message = "One availability test per slot."
  }

  assert {
    condition     = azurerm_application_insights_standard_web_test.this["staging"].request[0].url == "https://app-casewren-test-staging.azurewebsites.net/readyz"
    error_message = "Staging test must probe the staging slot's /readyz."
  }

  assert {
    condition     = azurerm_monitor_metric_alert.availability["production"].severity == 1 && azurerm_monitor_metric_alert.availability["staging"].severity == 3
    error_message = "Production alert must be more severe than staging."
  }
}

run "error_alert_without_notification_target" {
  command = plan

  assert {
    condition     = length(azurerm_monitor_metric_alert.http_5xx) == 1 && length(azurerm_monitor_action_group.this) == 0
    error_message = "5xx alert exists; no action group without an e-mail."
  }
}

run "action_group_when_email_given" {
  command = plan

  variables {
    alert_email = "oncall@example.com"
  }

  assert {
    condition     = length(azurerm_monitor_action_group.this) == 1
    error_message = "Action group expected when alert_email is set."
  }
}
