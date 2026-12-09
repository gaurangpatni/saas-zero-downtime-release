# 0001. App Service deployment slots, not two separate web apps

- Status: accepted
- Date: 2026-12-05

## Context

A blue/green release needs two copies of the app that can run side by side, and a way to move customer traffic from one to the other in one step. On Azure App Service that can be two separate web apps behind Azure Front Door or Application Gateway (switch by changing the origin), or one web app with a second deployment slot (switch with a slot swap).

## Decision

One Linux web app with a `staging` deployment slot on the same App Service plan (`infra/modules/app-service`). Releases go to `staging`; a swap moves them into production. A rollback is the same swap in the other direction.

## Why

- **The switch is built in.** A swap exchanges the routing of the two slots inside the App Service front end. There is no DNS change and no second load balancer to configure, pay for or keep in sync.
- **App Service warms up the new code before it switches.** With `WEBSITE_SWAP_WARMUP_PING_PATH=/readyz` it sends requests to every instance of the source slot and only swaps after they answer 200. Separate apps would need this logic in the pipeline.
- **Rollback stays warm.** After a swap the previous version keeps running in `staging`, so swapping back is as fast as the swap itself.
- **Fewer resources.** One plan, one app, one set of diagnostic settings and alerts. Separate apps double most of the Terraform.

## Consequences

- Slots need the Standard tier or higher (S1, P0v3 and up); the module rejects Free, Shared and Basic SKUs.
- Both slots share the plan's instances, so a heavy warm-up competes with production for CPU and memory. Size the plan for two copies of the app.
- Both slots use the same database (see 0002), so every schema change must work for the old and the new version at the same time.
- Settings that must not move with a swap have to be marked as slot settings (see 0003).
- A front door (Front Door or Application Gateway) is still useful for WAF and custom domains; it is a next step, not part of the release mechanism.
