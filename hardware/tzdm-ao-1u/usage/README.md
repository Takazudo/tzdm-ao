# tzdm-ao-1u · usage exports (tzdm-central usage 1.0.0)

**Four immutable snapshots: `main/a22/default` is the current board (rev A22, cut in A23 at merged commit 01bdb45); `main/a18/default`, `main/a10/default` and the oldest snapshot are kept byte-identical as history.** The A22 snapshot has 103 placements, 0 DNP, 37 part records proposed for review and 2 identities blocked as unresolved (6 sites). This is the AO digital export only: nothing is imported, admitted or selected in central; first import belongs to central's own task.

| Item | `a22` (current) |
| --- | --- |
| Export | `main/a22/default/usage-v1.json` |
| Export SHA-256 | `0c8d2e1c6fe88a365516b8e93fd0e2ac96b37e96ff18bdec0de4cada81385002` |
| BOM projection SHA-256 (`bom.json`) | `b2c67eb0b6a7e119b273a8b14d5b8e0792e6143bbb3f40553d0631d6b154d317` |
| Source revision (`commit`) | `01bdb45ed586695bf8d2ffc18ae2e8621368980f`, the merge of PR #65 (A22 integration) |
| Board label at that commit | silk "rev A22" (`cad/silk.py` REVISION for the `a22` routing) |
| Pinned BOM URL | `https://github.com/Takazudo/tzdm-ao/blob/01bdb45ed586695bf8d2ffc18ae2e8621368980f/hardware/tzdm-ao-1u/cad/fab/tzdm-ao-1u-bom.csv` |
| Native BOM / CPL SHA-256 (`native/`) | `b246d9e0d50d29c9504637eba2733607a15c33377f817672ee4941dedcda4cb1` / `73930822d86b308272e6b31a2b331c06d7a9fe0700fb9aa772437c70d74cf012` |
| Transform script | `usage.py` SHA-256 `2211bcf5e387…` as at bd3eba7 (pinned in `SNAPSHOTS`) |
| Reconciliation sides (top / bottom) | 35 / 68 |

The A22 export carries the A20 soft-start (Q1, Q2, C27–C30, R31–R36) and the A21 fits, so it has 103 placements and a new projection hash. Against the `a18` snapshot as master, no part record changed; 8 were added (1n4148w-7-f, ao3400a, ao3401a, cc0603krx7r9bb104, cc0603krx7r9bb474, cl10b103kb8nnnc, pz254v-12-10p, rc0603fr-07220kl) and none dropped. Two identities stay blocked as unresolved because the owner inventory keeps them UNRESOLVED: wqp518ma (J1–J3) and xl-1005uwc (D9, D14, D19). Observed 2026-12-21 with the pinned importer at 1daeb01 (extracted with `git archive`, frozen lockfile, Node 24.22.3, pnpm 11.5.2): `import.mjs` accepts the export with the digest above, and `importer-cases.mjs` passes all 20 cases, with the other variant's A22 export as canonical master and with the `a18` snapshot as `--previous`.

The previous snapshot, as recorded when `a18` was current:

| Item | `a18` |
| --- | --- |
| Export | `main/a18/default/usage-v1.json` |
| Export SHA-256 | `29fe94b20645b2dbefef4bc96b3a0cb33909138298c260007502701a653dcfb6` |
| BOM projection SHA-256 (`bom.json`) | `262b180786e8229e8a1e1ceb7372d3321bd32eaef0570e3cb977faec5aa97cfb` |
| Source revision (`commit`) | `7c3a1df1e626075ba38f662a31588cefcc2e9bf5`, the merge of PR #51 (labels) |
| Board label at that commit | silk "rev A18" (`cad/silk.py` REVISION for the `a18` routing) |
| Pinned BOM URL | `https://github.com/Takazudo/tzdm-ao/blob/7c3a1df1e626075ba38f662a31588cefcc2e9bf5/hardware/tzdm-ao-1u/cad/fab/tzdm-ao-1u-bom.csv` |
| Native BOM / CPL SHA-256 (`native/`) | `dbffb5e6d62acf947881a6379d224b866902f994624b98808e55b2cab7845348` / `6ec33a5cda062c8588729a669d3d39c7ccc45eac0be985663790e6e7695df2bc` |
| Transform script | `usage.py` SHA-256 `9faeec9c0a4b…` as at b901c2b (pinned in `SNAPSHOTS`) |
| Reconciliation sides (top / bottom) | 35 / 56 |

The A18 export reflects the A17/A18 part changes, so its projection hash differs from the earlier snapshots. Against the previous snapshot as master, no part record changed; 4 were added (ac1210fr-07499rl, ptv09a-4025f-b103, rt0603brd07100kl, rt0805brd07101kl) and 5 dropped (aphhs1005qwf-d, b3b-ph-k-s, bas16gw-qx, ptv09a-4020f-b103, rc1210fr-07499rl). Five identities are blocked as unresolved because the owner inventory keeps them UNRESOLVED: 1n4148w (D5–D8, D10–D13, D15–D18), grm188r71h104ka93d (C7, C8, C11, C12, C15, C16, C19–C22), pz254v-12-10p (J4), wqp518ma (J1–J3) and xl-1005uwc (D9, D14, D19). Observed 2026-12-19 with the pinned importer at 1daeb01 (extracted with `git archive`, frozen lockfile): `import.mjs` accepts the export with the digest below, and `importer-cases.mjs` passes all 20 cases, with the other variant's A18 export as canonical master and with the previous snapshot as `--previous`.

