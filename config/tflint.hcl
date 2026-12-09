# TFLint configuration. Not a dot file, so it survives a web upload; pass it
# explicitly: tflint --init --config "$PWD/config/tflint.hcl"
#             tflint --chdir infra --recursive --config "$PWD/config/tflint.hcl"

config {
  # Lint module calls too, so the root is checked with real module inputs.
  call_module_type = "local"
}

# Built-in Terraform language rules. "all" includes naming conventions,
# documented variables and outputs, and standard module structure.
plugin "terraform" {
  enabled = true
  preset  = "all"
}

# Azure-specific rules: invalid SKUs, regions and similar mistakes that
# `terraform validate` cannot catch.
plugin "azurerm" {
  enabled = true
  version = "0.33.0"
  source  = "github.com/terraform-linters/tflint-ruleset-azurerm"
}

# Not used: prevent_destroy cannot be switched per environment, so it would
# block the documented dev teardown. The database is protected by
# point-in-time backups, Key Vault by soft delete and purge protection.
rule "azurerm_resources_missing_prevent_destroy" {
  enabled = false
}

# Not used: the health check (health_check_path = /healthz) already takes a
# failing instance out of rotation and replaces it. Auto-heal recycles on
# request-count or latency rules, which would also fire during the load
# spike of a swap and restart the instances the swap is moving traffic to.
rule "azurerm_app_service_missing_auto_heal_setting" {
  enabled = false
}
