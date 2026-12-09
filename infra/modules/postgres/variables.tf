variable "name" {
  description = "Server name (globally unique; becomes <name>.postgres.database.azure.com)."
  type        = string

  validation {
    condition     = can(regex("^[a-z0-9][a-z0-9-]{1,61}[a-z0-9]$", var.name))
    error_message = "Use 3-63 lowercase letters, digits and hyphens."
  }
}

variable "resource_group_name" {
  description = "Resource group for the server."
  type        = string
}

variable "location" {
  description = "Azure region."
  type        = string
}

variable "postgres_version" {
  description = "PostgreSQL major version. CI tests the app against the same major version."
  type        = string
  default     = "17"
}

variable "sku_name" {
  description = "Compute tier and size, for example B_Standard_B1ms (burstable, dev) or GP_Standard_D2ds_v5 (prod)."
  type        = string
  default     = "B_Standard_B1ms"
}

variable "storage_mb" {
  description = "Storage size in MB."
  type        = number
  default     = 32768
}

variable "backup_retention_days" {
  description = "Point-in-time restore window in days (7-35)."
  type        = number
  default     = 7

  validation {
    condition     = var.backup_retention_days >= 7 && var.backup_retention_days <= 35
    error_message = "backup_retention_days must be 7-35."
  }
}

variable "geo_redundant_backup_enabled" {
  description = "Copy backups to the paired region. Can only be set when the server is created."
  type        = bool
  default     = false
}

variable "high_availability_enabled" {
  description = "Zone-redundant standby (General Purpose or Memory Optimized only)."
  type        = bool
  default     = false
}

variable "administrator_login" {
  description = "Administrator user name. The app uses it too in this sample; see README Limitations."
  type        = string
  default     = "casewren_admin"
}

variable "administrator_password_wo" {
  description = "Administrator password. Write-only and ephemeral: sent to Azure, never stored in Terraform state or plan."
  type        = string
  sensitive   = true
  ephemeral   = true
}

variable "administrator_password_version" {
  description = "Increase by one to send a new password (rotation)."
  type        = number
  default     = 1
}

variable "database_name" {
  description = "Application database."
  type        = string
  default     = "casewren"
}

variable "allow_azure_services" {
  description = "Firewall rule 0.0.0.0 that admits connections from Azure services, including App Service. See docs/adr and README Limitations."
  type        = bool
  default     = true
}

variable "log_analytics_workspace_id" {
  description = "Workspace for PostgreSQL server logs."
  type        = string
}

variable "tags" {
  description = "Tags for every resource."
  type        = map(string)
  default     = {}
}
