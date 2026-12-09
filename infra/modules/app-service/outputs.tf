output "web_app_id" {
  description = "Resource ID of the web app (production slot)."
  value       = azurerm_linux_web_app.this.id
}

output "web_app_name" {
  description = "Web app name, used by the release pipeline (WebAppName)."
  value       = azurerm_linux_web_app.this.name
}

output "staging_slot_id" {
  description = "Resource ID of the staging slot."
  value       = azurerm_linux_web_app_slot.staging.id
}

output "production_url" {
  description = "HTTPS URL of the production slot."
  value       = "https://${azurerm_linux_web_app.this.default_hostname}"
}

output "staging_url" {
  description = "HTTPS URL of the staging slot."
  value       = "https://${azurerm_linux_web_app_slot.staging.default_hostname}"
}

output "sticky_setting_names" {
  description = "App settings that stay with their slot on a swap."
  value       = azurerm_linux_web_app.this.sticky_settings[0].app_setting_names
}
