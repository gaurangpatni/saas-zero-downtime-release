variable "log_analytics_name" {
  description = "Log Analytics workspace name."
  type        = string
}

variable "application_insights_name" {
  description = "Application Insights name (workspace-based)."
  type        = string
}

variable "resource_group_name" {
  description = "Resource group for the monitoring resources."
  type        = string
}

variable "location" {
  description = "Azure region."
  type        = string
}

variable "retention_in_days" {
  description = "Log retention in days."
  type        = number
  default     = 30
}

variable "daily_quota_gb" {
  description = "Daily ingestion cap for the workspace in GB (-1 = no cap). A cap stops a log flood from becoming a surprise bill."
  type        = number
  default     = 1
}

variable "availability_tests" {
  description = "Name => URL. Each URL is probed every 5 minutes from 3 regions and must answer 200, for example the /readyz path of each slot."
  type        = map(string)
  default     = {}
}

variable "web_app_id" {
  description = "Web app (production slot) to alert on when it returns server errors. Null = no alert."
  type        = string
  default     = null
}

variable "alert_email" {
  description = "E-mail address for alerts. Null = alerts are created without a notification target."
  type        = string
  default     = null
}

variable "tags" {
  description = "Tags for every resource."
  type        = map(string)
  default     = {}
}
