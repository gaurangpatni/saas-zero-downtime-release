#!/usr/bin/env bash
# Infrastructure and pipeline checks. No Azure login needed.
#
# Usage: bash scripts/gate-iac.sh
#   1. terraform fmt -check, init -backend=false and validate (infra/ and each module)
#   2. terraform test in each module (mock_provider "azurerm": plans against fake data)
#   3. TFLint with config/tflint.hcl (terraform "all" preset + azurerm ruleset)
#   4. Checkov with config/checkov.yaml (Terraform, GitHub Actions, Azure
#      Pipelines); any failed check fails the job
#   5. scripts/check_pipelines.py (Azure Pipelines templates resolve, task inputs)
# TERRAFORM=tofu runs the same steps with OpenTofu.
set -euo pipefail
# shellcheck source=scripts/lib.sh
source "$(dirname "$0")/lib.sh"
TF="${TERRAFORM:-terraform}"
need "$TF" "Run: bash scripts/install-tools.sh terraform"
need tflint "Run: bash scripts/install-tools.sh tflint"
need checkov "Run: bash scripts/install-tools.sh python"
export TF_IN_AUTOMATION=1 TF_INPUT=0

cd "$ROOT"
log "$TF fmt -check"
"$TF" fmt -check -recursive -diff infra

for dir in infra infra/modules/*; do
  log "$TF init + validate: $dir"
  "$TF" -chdir="$dir" init -backend=false -input=false -no-color > /dev/null
  "$TF" -chdir="$dir" validate -no-color
  if [ -d "$dir/tests" ]; then
    log "$TF test: $dir"
    "$TF" -chdir="$dir" test -no-color
  fi
done

log "TFLint"
tflint --init --config "$ROOT/config/tflint.hcl"
(cd infra && tflint --recursive --config "$ROOT/config/tflint.hcl" --format compact)

log "Checkov"
set +e
checkov --directory "$ROOT" --config-file "$ROOT/config/checkov.yaml" \
  --output cli --output junitxml --output-file-path "console,$REPORT_DIR/checkov-junit.xml" 2>&1 \
  | tee "$REPORT_DIR/checkov.log"
rc=${PIPESTATUS[0]}
set -e
[ "$rc" -eq 0 ] || { result "IaC (Checkov)" FAIL "failed checks; see checkov.log"; exit "$rc"; }

log "Azure Pipelines YAML"
python3 "$ROOT/scripts/check_pipelines.py" pipelines/azure-devops/azure-pipelines.yml

result "Infrastructure" PASS "fmt, validate, terraform test, TFLint, Checkov and pipeline check passed"
