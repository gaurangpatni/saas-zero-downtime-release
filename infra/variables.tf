variable "environment" {
  description = "Environment name: dev or prod. Used in names and tags."
  type        = string

  validation {
    condition     = contains(["dev", "prod"], var.environment)
    error_message = "environment must be dev or prod."
  }
}

variable "location" {
  description = "Azure region for every resource."
  type        = string
  default     = "eastus2"
}

variable "workload" {
  description = "Short product name used in resource names."
  type        = string
  default     = "casewren"
}

variable "app_service_sku" {
  description = "App Service plan SKU (Standard S1 or higher for slots)."
  type        = string
  default     = "P0v3"
}

variable "app_worker_count" {
  description = "App Service instances."
  type        = number
  default     = 1
}

variable "app_zone_balancing" {
  description = "Spread App Service instances across zones."
  type        = bool
  default     = false
}

variable "postgres_sku" {
  description = "PostgreSQL flexible server SKU."
  type        = string
  default     = "B_Standard_B1ms"
}

variable "postgres_high_availability" {
  description = "Zone-redundant standby for PostgreSQL (not available on Burstable)."
  type        = bool
  default     = false
}

variable "postgres_geo_backup" {
  description = "Geo-redundant PostgreSQL backups."
  type        = bool
  default     = false
}

variable "postgres_backup_retention_days" {
  description = "PostgreSQL point-in-time restore window in days."
  type        = number
  default     = 7
}

variable "db_password_version" {
  description = "Increase by one and apply to generate a new database password and update both PostgreSQL and the Key Vault secret."
  type        = number
  default     = 1
}

variable "alert_email" {
  description = "E-mail for availability and error alerts (optional)."
  type        = string
  default     = null
}

variable "release_pipeline_principal_id" {
  description = "Object ID of the Azure DevOps service connection's identity (optional). Gets Key Vault Secrets User for the migration stage."
  type        = string
  default     = null
}

variable "tags" {
  description = "Extra tags for every resource."
  type        = map(string)
  default     = {}
}
