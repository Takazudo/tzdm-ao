// Run the pinned tzdm-central importer CLI against one AO usage export: the export must be
// accepted, and each mutation below must be rejected with the expected message.
//   node verification/usage/importer-cases.mjs CATALOG_DIR EXPORT.json BOM.json [OTHER_EXPORT.json] [--previous PREV.json]
// CATALOG_DIR is a copy of tzdm-central catalog/ with its pinned dependencies installed.
// OTHER_EXPORT: the other variant cut from the same commit; its part records must be identical.
// --previous: the same variant's earlier snapshot; its part records are used as master and the part IDs
// that differ are reported for central review (a changed master needs explicit review, not a failure here).
import {execFileSync} from 'node:child_process'
import {createHash} from 'node:crypto'
import {mkdtempSync, readdirSync, readFileSync, writeFileSync, rmSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join, resolve} from 'node:path'
import {isDeepStrictEqual} from 'node:util'

const argv = process.argv.slice(2)
const prevAt = argv.indexOf('--previous')
const previousPath = prevAt >= 0 ? argv.splice(prevAt, 2)[1] : undefined
const [catalog, exportPath, bomPath, otherPath] = argv
if (!bomPath) throw Error('usage: importer-cases.mjs CATALOG_DIR EXPORT.json BOM.json [OTHER_EXPORT.json] [--previous PREV.json]')
const importer = resolve(catalog, 'import.mjs')
const sha = b => createHash('sha256').update(b).digest('hex')
const exportBytes = readFileSync(exportPath)
const bomBytes = readFileSync(bomPath)
const dir = mkdtempSync(join(tmpdir(), 'ao-usage-'))
const dumps = o => JSON.stringify(o, null, 2) + '\n'