Earlier snapshots, as recorded when `a10` was current (each kept with 91 placements, 0 DNP, 30 part records and 2 blocked identities, 13 sites):

| Item | `a10` | `a4` (historical) |
| --- | --- | --- |
| Export | `main/a10/default/usage-v1.json` | `main/a4/default/usage-v1.json` |
| Export SHA-256 | `550c4991df8a761c64a2a4a9bcd431051306aa0d510d961ecca8ca0a1954b2f9` | `edcc627f2473670c040c2bdd8c7d295a94b79f0d694fba83c812cef9e18c8d7e` |
| BOM projection SHA-256 (`bom.json`) | `9f65296bb1592e3d66aa3eb75c18742e48734eb556b76e86b27b91123b7186fc` | `9f65296bb1592e3d66aa3eb75c18742e48734eb556b76e86b27b91123b7186fc` |
| Source revision (`commit`) | `8f7ac59d96e021e764a4136b7a5143e1267ed2dd`, the revision-label commit | `87fd1db394203742eb94a089134e1973b212f10a`, the merged board commit |
| Board label at that commit | silk "rev A10" (`cad/silk.py` REVISION for the `a10` routing) | silk "rev A4" |
| Pinned BOM URL | `https://github.com/Takazudo/tzdm-ao/blob/8f7ac59d96e021e764a4136b7a5143e1267ed2dd/hardware/tzdm-ao-1u/cad/fab/tzdm-ao-1u-bom.csv` | `https://github.com/Takazudo/tzdm-ao/blob/87fd1db394203742eb94a089134e1973b212f10a/hardware/tzdm-ao-1u/cad/fab/tzdm-ao-1u-bom.csv` |
| Native BOM / CPL SHA-256 (`native/`) | `4bbdc18277beba04b5b94a2d162bd68b705e5e14dfec81e9b6101bc2f3d021b0` / `7c930d3516ce86e0591db59004dd08afc05ccb10579ebde8fec030f68e036596` | `085860ae036201d3a6eaf1769fac700de5a3ba87245178138084a61ed45cd6c3` / `33e7c73552e4bcfc60611abe52bd829177f92309407140b328f3890434de7549` |
| Transform script | `usage.py` as pinned in `SNAPSHOTS` | `usage.py` SHA-256 `c64ce131d5ce…` as at 8255ea5 (pinned in `SNAPSHOTS`) |
| Reconciliation sides (top / bottom) | 38 / 53 | 34 / 57 |
| Export revision | the AO commit that adds the directory (`git log --diff-filter=A -1 -- <dir>`) | same |

