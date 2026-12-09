output "resource_group_name" {
  description = "Resource group; the release pipeline variable ResourceGroupName."
  value       = azurerm_resource_group.this.name
}

output "web_app_name" {
  description = "Web app name; the release pipeline variable WebAppName."
  value       = module.app_service.web_app_name
}

output "production_url" {
  description = "Production slot URL."
  value       = module.app_service.production_url
}

output "staging_url" {
  description = "Staging slot URL (smoke tests and swap with preview)."
  value       = module.app_service.staging_url
}

output "key_vault_name" {
  description = "Key Vault holding the database-url secret; the release pipeline variable KeyVaultName."
  value       = azurerm_key_vault.this.name
}

output "postgres_server_name" {
  description = "PostgreSQL server; the release pipeline variable PostgresServerName."
  value       = module.postgres.name
}

output "sticky_setting_names" {
  description = "App settings that stay with their slot on a swap."
  value       = module.app_service.sticky_setting_names
}
