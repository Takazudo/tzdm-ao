#!/usr/bin/env bash
set -euo pipefail
python3 verification/check.py
python3 verification/reconcile.py
python3 verification/reconcile.py --self-test
node doc/viewer/build.mjs --self-test
python3 hardware/shared/panel/sync.py --check
python3 verification/usage/usage.py --check --require-git
python3 verification/sourcing/sourcing.py --check
python3 verification/sourcing/cost.py --check
python3 verification/sourcing/test_cost.py
python3 verification/test_assembly_evidence.py
python3 hardware/shared/test/connector/j4_connector.py --check --no-schematic
pnpm circuit:doctor
pnpm circuit:check
node circuit/checks/central-parts.mjs
python3 verification/bom_pages.py --check --require-git
pnpm circuit:generate
pnpm check
# Exercise source exclusion without overwriting any existing agent files.
probe=$(mktemp -d .claude/skills/private-probe.XXXXXXXX)
trap 'unlink "$probe/SKILL.md"; rmdir "$probe"' EXIT
printf '%s\n' '---' 'name: private-probe' 'description: AO_PRIVATE_CANARY' '---' 'AO_PRIVATE_CANARY' > "$probe/SKILL.md"
pnpm build
pnpm check:site
python3 verification/publication.py
python3 verification/publication.py --self-test
test -z "$(git status --porcelain -- circuit/generated doc/src/content/docs/components)"
pnpm exec cf deploy ./doc/dist --dry-run --no-provision
diff -qr doc/dist .cloudflare/output/v1/workers/default/assets
