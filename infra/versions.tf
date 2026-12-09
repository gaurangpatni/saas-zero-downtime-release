terraform {
  # 1.11+: write-only arguments and ephemeral resources keep the database
  # password out of state and plan files.
  required_version = ">= 1.11.0, < 2.0.0"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 4.81"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.7"
    }
  }

  # State is local for this sample (docs/RUNBOOK.md part C runs it once from
  # Azure Cloud Shell). For a team, add a backend "azurerm" block with a
  # storage account, as in the azure-terraform-landing-zone project.
}

provider "azurerm" {
  # Set ARM_SUBSCRIPTION_ID (Cloud Shell: az account show --query id -o tsv).
  storage_use_azuread = true

  features {
    key_vault {
      purge_soft_delete_on_destroy = false
    }
    resource_group {
      prevent_deletion_if_contains_resources = true
    }
  }
}
