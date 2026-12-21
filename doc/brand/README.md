# tzdm-ao brand

The docs-site mark is the approved Minimal Zero-Detent Axis symbol. The SVG
favicon uses `#111111`, or `#ffffff` under `prefers-color-scheme: dark`. Raster
favicons are the same mark in `#111111` on a white backing.

## Files

| File | Contents |
| --- | --- |
| `source/social-card.svg` | Approved 1200 × 630 path-only OGP source |
| `source/render-social-card.cjs` | Rasterizes the SVG to `public/img/social-card.png` |
| `public/img/social-card.png` | 1200 × 630 opaque PNG (`og:image`, `twitter:image`) |
| `public/favicon.svg` | Adaptive light/dark SVG favicon |
| `public/favicon.ico` | Black mark on white, frames 16/32/48 |
| `public/favicon-16x16.png`, `public/favicon-32x32.png` | Black mark on white, exact sizes |

## Regenerating the social-card PNG

Normal docs builds use the committed PNG. To rebuild it from the SVG, install
the optional rendering tools into a temporary directory:

```sh
tools="$(mktemp -d)"
npm install --prefix "$tools" --no-save --package-lock=false \
  @resvg/resvg-js@2.6.2 sharp@0.35.6
NODE_PATH="$tools/node_modules" node doc/brand/source/render-social-card.cjs
```

The renderer rasterizes the SVG at 3600 px wide with resvg, then uses sharp to
remove the alpha channel, resize to 1200 px wide and encode an opaque PNG.
