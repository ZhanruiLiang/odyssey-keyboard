// gen.ts CONFIG.ts OUT_PREFIX [unibody|left|right]: make the switch holders -> OUT_PREFIX.{step,stl,meta.json}
// Run by holders.sh, which puts the holder generator's folder in place of @GEN@.
import { stripTypeScriptTypes } from 'node:module'
import { readFileSync, writeFileSync } from 'node:fs'
import { setup } from '@GEN@/src/model_gen/node-model'
import { newGeometry } from '$lib/worker/config'
import { cutWithConnector, keyHoles, makeWalls, webSolid } from '$lib/worker/model'
import { Assembly } from '$lib/worker/modeling/assembly'
import { blobSTL, combine } from '$lib/worker/modeling/index'
import ETrsf, { mirror, unibody } from '$lib/worker/modeling/transformation-ext'
import Trsf from '$lib/worker/modeling/transformation'

const STL_TOLERANCE = { tolerance: 1e-2, angularTolerance: 1 }

function readConfig(path: string, part: string) {
  const js = stripTypeScriptTypes(readFileSync(path, 'utf8'))
  const body = js.replace('export default', 'return')
  return Function('Trsf', 'mirror', 'unibody', body)(ETrsf, mirror, unibody)[part]
}

async function writeBlob(path: string, blob: Blob) {
  writeFileSync(path, Buffer.from(await blob.arrayBuffer()))
}

const [configPath, outPrefix, part = 'unibody'] = process.argv.slice(2)
await setup()
const config = readConfig(configPath, part)
const geometry = newGeometry(config)
const { floorZ, bottomZ } = geometry
console.log('keys', config.keys.length, 'floorZ', floorZ, 'bottomZ', bottomZ)

const buildWalls = () =>
  makeWalls(config, geometry.allWallCriticalPoints(), geometry.worldZ, bottomZ).toSolid(true, false)
const buildWeb = () => webSolid(config, geometry).toSolid(true, true)
const buildHolders = () => keyHoles(config, geometry.keyHolesTrsfs)

async function writeStep() {
  let walls = buildWalls()
  if (geometry.connectorOrigin) {
    walls = cutWithConnector(config, walls, geometry.connectorOrigin)
  }
  const web = buildWeb()
  const holders = await buildHolders()
  const assembly = new Assembly()
  assembly.add('Walls', walls)
  assembly.add('Web', web)
  assembly.add('Switch Holders', holders)
  const shifted = assembly.transform(new Trsf().translate(0, 0, -floorZ))
  await writeBlob(outPrefix + '.step', shifted.blobSTEP())
}

// Builds the parts again: those used for the STEP file can't be reused.
async function writeStl() {
  const solid = combine([buildWalls(), buildWeb(), await buildHolders()])
  await writeBlob(outPrefix + '.stl', blobSTL(solid.translateZ(-floorZ), STL_TOLERANCE))
}

function writeMeta() {
  const meta = {
    floorZ,
    bottomZ,
    nkeys: config.keys.length,
    trsfs: geometry.keyHolesTrsfs.map((t: any) => t.matrix()),
    ids: config.keys.map((k: any) => k.keycap?.letter),
  }
  writeFileSync(outPrefix + '.meta.json', JSON.stringify(meta))
}

await writeStep()
await writeStl()
writeMeta()
console.log('done')
