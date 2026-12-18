# AO checks and production handoff

A6 owns shared checks. Run `python3 verification/check.py` for immutable inputs, seeds and the CSV grid. With the pinned Git objects available, run `python3 project/reference/ao/r01/screen.py --upstream /path/to/read-only-checkout`. The [source manifest](../project/reference/ao/r01/upstream.json) lists the 14 hashes. Keep PR validation offline after installation.

Run `python3 verification/check.py --release` separately. It must exit nonzero at R01 even when kicad-cli is present. Before replacing the hold, require revision-matched ERC, DRC, pin and placement binding, loaded simulation including recovery, fit and physical sign-off for each height. Record reports under hardware/tzdm-ao-{1u,3u}/test and approved revisions under release. No 3D assets or release files are available.

Fast count reconciliation: `python3 verification/reconcile.py` (and `--self-test`). The 3D viewers are published only from `circuit/publication/viewers.json`: `node doc/viewer/build.mjs` checks every model against that pin, its fab manifest and the current CAD sources before copying it to `doc/public/viewer/`, `verification/publication.py` re-checks the built site (`--self-test` for the negative cases) and the viewer re-hashes each download in the browser.

The docs gate runs doctor, validation, regeneration, type and site checks, a private synthetic probe, route and binary allowlists, and a static dry run. Review visual-results/report.json and paired PNGs for the English Graphite fixture, project and catalog at 390×844 and 1440×900 in both modes. Compare to the untouched pinned scaffold on first install, then the previous integrated site. Inspect any breakpoint changes on both sides. No custom CSS or breakpoint changes at R01.

## Moya · deployment issue #8

1. Confirm zone ownership, available hostname and DNS, then reserve the dedicated static-only Worker tzdm-ao with a single harmless 404 version at 100%, no bindings or split traffic. Bind tzdm-ao.zudolab.dev once in Custom Domains. Confirm managed TLS, disable workers.dev and preview URLs. Resolve any remote edit conflict manually before enabling CI.
2. Restrict the tzdm-ao-docs-production GitHub environment to protected main and require reviewer approval. Set environment secrets CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN using a dedicated account token with Workers Scripts edit and read access to the target account only. Grant no zone or DNS writes. Check the token can read settings and deployments. Only then set repository variable AO_PRODUCTION_ENABLED to true.
3. Pushes to main or a manual run on current main rebuild the frozen docs. The serialized job checks the latest head, existing Worker and unsplit rollout before deploying doc/dist. Never provision or override conflicts outside the pinned first publication below. If access fails, leave the gate off, record the failing step on #8, correct permissions or bindings, and rerun current main.
4. Record commit, prior version and resulting version on #8. Run `bash verification/smoke.sh` against the matching build for HTTPS, slash redirects, real pages, favicon and denied paths. Check canonical metadata, search and mobile navigation. On failure disable the variable, stop pending jobs, restore the prior known-good version in Workers Deployments, repeat smoke against its build and fix forward through review.

### First publication after the API placeholder

The reviewed #8 exception applies only to the sole original script-API deployment and its pinned version at 100% on tzdm-ao.zudolab.dev. The workflow checks empty bindings and queries Worker domains with the existing token. Any failed read, changed API deployment, additional hostname or split stops publication. Do not refresh the pins from live output. Normal CLI deployments retain cf conflict checks. Keep out-of-band Worker edits paused during approval and upload because the API reads and CLI upload are separate operations.

After the first successful smoke test, remove the exception through review. If the rollout fails, disable the production variable and stop pending jobs before restoring the recorded 404 version. A rollback creates a different deployment ID and cannot reuse the exception. If no rollout occurred, verify the original version is still serving before deciding whether to retry.