function run(exp, bom, digest, out) {
  const e = join(dir, 'export.json'), b = join(dir, 'bom.json')
  writeFileSync(e, exp); writeFileSync(b, bom)
  try {
    const args = [importer, e, b, digest, ...(out ? [out] : [])]
    return {ok: true, out: execFileSync('node', args, {encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe']}).trim()}
  } catch (err) {
    const msg = String(err.stderr).split('\n').find(l => /^Error: /.test(l)) ?? String(err.stderr)
    return {ok: false, out: msg.replace(/^Error: /, '').trim()}
  }
}

// Mutate the export and/or BOM projection; the export digest is recomputed honestly unless the
// case is about a stale digest, so each rejection comes from the check named in the case.
function mutated(fn) {
  const data = JSON.parse(exportBytes), rows = JSON.parse(bomBytes)
  const r = fn(data, rows) ?? {}
  const bom = r.bom ?? (r.rows ? dumps(rows) : bomBytes)
  if (r.rehashBom) data.bom.sha256 = sha(bom)
  const exp = r.exp ?? dumps(data)
  return [exp, bom, r.digest ?? sha(exp)]
}

const cases = [
  ['accept unchanged export', null, () => ({exp: exportBytes})],
  ['stale export digest', /export hash drift/, () => ({exp: exportBytes, digest: sha(Buffer.concat([exportBytes, Buffer.from(' ')]))})],
  ['stale export digest after export edit', /export hash drift/, d => { d.placements[0].role += ' (edited)'; return {digest: sha(exportBytes)} }],
  ['stale BOM hash (projection bytes changed)', /BOM hash drift/, () => ({exp: exportBytes, bom: Buffer.concat([bomBytes, Buffer.from(' ')])})],
  ['duplicate reference in placements', /duplicate placement/, d => { d.placements[1].refdes = d.placements[0].refdes }],
  ['duplicate reference in BOM projection', /BOM mismatch/, (d, rows) => { rows[1] = {...rows[0]}; return {rows: true, rehashBom: true} }],
  ['wrong package in part record', /BOM mismatch/, d => { const p = d.parts.find(p => p.id === d.placements[0].part); p.package += ' wrong' }],
  ['wrong package in BOM projection', /BOM mismatch/, (d, rows) => { rows[0].package = 'wrong'; return {rows: true, rehashBom: true} }],
  ['DNP change in placement', /BOM mismatch/, d => { d.placements[0].dnp = !d.placements[0].dnp }],
  ['DNP change in BOM projection', /BOM mismatch/, (d, rows) => { rows[0].dnp = !rows[0].dnp; return {rows: true, rehashBom: true} }],
  ['unknown top-level property', /additionalProperties/, d => { d.note = 'x' }],
  ['unknown placement property', /additionalProperties/, d => { d.placements[0].lcsc = 'x' }],
  ['unknown part property', /additionalProperties/, d => { d.parts[0].lcsc = 'x' }],
  ['wrong version 1.0.1', /"const"/, d => { d.version = '1.0.1' }],
  ['wrong version 2.0.0', /"const"/, d => { d.version = '2.0.0' }],
  ['unresolved site given an identity in BOM', /BOM mismatch/, (d, rows) => {
    const u = new Set(d.unresolved.map(x => x.id)), ref = d.placements.find(p => u.has(p.part)).refdes
    Object.assign(rows.find(r => r.refdes === ref), {manufacturer: 'X', mpn: 'X', package: 'X'})
    return {rows: true, rehashBom: true}
  }],
  ['BOM URL not at export commit', /untrusted BOM path/, d => { d.commit = '0'.repeat(40) }],
]

let failed = 0
for (const [name, expect, fn] of cases) {
  const [exp, bom, digest] = mutated(fn)
  const r = run(exp, bom, digest)
  const pass = expect === null ? r.ok : !r.ok && expect.test(r.out)
  if (!pass) failed++
  console.log(`${pass ? 'PASS' : 'FAIL'} ${name}: ${r.ok ? 'accepted' : 'rejected'}: ${r.out.slice(0, 160)}`)
}

// The importer is stateless without a destination: the same input gives the same summary.
{
  const digest = sha(exportBytes)
  const a = run(exportBytes, bomBytes, digest), b = run(exportBytes, bomBytes, digest)
  const pass = a.ok && b.ok && a.out === b.out
  if (!pass) failed++
  console.log(`${pass ? 'PASS' : 'FAIL'} idempotent re-import: ${pass ? 'identical summaries' : a.out + ' / ' + b.out}`)
}

// Writing a digest-named snapshot must stop until central has reviewed the new parts and blocked IDs.
{
  const dest = mkdtempSync(join(tmpdir(), 'ao-usage-dest-'))
  const r = run(exportBytes, bomBytes, sha(exportBytes), dest)
  const left = readdirSync(dest)
  const pass = !r.ok && /review identities first/.test(r.out) && left.length === 0
  if (!pass) failed++
  console.log(`${pass ? 'PASS' : 'FAIL'} snapshot write before review: ${r.ok ? 'accepted' : 'rejected'}: ${r.out.slice(0, 80)}; ${left.length} files written`)
  rmSync(dest, {recursive: true})
}

const summary = JSON.parse(run(exportBytes, bomBytes, sha(exportBytes)).out)
console.log(`INFO blocked: ${summary.blocked.join(' ')}; new parts: ${summary.newParts.length}; count ${summary.count}, dnp ${summary.dnp}`)
const exportData = JSON.parse(exportBytes)
for (const id of summary.blocked) {
  const sites = exportData.placements.filter(p => p.part === id).map(p => p.refdes)
  console.log(`INFO blocked ${id}: ${sites.join(' ')}`)
}

// Shared part records must be identical across variants, or central would report a canonical conflict.
if (otherPath) {
  const {validate} = await import(importer)
  const other = JSON.parse(readFileSync(otherPath))
  let msg
  try { validate(JSON.parse(exportBytes), bomBytes, other.parts); msg = 'accepted with the other variant parts as master' }
  catch (e) { msg = 'rejected: ' + e.message; failed++ }
  console.log(`${msg.startsWith('accepted') ? 'PASS' : 'FAIL'} cross-variant canonical parts: ${msg}`)
}
if (previousPath) {
  const {validate} = await import(importer)
  const prev = JSON.parse(readFileSync(previousPath))
  const mine = JSON.parse(exportBytes)
  const changed = mine.parts.filter(p => { const q = prev.parts.find(x => x.id === p.id); return q && !isDeepStrictEqual(p, q) }).map(p => p.id)
  const added = mine.parts.filter(p => !prev.parts.some(x => x.id === p.id)).map(p => p.id)
  const dropped = prev.parts.filter(p => !mine.parts.some(x => x.id === p.id)).map(p => p.id)
  let msg
  try { validate(mine, bomBytes, prev.parts); msg = 'accepted with the previous snapshot parts as master' }
  catch (e) { msg = 'rejected: ' + e.message }
  console.log(`INFO previous snapshot ${prev.revision} as master: ${msg}; changed part records: ${changed.join(' ') || 'none'}; added: ${added.join(' ') || 'none'}; dropped: ${dropped.join(' ') || 'none'}`)
}
rmSync(dir, {recursive: true})
process.exit(failed ? 1 : 0)
