# tzdm-ao

One attenuverter and offset channel in [Intellijel 1U](hardware/tzdm-ao-1u/cad) and [Eurorack 3U](hardware/tzdm-ao-3u/cad). Both unverified and on physical hold.

Read [the workflow](circuit/WORKFLOW.md), [project brief](doc/src/content/docs/project/index.mdx) and [next fit task](doc/src/content/docs/project/next-actions.mdx). [AO tracker](https://github.com/Takazudo/tzdm-ao/issues/1) · [tzdm](https://tzdm.zudolab.dev/).

Use Linux, Bash, Git, Node 24.x, pnpm 11.5.2, Python 3.10+ and Chromium with its system libraries. Start with a clean checkout.

```sh
pnpm install --frozen-lockfile
bash verification/validate.sh
pnpm exec playwright install chromium
bash verification/visual.sh
```

For interactive authoring use `pnpm dev`. For an installed browser set CHROMIUM to its executable. The browser check starts local Worker emulation on port 8881. Pass a second server origin as the first argument to visual.sh to compare the untouched scaffold. See [verification](verification/README.md) for holds and production setup.
