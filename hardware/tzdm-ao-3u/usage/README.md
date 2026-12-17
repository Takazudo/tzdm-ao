# tzdm-ao-3u · usage export (tzdm-central usage 1.0.0)

**One export, accepted by the pinned central importer (1daeb01): 91 placements, 0 DNP, 30 part records proposed for review, 2 identities blocked as unresolved (13 sites).** Nothing is imported or selected in central; first import belongs to central's own task.

| Item | Value |
| --- | --- |
| Export | `card/a5-r1/default/usage-v1.json` |
| Export SHA-256 | `fc712a7c3df0fe872da6e1f4ad98fc751a61320f194c2c2e514ba55a641f4625` |
| BOM projection | `card/a5-r1/default/bom.json`, SHA-256 `9f65296bb1592e3d66aa3eb75c18742e48734eb556b76e86b27b91123b7186fc` |
| Source revision (`commit`) | `87fd1db394203742eb94a089134e1973b212f10a`, the merged board commit |
| Pinned BOM URL | `https://github.com/Takazudo/tzdm-ao/blob/87fd1db394203742eb94a089134e1973b212f10a/hardware/tzdm-ao-3u/cad/fab/tzdm-ao-3u-bom-jlcpcb.csv` |
| Native BOM / CPL retained | `card/a5-r1/default/native/`, SHA-256 `41ba25add0fb61359fdcf9a0ecee2d5c7063bb69b93aee5ce11d9a375a2244d4` / `4fc02ab2050fecee3ddad6379471361b96b07036954944c7503bbf93dfb02aba`, byte-equal to the 87fd1db blobs |
| Export revision | the AO commit that adds this directory (`git log -1 -- hardware/tzdm-ao-3u/usage`) |

## Path follows the variant's recorded revision

`card/a5-r1/default`: a5-r1WHY Population `default` is the only population: every fitted site is fitted, no DNP and no alternate build exists. Schema patterns force lowercase.

## Projection is the native BOM bound to inventory identity

Rows are in refdes order with exactly `refdes, manufacturer, mpn, package, dnp`. The refdes set is the native BOM Designator column; manufacturer, MPN and package come from the inventory line that places the refdes (package is the inventory's manufacturer package string, not the KiCad footprint name, which is in each part's `footprint`). Inventory lines with `identity_state` UNRESOLVED (`grm188r71h104ka93d`: C7, C8, C11, C12, C15, C16, C19–C22; `wqp518ma`: J1–J3) get null identity and an `unresolved` entry carrying the owner bundle's open-coverage reason and source. The JST PHR-3 housing and SPH-002T contacts have no placements (external harness) and are not exported.

The BOM URL points at the native CSV at 87fd1db as the contract requires; `bom.sha256` is the hash of the projection, not of the CSV (the CSV hash is in `transform.json` and `reconciliation.json`).

## Field derivation is mechanical and traceable

- `normalizedValue`: inventory `function`. `ratings`: PASS ABSOLUTE_MAXIMUM facts of the owner record (RECOMMENDED_OPERATION if none), each with its fact ID. `tolerance`: PASS `*-tolerance`/`*-tol` facts, else "not stated in retained primary evidence".
- `datasheet`: first AVAILABLE MANUFACTURER_PRIMARY source of the record; `revision` is document number plus revision; `date` is the retrieval date, because the evidence carries document dates in free text.
- `symbol.sha256`: the exact `(symbol …)` block in `hardware/shared/lib/tzdm-ao.kicad_sym`; `footprint.sha256`: the `.kicad_mod` file in `hardware/shared/lib/tzdm-ao.pretty`, both at 87fd1db.
- Placements: `role` from the schematic Role field, `side` from the CPL, `assembly` machine for SMD and hand for THT footprints (manufacturability review: hand or selective joints). Supplier is LCSC with the inventory code and the distributor-listing retrieval date (`verified`); lines without a code are `none recorded` / `unassigned` / `unverified` dated at the 87fd1db commit date (2026-12-18). `substitution` is `held`; `alternates`, `assembled` and `bench` are empty because nothing was observed.

