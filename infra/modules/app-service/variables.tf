variable "name" {
  description = "Web app name. Also the start of the default host names: <name>.azurewebsites.net and <name>-staging.azurewebsites.net."
  type        = string

  validation {
    condition     = can(regex("^[a-z0-9][a-z0-9-]{1,50}[a-z0-9]$", var.name))
    error_message = "Use 3-52 lowercase letters, digits and hyphens (the slot suffix must still fit in 60)."
  }
}

variable "service_plan_name" {
  description = "App Service plan name."
  type        = string
}

variable "resource_group_name" {
  description = "Resource group for the plan, the app and its slot."
  type        = string
}

variable "location" {
  description = "Azure region."
  type        = string
}

variable "sku_name" {
  description = "App Service plan SKU. Deployment slots need Standard (S1) or higher; P0v3 is the smallest Premium v3 size."
  type        = string
  default     = "P0v3"

  validation {
    condition     = !contains(["F1", "D1", "B1", "B2", "B3"], var.sku_name)
    error_message = "Free, Shared and Basic plans have no deployment slots."
  }
}

variable "worker_count" {
  description = "Instances in the plan. Both slots run on these instances."
  type        = number
  default     = 1
}

variable "zone_balancing_enabled" {
  description = "Spread instances across availability zones (Premium v3, at least 2 instances; 3 recommended)."
  type        = bool
  default     = false
}

variable "identity_id" {
  description = "User-assigned managed identity used by both slots to read Key Vault references."
  type        = string
}

variable "python_version" {
  description = "Python version of the App Service runtime. Same as CI (PYTHON_VERSION in .github/workflows/ci.yml)."
  type        = string
  default     = "3.13"
}

variable "startup_command" {
  description = "Command App Service runs to start the app from the deployed package."
  type        = string
  default     = "gunicorn --config gunicorn.conf.py --bind=0.0.0.0:8000 'casewren:create_app()'"
}

variable "app_settings" {
  description = "App settings shared by both slots. They move with the code on a swap."
  type        = map(string)
  default     = {}
}

variable "production_slot_settings" {
  description = "Sticky settings for the production slot. They stay with the slot on a swap. Keys must match staging_slot_settings."
  type        = map(string)
}

variable "staging_slot_settings" {
  description = "Sticky settings for the staging slot. Keys must match production_slot_settings."
  type        = map(string)

  validation {
    condition     = length(var.staging_slot_settings) > 0
    error_message = "At least SLOT_NAME must be sticky."
  }
}

variable "health_check_path" {
  description = "Liveness path. App Service takes an instance out of the load balancer when it fails this check."
  type        = string
  default     = "/healthz"
}

variable "log_analytics_workspace_id" {
  description = "Workspace for HTTP, console and platform logs of both slots."
  type        = string
}

variable "tags" {
  description = "Tags for every resource."
  type        = map(string)
  default     = {}
}
