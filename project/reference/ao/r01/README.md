# tzdm-ao · frozen inputs for comparison

One AO channel per module. Keep the 1U and 3U designs traceable to the same transfer test. Names are tzdm-ao-1u and tzdm-ao-3u. See [the frozen proposal](https://github.com/Takazudo/zudo-osc-hole-field/blob/d999b9294e7f78d4cff384ba3511597bba7894d7/doc/src/content/docs/architecture/osc-block-ao.mdx). Use [upstream.json](upstream.json) for pinned Git paths, content hashes and external standards.

## Run the screening calculation

Run `python3 screen.py` for a quick audit or `python3 screen.py --csv /path/to/new-file.csv` for 135 reference stimuli. Add `--upstream /path/to/zudo-osc-hole-field` to compare source blobs read-only, independent of checkout or CRLF. Seven frozen cases are separate in linear-oracle.json. Compare ideal sums with **internal** ideal results. For actual loaded jack simulations, apply the approved realistic error budget, clipping, rail margin and recovery criteria. Never demand ±15 V output on ±12 V rails.

## What the geometry says

The frozen PTV09A-4020F uses 2.4 mm pads centred ±5.3 mm, spanning 13.0 mm. The original 13.5 × 13.35 mm courtyard and jack 9.5 × 13.9 mm courtyard are initial screens. Test on actual board width and drawing tolerances. The [Doepfer table](https://doepfer.de/a100_man/a100m_e.htm) gives a 9.80 mm 2HP face against 10.16 mm pitch and a 20.00 mm 4HP face. The unlisted 3HP width here is a 14.90 mm trial. 1U screening borrows horizontal widths from this table. Check [Intellijel](https://intellijel.com/support/1u-technical-specifications/) for the final panel template.

A negative value rejects that particular row/orientation assumption. A positive value still has to cover edge clearance, plugs, lamps, shoulders, threads, rail lips, fasteners, tolerances, neighbours, finger access, power and mounting. Staggering or changing the topology changes the result. Compare worst-case depth from the rear of the panel with the power cable mated and bent. Four layers can free routing area, while tall parts and connectors may dominate depth.

## Keep these rows out of usage counts

The two historical JSONs group symbol properties by Reference in each frozen sheet, retaining differences as lists. No flattened hierarchy, sourcing approval or intended assembly is implied. The old notes name ADG5412F, but the two sheet variants and current worksheet use TMUX7412FRRPR. Inspect power-off behavior, package and pin functions before choosing. Resolve A04 vs default packages, 100 kΩ pot availability and the exact jack drawing. Build new inventory from the new designs only.