## Transformation proof binds sources to outputs

`verification/usage/usage.py` stage 1 reads only Git blobs at 87fd1db (inventory, owner bundle files, shared sheet, symbol library, footprints, native BOM and CPL) and writes `source.json` (inputs listed with SHA-256) and the `native/` copies; stage 2 reads only those retained files and writes `bom.json` and `usage-v1.json`. `transform.json` records the script hash, retained-input hashes, output hashes and counts.

```sh
python3 verification/usage/usage.py --check    # in verification/validate.sh; Git tier skipped in shallow clones
```

## Independent reconciliation matches all five views

`verification/usage/reconcile.py` (separately written, needs KiCad 10.0.9 pcbnew) compares the native BOM, CPL, kicad-cli XML netlist of `tzdm-ao-3u.kicad_sch`, board footprints via pcbnew and inventory placements with the projection and export: 91 fitted in every view, 0 DNP, identical footprints and sides per refdes, TP1–TP6 (and board-only MH1) excluded from BOM. Result: `reconciliation.json`, verdict MATCH.

```sh
/usr/bin/python3 verification/usage/reconcile.py --check
```

## Central import commands for the later task

In a clean tzdm-central checkout at 1daeb01 (Node 24, pnpm 11.5.2), after `pnpm install --frozen-lockfile`:

```sh
node catalog/import.mjs AO/hardware/tzdm-ao-3u/usage/card/a5-r1/default/usage-v1.json \
  AO/hardware/tzdm-ao-3u/usage/card/a5-r1/default/bom.json fc712a7c3df0fe872da6e1f4ad98fc751a61320f194c2c2e514ba55a641f4625
node AO/verification/usage/importer-cases.mjs catalog \
  AO/hardware/tzdm-ao-3u/usage/card/a5-r1/default/usage-v1.json \
  AO/hardware/tzdm-ao-3u/usage/card/a5-r1/default/bom.json \
  AO/hardware/tzdm-ao-1u/usage/main/a4/default/usage-v1.json
```

Take the expected digest from this README or the reviewed AO commit, never from the file being checked. Observed output of the first command (2026-12-17, catalog copied to a scratch dir):

```
{"variant":"tzdm-ao-3u","board":"card","revision":"a5-r1","population":"default","count":91,"dnp":0,"blocked":["grm188r71h104ka93d","wqp518ma"],"newParts":["acasa1003u1003p1at","acasn1002u1002p1at","apg1005sec-e-t","aphhs1005qwf-d","b3b-ph-k-s","bas16gw-qx","bav199-7-f","c0603c102j5gactu","cc0603jrnpo9bn100","cc0603jrnpo9bn220","cl10a105kb8nnnc","cl31a106kbhnnne","cl31b475kbhnnne","frc32c2b2r2jtp","lm393bipwr","opa4197ipwr","ptv09a-4020f-b103","rc0603fr-07100kl","rc0603fr-07100rl","rc0603fr-0710kl","rc0603fr-0710ml","rc0603fr-071kl","rc0603fr-071ml","rc0603fr-071r2l","rc0603fr-0722k1l","rc0603fr-074k7l","rc1210fr-07499rl","ref5050aidgkr","ss14-e3-61t","tmux7412frrpr"]}
```

`importer-cases.mjs` passed all 18 cases: accept unchanged; reject stale export digest (twice), stale BOM hash, duplicate reference (placements and projection), wrong package (part and projection), DNP change (placement and projection), unknown property (top level, placement, part), wrong version (1.0.1, 2.0.0), identity on an unresolved site, BOM URL off the export commit; and the shared part records are accepted against the other variant's as master (no canonical conflict). Writing a snapshot with a destination directory stops at `review identities first`, as intended until central reviews the 30 new parts and 2 blocked IDs.
