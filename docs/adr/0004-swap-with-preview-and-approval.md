# 0004. Swap with preview and an environment approval, not a direct swap

- Status: accepted
- Date: 2026-12-05

## Context

A direct `Swap Slots` applies production's settings to the staging instances, restarts them, warms them up and switches traffic in one operation. If the new code fails only with production's settings, the failure is found after customers are already on it. The release also needs a human decision point that is recorded, without someone clicking in the portal.

## Decision

The release pipeline (`pipelines/azure-devops/`) uses the two-phase swap:

1. `AzureAppServiceManage@0` with `Action: Start Swap With Preview`: production settings are applied to the staging slot and it restarts there. Customers are still on the old version.
2. The smoke test runs again against the staging URL, now expecting `X-App-Slot: production`.
3. The `CompleteSwap` stage is a deployment job on the `casewren-production` environment. Its approval check (configured in Azure DevOps, not in YAML) holds the run until a person approves.
4. `Action: Complete Swap` switches the routing. Nothing restarts at that moment.
5. Post-swap verification smoke-tests production.

If a step after phase 1 fails or the approval is rejected, the `CancelSwap` stage runs `Cancel Swap` (production never changed). If verification after the swap fails, the `SwapBack` stage runs `Swap Slots` again. Running the pipeline with `action: swap-back` does the same on demand, for example after an alert. Rollback stages have no approval.

## Why

- Problems caused by production settings are found while customers are unaffected.
- The approval is attached to the environment, so it is logged, cannot be skipped by editing the YAML, and can require specific approvers.
- Rollback does not wait for a person: the known-good version is still warm in the other slot.

## Consequences

- While a swap with preview is pending, the staging slot runs with production settings; do not deploy to it until the swap is completed or cancelled.
- The approver needs the smoke-test output; it is in the `SwapWithPreview` stage log.
- Azure DevOps keeps a run waiting for approval up to the check's timeout; a forgotten approval leaves the preview pending. `CancelSwap` handles a rejection; a timeout should be set on the check.
