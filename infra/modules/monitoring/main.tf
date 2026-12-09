# Log Analytics, Application Insights, availability tests and alerts.
#
# The post-swap check in the release pipeline is one probe at one moment;
# the availability tests keep probing both slots' /readyz around the clock,
# and the alerts tell someone when production breaks after a release.

resource "azurerm_log_analytics_workspace" "this" {
  name                = var.log_analytics_name
  resource_group_name = var.resource_group_name
  location            = var.location
  sku                 = "PerGB2018"
  retention_in_days   = var.retention_in_days
  daily_quota_gb      = var.daily_quota_gb
  tags                = var.tags
}

resource "azurerm_application_insights" "this" {
  name                = var.application_insights_name
  resource_group_name = var.resource_group_name
  location            = var.location
  workspace_id        = azurerm_log_analytics_workspace.this.id
  application_type    = "web"
  tags                = var.tags
}

resource "azurerm_monitor_action_group" "this" {
  count = var.alert_email == null ? 0 : 1

  name                = "ag-${var.application_insights_name}"
  resource_group_name = var.resource_group_name
  short_name          = "release"
  tags                = var.tags

  email_receiver {
    name                    = "on-call"
    email_address           = var.alert_email
    use_common_alert_schema = true
  }
}

resource "azurerm_application_insights_standard_web_test" "this" {
  for_each = var.availability_tests

  name                    = "readyz-${each.key}"
  resource_group_name     = var.resource_group_name
  location                = var.location
  application_insights_id = azurerm_application_insights.this.id
  frequency               = 300
  timeout                 = 30
  enabled                 = true
  retry_enabled           = true
  # Azure region IDs used by availability tests: East US, West Europe, Southeast Asia.
  geo_locations = ["us-va-ash-azr", "emea-nl-ams-azr", "apac-sg-sin-azr"]
  tags          = var.tags

  request {
    url = each.value
  }

  validation_rules {
    expected_status_code = 200
    ssl_check_enabled    = true
  }

  lifecycle {
    # Azure adds a hidden-link tag to the web test after creation.
    ignore_changes = [tags]
  }
}

resource "azurerm_monitor_metric_alert" "availability" {
  for_each = azurerm_application_insights_standard_web_test.this

  name                = "readyz-${each.key}-failing"
  resource_group_name = var.resource_group_name
  scopes              = [each.value.id, azurerm_application_insights.this.id]
  description         = "Readiness probe of the ${each.key} slot fails from 2 or more regions."
  severity            = each.key == "production" ? 1 : 3
  tags                = var.tags

  application_insights_web_test_location_availability_criteria {
    web_test_id           = each.value.id
    component_id          = azurerm_application_insights.this.id
    failed_location_count = 2
  }

  dynamic "action" {
    for_each = azurerm_monitor_action_group.this
    content {
      action_group_id = action.value.id
    }
  }
}

resource "azurerm_monitor_metric_alert" "http_5xx" {
  count = var.web_app_id == null ? 0 : 1

  name                = "production-http-5xx"
  resource_group_name = var.resource_group_name
  scopes              = [var.web_app_id]
  description         = "Production slot returned more than 10 server errors in 5 minutes. After a release, the runbook's answer is to swap back."
  severity            = 2
  frequency           = "PT1M"
  window_size         = "PT5M"
  tags                = var.tags

  criteria {
    metric_namespace = "Microsoft.Web/sites"
    metric_name      = "Http5xx"
    aggregation      = "Total"
    operator         = "GreaterThan"
    threshold        = 10
  }

  dynamic "action" {
    for_each = azurerm_monitor_action_group.this
    content {
      action_group_id = action.value.id
    }
  }
}
