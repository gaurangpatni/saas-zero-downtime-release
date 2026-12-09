output "log_analytics_workspace_id" {
  description = "Resource ID of the Log Analytics workspace."
  value       = azurerm_log_analytics_workspace.this.id
}

output "application_insights_id" {
  description = "Resource ID of Application Insights."
  value       = azurerm_application_insights.this.id
}

output "application_insights_connection_string" {
  description = "Connection string for an SDK or OpenTelemetry exporter (not used by the app yet; see README next steps)."
  value       = azurerm_application_insights.this.connection_string
  sensitive   = true
}

output "availability_test_ids" {
  description = "Availability test IDs by name."
  value       = { for k, t in azurerm_application_insights_standard_web_test.this : k => t.id }
}
