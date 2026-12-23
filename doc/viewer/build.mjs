// Verifies and publishes the interactive 3D viewers listed in circuit/publication/viewers.json.
//   node doc/viewer/build.mjs            verify, then write doc/public/viewer/
//   node doc/viewer/build.mjs --check    verify only (no writes)
//   node doc/viewer/build.mjs --self-test  prove tampered/stale/unlisted inputs are rejected
import { createHash } from 'node:crypto';
import { copyFileSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { basename, dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..', '..');
const SPEC_PATH = 'circuit/publication/viewers.json';
const OUT = 'doc/public/viewer';

const sha256 = (bytes) => createHash('sha256').update(bytes).digest('hex');
const read = (path) => readFileSync(join(ROOT, path));
const at = (object, keys) => keys.reduce((value, key) => (value == null ? undefined : value[key]), object);

export function glbJson(bytes) {
  if (bytes.length < 20 || bytes.readUInt32LE(0) !== 0x46546c67 || bytes.readUInt32LE(4) !== 2) throw new Error('not a glTF 2.0 binary');
  if (bytes.readUInt32LE(8) !== bytes.length) throw new Error('GLB length header disagrees with file size');
  const length = bytes.readUInt32LE(12);
  if (bytes.readUInt32LE(16) !== 0x4e4f534a) throw new Error('first GLB chunk is not JSON');
  return JSON.parse(bytes.subarray(20, 20 + length).toString('utf8'));
}

// Layer of a KiCad GLB material, from its base colour (KiCad writes one material per layer).
export function layerOf(material) {
  if (!material) return 'body';
  const [r, g, b] = material.pbrMetallicRoughness?.baseColorFactor ?? [1, 1, 1, 1];
  const near = (c) => Math.abs(r - c[0]) < 0.03 && Math.abs(g - c[1]) < 0.03 && Math.abs(b - c[2]) < 0.03;
  if (material.alphaMode === 'BLEND' && Math.max(r, g, b) < 0.3) return 'mask';
  if (near([0.012, 0.012, 0.012])) return 'metal';
  if (near([0.855, 0.855, 0.824])) return 'print';
  if (Math.min(r, g, b) > 0.85) return 'silk';
  if (near([0.42, 0.45, 0.29])) return 'substrate';
  if (material.alphaMode !== 'BLEND' && (near([0.7, 0.61, 0]) || near([0.5, 0.5, 0.5]))) return 'pads';
  throw new Error(`unclassified material colour ${[r, g, b].map((v) => v.toFixed(3))}`);
}

// Assembly part nodes are named REF~feature~group~fidelity by hardware/shared/gen/model_geometry.py.
export const ASSEMBLY_NODE = /^([A-Z]+\d+)~([A-Za-z0-9-]+)~(front|rear|hardware|harness)~(derived|family|envelope)$/;

// node index -> [part group, layer group]; every mesh node must be classified, or the build stops.
export function classify(json, model, file, placement) {
  const nodes = {};
  const seen = new Set();
  json.nodes.forEach((node, index) => {
    if (node.mesh === undefined) return;
    const materials = new Set(json.meshes[node.mesh].primitives.map((p) => p.material));
    if (materials.size !== 1) throw new Error(`${file.publish}: node ${index} mixes materials`);
    const [material] = materials;
    let layer = layerOf(material === undefined ? null : json.materials[material]);
    let part;
    if (model.layout !== 'assembly') part = file.role;
    else {
      const name = node.name ?? '';
      const feature = ASSEMBLY_NODE.exec(name);
      if (/^board(_\d+)?$/.test(name)) part = 'board';
      else if (/^panel(_\d+)?$/.test(name)) part = 'panel';
      else if (feature) {
        const [, ref, , group, fidelity] = feature;
        if (!placement[ref]) throw new Error(`${file.publish}: node "${name}" names a part that is not on the board`);
        if ((group === 'front' || group === 'rear') && group !== (placement[ref].side === 'F' ? 'front' : 'rear')) throw new Error(`${file.publish}: node "${name}" is on the wrong side`);
        if (layer !== 'body') throw new Error(`${file.publish}: part node "${name}" carries a board material`);
        part = group; layer = fidelity; seen.add(ref);
      } else throw new Error(`${file.publish}: unknown node "${name}"`);
      if ((part === 'board' || part === 'panel') && layer === 'body') throw new Error(`${file.publish}: node "${name}" has layer ${layer}`);
    }
    nodes[index] = [part, layer];
  });
  if (model.layout === 'assembly') {
    const missing = Object.keys(placement).filter((ref) => !seen.has(ref));
    if (missing.length) throw new Error(`${file.publish}: placement parts without a model or envelope: ${missing.join(' ')}`);
  }
  if (!Object.keys(nodes).length) throw new Error(`${file.publish}: no mesh nodes`);
  return nodes;
}

// Checks one model file against the reviewed pin, the fab manifest and the current CAD sources.
export function verifyFile(file, bytes, manifest, readSource) {
  const problems = [];
  const actual = sha256(bytes);
  if (actual !== file.sha256) problems.push(`${file.source}: SHA-256 ${actual} differs from the reviewed pin ${file.sha256}`);
  if (bytes.length !== file.bytes) problems.push(`${file.source}: ${bytes.length} bytes, pinned ${file.bytes}`);
  const entry = at(manifest, file.entry);
  if (!entry) problems.push(`${file.source}: no manifest entry ${file.entry.join('.')}`);
  else {
    if (entry[file.fields.sha256] !== actual) problems.push(`${file.source}: manifest SHA-256 ${entry[file.fields.sha256]} differs from the file`);
    if (entry[file.fields.bytes] !== bytes.length) problems.push(`${file.source}: manifest size ${entry[file.fields.bytes]} differs from the file`);
    if (file.fields.name && entry[file.fields.name] !== '3d/' + basename(file.source)) problems.push(`${file.source}: manifest names ${entry[file.fields.name]}`);
    for (const [field, path] of Object.entries(file.sources)) {
      const now = sha256(readSource(path));
      if (entry[field] !== now) problems.push(`${file.source}: stale model, ${path} is ${now} but the model was built from ${entry[field]}`);
    }
  }
  if (basename(file.publish) !== basename(file.source) || !file.publish.startsWith('viewer/')) problems.push(`${file.publish}: publish path is not the allowlisted viewer path`);
  return problems;
}

export function verifyRender(render, bytes, manifest) {
  const problems = [];
  const actual = sha256(bytes);
  if (actual !== render.sha256) problems.push(`${render.source}: SHA-256 ${actual} differs from the reviewed pin`);
  if (render.entry && at(manifest, render.entry) !== actual) problems.push(`${render.source}: fab manifest render hash differs`);
  if (bytes.readUInt32BE(16) !== render.width || bytes.readUInt32BE(20) !== render.height) problems.push(`${render.source}: size differs from ${render.width}x${render.height}`);
  return problems;
}

function verifyInfo(variant) {
  const text = read(variant.infoSource).toString('utf8');
  const problems = [];
  for (const [, value] of variant.info) {
    for (const number of value.match(/\d+\.\d+/g) ?? []) {
      const plain = number.replace(/0+$/, '').replace(/\.$/, '');
      if (!text.includes(number) && !text.includes(plain)) problems.push(`${variant.id}: info value ${number} not found in ${variant.infoSource}`);
    }
  }
  if (variant.seat) {
    const layout = read(variant.seat.source).toString('utf8');
    if (!new RegExp(`^CARD_T = ${variant.seat.card_t}\\b`, 'm').test(layout)) problems.push(`${variant.id}: CARD_T differs from ${variant.seat.card_t}`);
    if (!new RegExp(`^CARD_SEAT_Z = ${variant.seat.seat_z}\\b`, 'm').test(layout)) problems.push(`${variant.id}: CARD_SEAT_Z differs from ${variant.seat.seat_z}`);
  }
  return problems;
}

// "path" or "path#key": the ref -> { side } map the assembly node names are checked against.
export function readPlacement(variant, readSource = read) {
  if (!variant.placement) return {};
  const [path, key] = variant.placement.split('#');
  const json = JSON.parse(readSource(path));
  return key ? json[key] : json;
}

export function publishedPaths(spec) {
  const paths = ['viewer/boot.js', 'viewer/scene.js', 'viewer/viewer.css', 'viewer/THREE-LICENSE.txt'];
  for (const variant of spec.variants) {
    paths.push(variant.route + 'index.html');
    for (const model of variant.models) for (const file of model.files) paths.push(file.publish);
    for (const render of variant.renders) paths.push(render.publish);
  }
  return paths.sort();
}

export function verifyAll(spec, readSource = read) {
  const problems = [];
  const config = {};
  const assets = JSON.parse(readSource('circuit/publication/assets.json'));
  const listed = new Set(assets.assets.map((a) => a.path));
  for (const variant of spec.variants) {
    const variantManifest = JSON.parse(readSource(variant.manifest));
    const placement = readPlacement(variant, readSource);
    problems.push(...verifyInfo(variant));
    const models = [];
    for (const model of variant.models) {
      const files = [];
      for (const file of model.files) {
        const bytes = readSource(file.source);
        const manifest = file.manifest ? JSON.parse(readSource(file.manifest)) : variantManifest;
        problems.push(...verifyFile(file, bytes, manifest, readSource));
        if (!listed.has(file.publish)) problems.push(`${file.publish}: not listed in circuit/publication/assets.json`);
        let nodes = {};
        try { nodes = classify(glbJson(bytes), model, file, placement); } catch (error) { problems.push(String(error.message)); }
        files.push({ role: file.role, url: '/' + file.publish, sha256: file.sha256, bytes: file.bytes, nodes });
      }
      models.push({ id: model.id, label: model.label, layout: model.layout, files });
    }
    for (const render of variant.renders) problems.push(...verifyRender(render, readSource(render.source), variantManifest));
    config[variant.id] = { models, seat: variant.seat ?? null };
  }
  const glbs = new Set(spec.variants.flatMap((v) => v.models.flatMap((m) => m.files.map((f) => f.publish))));
  for (const path of listed) if (path.endsWith('.glb') && !glbs.has(path)) problems.push(`${path}: listed in assets.json but not a viewer model`);
  return { problems, config };
}

const escape = (value) => String(value).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);

function missingParts(variant) {
  const manifest = JSON.parse(read(variant.manifest));
  return manifest.card?.parts_without_3d_model?.length ?? 0;
}

const PARTS = { board: 'Board', card: 'Card', panel: 'Panel', front: 'Panel-side parts', rear: 'Rear-side parts', hardware: 'Jack nuts and washers (trial)', harness: 'Mated 10-pin IDC socket (Würth envelope) and cable bend (trial)' };
const LAYERS = { substrate: 'Board substrate', mask: 'Solder mask', silk: 'Silkscreen', pads: 'Exposed pads', metal: 'Panel metal', print: 'Panel print', derived: 'Drawing-derived part geometry (not vendor CAD)', family: 'KiCad library package models (generic package, not the exact part)', envelope: 'Labelled envelopes (courtyard or trial size)' };

function page(spec, variant, config) {
  const url = `${spec.site}/${variant.route}`;
  const notes = variant.notes.map((n) => n.replace('{missing}', String(missingParts(variant))));
  const fileRows = variant.models.flatMap((model) => model.files.map((file) => {
    const manifest = JSON.parse(read(file.manifest ?? variant.manifest));
    const entry = at(manifest, file.entry);
    const sources = Object.entries(file.sources).map(([field, path]) => `<li><code>${escape(basename(path))}</code> <code class="hash">${escape(entry[field])}</code></li>`).join('');
    return `<tr><th scope="row"><code>${escape(basename(file.publish))}</code><br><span class="fine">${escape(model.label)} · ${file.bytes.toLocaleString('en')} bytes</span></th><td><code class="hash">${file.sha256}</code></td><td><ul>${sources}</ul></td></tr>`;
  })).join('\n');
  const renders = variant.renders.map((r) => `<figure><img src="/${r.publish}" width="${r.width}" height="${r.height}" alt="${escape(r.alt)}" loading="lazy"><figcaption>${escape(r.alt)}</figcaption></figure>`).join('\n');
  const poster = variant.renders[0];
  const models = variant.models.map((m) => `<option value="${m.id}">${escape(m.label)}</option>`).join('');
  const parts = Object.keys(PARTS).filter((key) => new Set(config.models.flatMap((m) => m.files.flatMap((f) => Object.values(f.nodes).map(([p]) => p)))).has(key));
  const layers = Object.keys(LAYERS).filter((key) => new Set(config.models.flatMap((m) => m.files.flatMap((f) => Object.values(f.nodes).map(([, l]) => l)))).has(key));
  const box = (kind, key, label) => `<label class="check"><input type="checkbox" data-${kind}="${key}" checked> ${escape(label)}</label>`;
  return `<!doctype html>
<html lang="en" data-theme-pack="graphite">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>${escape(variant.title)} 3D viewer | tzdm-ao</title>
<meta name="description" content="Interactive 3D view of the merged ${escape(variant.title)} board and panel models, with their source hashes and limits. Physical hold.">
<link rel="canonical" href="${url}">
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<link rel="stylesheet" href="/theme-packs/graphite/pack.css">
<link rel="stylesheet" href="/viewer/viewer.css">
<script>(function(){var d=document.documentElement,m="light";try{if(top!==self&&top.document.documentElement.dataset.theme)m=top.document.documentElement.dataset.theme;else{var s=localStorage.getItem("zudo-doc-theme");m=s==="light"||s==="dark"?s:matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light";}}catch(e){m=matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light";}d.dataset.theme=m;d.style.colorScheme=m;if(top!==self||/[?&]embed\\b/.test(location.search))d.dataset.embed="";})();</script>
</head>
<body data-variant="${variant.id}">
<header class="site"><a href="${variant.docs}">← ${escape(variant.title)}</a><span>tzdm-ao · 3D viewer</span></header>
<main>
<div class="heading"><h1>${escape(variant.title)} in 3D</h1><span class="badge">Unverified · physical hold</span></div>
<p class="lede">The merged CAD exports, shown as they were built. A digital model, not a fit or bench result.</p>
<div class="workspace">
<section class="stage-column" aria-label="3D view">
<div id="stage" tabindex="0" data-state="idle" role="application" aria-roledescription="3D model viewer" aria-label="${escape(variant.title)} model. Drag or arrow keys rotate, Shift with drag or arrows pans, wheel or plus and minus zooms." aria-describedby="help">
<div id="poster"><img src="/${poster.publish}" width="${poster.width}" height="${poster.height}" alt="${escape(poster.alt)}"><button id="start" type="button">Load 3D model</button></div>
</div>
<div class="state-row"><p id="status" role="status" aria-live="polite">Not loaded. No model is downloaded until you load it.</p><a id="open-large" href="/${variant.route}" target="_top">Open the larger viewer</a></div>
<p id="error" role="alert" hidden></p>
<p id="help" class="help">Drag to rotate, right-drag or Shift-drag to pan, wheel to zoom. Touch: one finger rotates, two fingers pan and zoom. Keyboard on the view: arrows rotate, Shift+arrows pan, + and − zoom, F B S I pick a view, 0 resets.</p>
</section>
<aside>
<fieldset id="controls" disabled>
<legend class="sr-only">View controls</legend>
${variant.models.length > 1 ? `<label for="model">Model</label><select id="model">${models}</select>` : `<input type="hidden" id="model" value="${variant.models[0].id}">`}
<p class="label">View</p>
<div class="buttons"><button type="button" data-view="front" aria-pressed="false">Front</button><button type="button" data-view="back" aria-pressed="false">Back</button><button type="button" data-view="side" aria-pressed="false">Side</button><button type="button" data-view="iso" aria-pressed="true">Iso</button><button type="button" id="reset">Reset</button></div>
<label class="check"><input type="checkbox" id="explode"> Exploded: panel moved along the mounting axis</label>
<fieldset><legend>Parts</legend>${parts.map((p) => box('part', p, PARTS[p])).join('')}</fieldset>
<fieldset><legend>Layers</legend>${layers.map((l) => box('layer', l, LAYERS[l])).join('')}</fieldset>
</fieldset>
</aside>
</div>
<section id="fallback" hidden aria-labelledby="fallback-title">
<h2 id="fallback-title">KiCad renders</h2>
<p>Static renders from the same fab run, shown when the 3D view cannot run.</p>
<div class="gallery">${renders}</div>
</section>
<section class="info" aria-labelledby="info-title">
<h2 id="info-title">What you are looking at</h2>
<dl><div><dt>Variant</dt><dd>${escape(variant.title)}</dd></div>${variant.info.map(([k, v]) => `<div><dt>${escape(k)}</dt><dd>${escape(v)}</dd></div>`).join('')}</dl>
<p class="fine">Dimensions from <code>${escape(variant.infoSource)}</code>. Depths are measured from the panel rear, positive into the case.</p>
<h3>Shown honestly</h3>
<ul class="notes">${notes.map((n) => `<li>${escape(n)}</li>`).join('')}</ul>
<details><summary>Model files, output hashes and source hashes</summary>
<p class="fine">The viewer downloads each file, computes its SHA-256 and refuses to draw it unless it equals the hash below, which was checked against the fab manifest and the current CAD sources when the site was built.</p>
<div class="table"><table><thead><tr><th scope="col">Published model</th><th scope="col">Output SHA-256</th><th scope="col">Built from (SHA-256)</th></tr></thead><tbody>
${fileRows}
</tbody></table></div>
</details>
</section>
<footer><a href="${variant.docs}" target="_top">Back to ${escape(variant.title)}</a> · <a href="/docs/project/next-actions/" target="_top">Next actions</a> · <a href="/viewer/THREE-LICENSE.txt">Three.js ${spec.three} MIT licence</a></footer>
</main>
<script type="module" src="/viewer/boot.js"></script>
</body>
</html>
`;
}

async function build(spec, config) {
  const { build: esbuild } = await import('esbuild');
  const three = JSON.parse(read('node_modules/three/package.json'));
  if (three.version !== spec.three) throw new Error(`Review the Three.js pin: installed ${three.version}, reviewed ${spec.three}`);
  rmSync(join(ROOT, OUT), { recursive: true, force: true });
  for (const variant of spec.variants) {
    mkdirSync(join(ROOT, 'doc/public', variant.route), { recursive: true });
    for (const model of variant.models) for (const file of model.files) copyFileSync(join(ROOT, file.source), join(ROOT, 'doc/public', file.publish));
    for (const render of variant.renders) copyFileSync(join(ROOT, render.source), join(ROOT, 'doc/public', render.publish));
    mkdirSync(join(ROOT, 'doc/public/img', variant.id), { recursive: true });
    copyFileSync(join(ROOT, 'hardware', variant.id, 'cad/drawings/panel-front.svg'), join(ROOT, 'doc/public/img', variant.id, 'panel.svg'));
    writeFileSync(join(ROOT, 'doc/public', variant.route, 'index.html'), page(spec, variant, config[variant.id]));
  }
  const common = { bundle: true, format: 'esm', minify: true, target: 'es2022', legalComments: 'inline', logLevel: 'warning', absWorkingDir: ROOT };
  await esbuild({ ...common, entryPoints: ['doc/viewer/scene.js'], outfile: join(OUT, 'scene.js'), define: { __VIEWERS__: JSON.stringify(config) } });
  await esbuild({ ...common, entryPoints: ['doc/viewer/boot.js'], outfile: join(OUT, 'boot.js'), external: ['./scene.js'] });
  copyFileSync(join(ROOT, 'doc/viewer/viewer.css'), join(ROOT, OUT, 'viewer.css'));
  copyFileSync(join(ROOT, 'node_modules/three/LICENSE'), join(ROOT, OUT, 'THREE-LICENSE.txt'));
  for (const path of publishedPaths(spec)) read('doc/public/' + path);
}

function selfTest(spec) {
  const expectFail = (label, problems, pattern) => {
    if (!problems.some((p) => pattern.test(p))) throw new Error(`self-test "${label}" was not rejected: ${JSON.stringify(problems)}`);
    console.log(`PASS rejects ${label}`);
  };
  const variant = spec.variants[0];
  const file = variant.models[0].files[0];
  const manifest = JSON.parse(read(variant.manifest));
  const bytes = Buffer.from(read(file.source));
  if (verifyFile(file, bytes, manifest, read).length) throw new Error('self-test baseline is not clean');
  const tampered = Buffer.from(bytes); tampered[tampered.length - 1] ^= 1;
  expectFail('a tampered model byte', verifyFile(file, tampered, manifest, read), /differs from the reviewed pin/);
  const staleSource = (path) => (path === Object.values(file.sources)[0] ? Buffer.concat([read(path), Buffer.from('\n')]) : read(path));
  expectFail('a stale model (source changed after export)', verifyFile(file, bytes, manifest, staleSource), /stale model/);
  const wrongManifest = structuredClone(manifest); at(wrongManifest, file.entry)[file.fields.sha256] = '0'.repeat(64);
  expectFail('a manifest hash disagreement', verifyFile(file, bytes, wrongManifest, read), /manifest SHA-256/);
  expectFail('an unallowlisted publish path', verifyFile({ ...file, publish: 'assets/' + basename(file.publish) }, bytes, manifest, read), /allowlisted viewer path/);
  const noAsset = (path) => (path === 'circuit/publication/assets.json' ? Buffer.from(JSON.stringify({ schema_version: 1, assets: [] })) : read(path));
  expectFail('a model missing from assets.json', verifyAll(spec, noAsset).problems, /not listed in circuit\/publication\/assets\.json/);
  const extraAsset = (path) => {
    if (path !== 'circuit/publication/assets.json') return read(path);
    const assets = JSON.parse(read(path)); assets.assets.push({ path: 'viewer/stray.glb', reason: 'x' });
    return Buffer.from(JSON.stringify(assets));
  };
  expectFail('an unlisted extra model in assets.json', verifyAll(spec, extraAsset).problems, /stray\.glb: listed in assets\.json but not a viewer model/);
  const json = glbJson(read(variant.models[0].files[0].source));
  json.nodes.push({ name: 'U99', mesh: 0 });
  let rejected = false;
  try { classify(json, variant.models[0], file, JSON.parse(read(variant.placement))); } catch (error) { rejected = /unknown node/.test(error.message); }
  if (!rejected) throw new Error('self-test "unknown model node" was not rejected');
  console.log('PASS rejects an unknown model node');
  const placement = readPlacement(variant);
  const rejects = (label, mutate, pattern) => {
    const copy = glbJson(read(file.source));
    mutate(copy);
    let ok = false;
    try { classify(copy, variant.models[0], file, placement); } catch (error) { ok = pattern.test(error.message); }
    if (!ok) throw new Error(`self-test "${label}" was not rejected`);
    console.log(`PASS rejects ${label}`);
  };
  const partNode = (j) => j.nodes.find((n) => ASSEMBLY_NODE.test(n.name ?? ''));
  rejects('an unlabelled fidelity class', (j) => { const n = partNode(j); n.name = n.name.replace(/~(derived|family|envelope)$/, '~exact-vendor'); }, /unknown node/);
  rejects('a part node on the wrong side', (j) => { const n = j.nodes.find((m) => /~front~/.test(m.name ?? '')); n.name = n.name.replace('~front~', '~rear~'); }, /wrong side/);
  rejects('a part without any model node', (j) => { const ref = partNode(j).name.split('~')[0]; j.nodes.forEach((n) => { if ((n.name ?? '').startsWith(ref + '~')) n.name = 'board'; }); }, /without a model|has layer/);
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const spec = JSON.parse(read(SPEC_PATH));
  const mode = process.argv[2];
  if (mode === '--self-test') { selfTest(spec); process.exit(0); }
  const { problems, config } = verifyAll(spec);
  if (problems.length) {
    console.error('FAIL viewer publication:\n  ' + problems.join('\n  '));
    process.exit(1);
  }
  if (mode !== '--check') await build(spec, config);
  console.log(`PASS viewer models: ${spec.variants.map((v) => v.models.flatMap((m) => m.files).length + ' ' + v.id).join(', ')} verified against pins, fab manifests and CAD sources${mode === '--check' ? '' : '; published under ' + OUT}`);
}
