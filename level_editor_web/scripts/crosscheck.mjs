import { readFileSync, writeFileSync } from 'node:fs'
import { resolve } from 'node:path'
import * as esbuild from 'esbuild'
const proj = process.cwd(), repo = resolve(proj, '..')
async function load(rel) {
  const out = await esbuild.build({ entryPoints: [resolve(proj, rel)], bundle: true, write: false,
    format: 'esm', platform: 'neutral', loader: { '.json': 'json' } })
  return import('data:text/javascript;base64,' + Buffer.from(out.outputFiles[0].text).toString('base64'))
}
const { Project } = await load('src/lib/project.ts')
const p = new Project()
p.addPack('data0.fls', new Uint8Array(readFileSync(resolve(repo, 'fls/data0.fls'))))
p.addPack('mdata127.fls', new Uint8Array(readFileSync(resolve(repo, 'fls/mdata127.fls'))))
const view = p.viewMap(1120404)
const [name, entry] = [...view.lines.entries()][0]
const line = p.lineJson(view.packName, entry)
// 复刻界面上的“全线路换怪”
for (const a of line.monsterspawn ?? []) {
  const tmpl = Object.values(a.CustomAI ?? {})[0] ?? Object.values(a.DefaultAI ?? {})[0] ?? { DefCnt: 1 }
  const next = JSON.parse(JSON.stringify(tmpl)); next.MonsterSID = 39011; if (!next.DefCnt) next.DefCnt = 1
  if (a.AssignSID && Object.keys(a.AssignSID).length)
    a.AssignSID = Object.fromEntries(Object.keys(a.AssignSID).map(c => [c, [3901]]))
  a.CustomAI = { '3901': next }
}
p.setLineJson(view.packName, entry.hash, line)
writeFileSync('/tmp/mdata127.mod.fls', Buffer.from(p.exportPack('mdata127')))
console.log('导出 /tmp/mdata127.mod.fls，改动线路', name)