The projection hash is equal in both snapshots (and across both variants): it carries only refdes, manufacturer, MPN, package and DNP, none of which changed. `a10` differs from `a4` by the A10 reroute (#30: AGND plane on In2, C14, R3, R7, R20, R23, R25, R28 and R30 changed side, CPL changed) and the LCSC codes of #29: the placement `side` of those eight, the supplier/order code/status of C6, R1, R2, R6, RN2 and RN3 (LCSC, verified), the `evidence` lists of five part records (acasa1003u1003p1at, bav199-7-f, c0603c102j5gactu, frc32c2b2r2jtp, rc0603fr-071r2l gain their distributor listing) and the unresolved reason texts, which follow the updated owner bundles.

## Each revision is its own path

`main/<revision>/default` follows the board's recorded label, lowercased because the schema patterns force lowercase. A changed delivered design gets a new label and a new snapshot; an existing snapshot is never re-cut. Population `default` is the only population: every fitted site is fitted, no DNP and no alternate build exists.

## Projection is the native BOM bound to inventory identity

Rows are in refdes order with exactly `refdes, manufacturer, mpn, package, dnp`. The refdes set is the native BOM Designator column; manufacturer, MPN and package come from the inventory line that places the refdes (package is the inventory's manufacturer package string, not the KiCad footprint name, which is in each part's `footprint`). Inventory lines with `identity_state` UNRESOLVED (`grm188r71h104ka93d`: C7, C8, C11, C12, C15, C16, C19–C22; `wqp518ma`: J1–J3) get null identity and an `unresolved` entry carrying the owner bundle's open-coverage reason and source. The JST PHR-3 housing and SPH-002T contacts have no placements (external harness) and are not exported.

The BOM URL points at the native CSV at the snapshot commit, which precedes the export commit as the contract requires; `bom.sha256` is the hash of the projection, not of the CSV (the CSV hash is in `transform.json` and `reconciliation.json`).

## Field derivation is mechanical and traceable

- `normalizedValue`: inventory `function`. `ratings`: PASS ABSOLUTE_MAXIMUM facts of the owner record (RECOMMENDED_OPERATION if none), each with its fact ID. `tolerance`: PASS `*-tolerance`/`*-tol` facts, else "not stated in retained primary evidence".
- `datasheet`: first AVAILABLE MANUFACTURER_PRIMARY source of the record; `revision` is document number plus revision; `date` is the retrieval date, because the evidence carries document dates in free text.
- `symbol.sha256`: the exact `(symbol …)` block in `hardware/shared/lib/tzdm-ao.kicad_sym`; `footprint.sha256`: the `.kicad_mod` file in `hardware/shared/lib/tzdm-ao.pretty`, both at the snapshot commit.
- Placements: `role` from the schematic Role field, `side` from the CPL, `assembly` machine for SMD and hand for THT footprints (manufacturability review: hand or selective joints). Supplier is LCSC with the inventory code and the distributor-listing retrieval date (`verified`); lines without a code (`a10`: aphhs1005qwf-d, bas16gw-qx, wqp518ma) are `none recorded` / `unassigned` / `unverified` dated at the snapshot commit date (2026-12-18 for both). `substitution` is `held`; `alternates`, `assembled` and `bench` are empty because nothing was observed.

## Transformation proof binds sources to outputs

`verification/usage/usage.py` lists every snapshot in `SNAPSHOTS`. Stage 1 reads only Git blobs at the snapshot commit (inventory, owner bundle files, shared sheet, symbol library, footprints, native BOM and CPL; for `a10` also the board file, to check the label) and writes `source.json` (inputs listed with SHA-256) and the `native/` copies; stage 2 reads only those retained files and writes `bom.json` and `usage-v1.json`. `transform.json` records the script hash, retained-input hashes, output hashes and counts. The historical snapshot keeps the hash of the script version that cut it; `--check` verifies that hash against the blob at 8255ea5.

```sh
python3 verification/usage/usage.py --check                # in verification/validate.sh
python3 verification/usage/usage.py --check --require-git  # exit 4 instead of 0 when a pinned commit is absent
```

A snapshot whose commit is absent (shallow clone) is printed `NOT ATTESTED`: only the retained-file rebuild ran, which is not attestation.

## Independent reconciliation matches all five views

`verification/usage/reconcile.py` (separately written, needs KiCad 10.0.9 pcbnew) compares, per snapshot commit, the native BOM, CPL, kicad-cli XML netlist of `tzdm-ao-1u.kicad_sch`, board footprints via pcbnew and inventory placements with the projection and export: 91 fitted in every view, 0 DNP, identical footprints and sides per refdes, TP1–TP6 excluded from BOM, export commit equal to the pin. Result: `reconciliation.json` in each snapshot, verdict MATCH. An absent commit exits 4 (not run).

```sh
/usr/bin/python3 verification/usage/reconcile.py --check
```

## Central importer accepts both snapshots; 5 part records changed since `a4`

In a clean tzdm-central checkout at 1daeb01 (Node 24, pnpm 11.5.2), after `pnpm install --frozen-lockfile`:

```sh
node catalog/import.mjs AO/hardware/tzdm-ao-1u/usage/main/a10/default/usage-v1.json \
  AO/hardware/tzdm-ao-1u/usage/main/a10/default/bom.json 550c4991df8a761c64a2a4a9bcd431051306aa0d510d961ecca8ca0a1954b2f9
node AO/verification/usage/importer-cases.mjs catalog \
  AO/hardware/tzdm-ao-1u/usage/main/a10/default/usage-v1.json \
  AO/hardware/tzdm-ao-1u/usage/main/a10/default/bom.json \
  AO/hardware/tzdm-ao-3u/usage/card/a5-r2/default/usage-v1.json \
  --previous AO/hardware/tzdm-ao-1u/usage/main/a4/default/usage-v1.json
```

Take the expected digest from this README or the reviewed AO commit, never from the file being checked. Observed 2026-12-18 (catalog copied to a scratch dir, ajv 8.20.0 from the frozen lockfile): the first command prints count 91, dnp 0, blocked `grm188r71h104ka93d` (C7, C8, C11, C12, C15, C16, C19–C22) and `wqp518ma` (J1–J3), and the same 30 new parts as `a4`. `importer-cases.mjs` passes all 20 cases for each snapshot: accept unchanged; reject stale export digest (twice), stale BOM hash, duplicate reference (placements and projection), wrong package (part and projection), DNP change (placement and projection), unknown property (top level, placement, part), wrong version (1.0.1, 2.0.0), identity on an unresolved site, BOM URL off the export commit; identical summaries on re-import; writing a snapshot to a destination directory stops at `review identities first` with no file written; and the part records equal the other variant's from the same commit (no canonical conflict).

With `--previous`, the `a4` part records used as master give `canonical conflict acasa1003u1003p1at`: five records (acasa1003u1003p1at, bav199-7-f, c0603c102j5gactu, frc32c2b2r2jtp, rc0603fr-071r2l) gained a distributor-listing evidence URL, none were added or dropped. Central must review those five as a changed master and select one revision per board and population (the `a10` snapshot supersedes `a4`; project.mjs rejects overlapping active revisions).
