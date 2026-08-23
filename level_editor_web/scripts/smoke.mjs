/**
 * 把 TS 里的解析逻辑拿到 node 下跑一遍，和 Python 侧的产物对拍。
 * 改完 src/lib/*.ts 一定要跑：  node scripts/smoke.mjs
 */
import { readFileSync, existsSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { dirname, resolve } from 'node:path'
import * as esbuild from 'esbuild'

const here = dirname(fileURLToPath(import.meta.url))
const proj = resolve(here, '..')
const repo = resolve(proj, '..')

async function load(rel) {
  const out = await esbuild.build({
    entryPoints: [resolve(proj, rel)],
    bundle: true,
    write: false,
    format: 'esm',
    platform: 'neutral',
    loader: { '.json': 'json' },
  })
  const code = out.outputFiles[0].text
  return import('data:text/javascript;base64,' + Buffer.from(code).toString('base64'))
}

let fail = 0
const ok = (cond, msg) => {
  console.log((cond ? '  ok   ' : '  FAIL ') + msg)
  if (!cond) fail++
}

const { nameHash, nameHashSelfTest } = await load('src/lib/namehash.ts')
const { parseFls0, buildFls0, decodeTextEntry } = await load('src/lib/fls0.ts')

console.log('[1] nameHash')
ok(nameHashSelfTest() === null, 'self test: ' + (nameHashSelfTest() ?? '全部通过'))

console.log('[2] data0 解析')
const p0 = resolve(repo, 'fls/data0.fls')
if (!existsSync(p0)) {
  console.log('  skip  找不到 ' + p0)
} else {
  const buf = new Uint8Array(readFileSync(p0))
  const entries = parseFls0(buf)
  ok(entries.length === 2, `条目数 ${entries.length}（应为 2）`)
  const hashes = entries.map((e) => e.hash >>> 0).sort((a, b) => a - b)
  ok(hashes.includes(nameHash('levelconf.txt')), 'levelconf.txt 命中')
  ok(hashes.includes(nameHash('residx.txt')), 'residx.txt 命中')

  const lcEntry = entries.find((e) => e.hash === nameHash('levelconf.txt'))
  const lc = JSON.parse(decodeTextEntry(lcEntry.data, lcEntry.hash))
  ok(Object.keys(lc).length === 549, `levelconf 关卡数 ${Object.keys(lc).length}（应为 549）`)

  const ref = resolve(repo, 'extracted/extracted_data0/fls0_0xA4ECD129_0000.json')
  if (existsSync(ref)) {
    const want = JSON.parse(readFileSync(ref, 'utf-8'))
    ok(JSON.stringify(lc) === JSON.stringify(want), '与 Python 解出的 levelconf 完全一致')
  }

  console.log('[3] 原样重建应逐字节一致')
  const rebuilt = buildFls0(entries)
  ok(rebuilt.length === buf.length, `长度 ${rebuilt.length} vs ${buf.length}`)
  let diff = -1
  for (let i = 0; i < Math.min(rebuilt.length, buf.length); i++) {
    if (rebuilt[i] !== buf[i]) { diff = i; break }
  }
  ok(diff === -1, diff === -1 ? 'data0 往返逐字节一致' : `首个差异字节 @${diff}`)
}

console.log('[4] mdata 抽样')
const mp = resolve(repo, 'fls/mdata1.fls')
if (!existsSync(mp)) {
  console.log('  skip  找不到 ' + mp)
} else {
  const buf = new Uint8Array(readFileSync(mp))
  const entries = parseFls0(buf)
  ok(entries.length > 0, `mdata1 条目数 ${entries.length}`)
  const mi = entries.find((e) => e.hash === nameHash('mapinfo.txt'))
  ok(!!mi, 'mapinfo.txt 命中')
  if (mi) {
    const j = JSON.parse(decodeTextEntry(mi.data, mi.hash))
    ok(typeof j === 'object', 'mapinfo 能解成 JSON，键：' + Object.keys(j).slice(0, 6).join(','))
  }
  const rebuilt = buildFls0(entries)
  let same = rebuilt.length === buf.length
  if (same) for (let i = 0; i < buf.length; i++) if (rebuilt[i] !== buf[i]) { same = false; break }
  ok(same, 'mdata1 往返逐字节一致')
}

console.log('[5] Project 端到端')
{
  const { Project } = await load('src/lib/project.ts')
  const p0 = resolve(repo, 'fls/data0.fls')
  if (!existsSync(p0)) {
    console.log('  skip  没有 data0')
  } else {
    const proj = new Project()
    proj.addPack('data0.fls', new Uint8Array(readFileSync(p0)))
    ok(proj.hasIndex, `索引已建：${Object.keys(proj.levelconf).length} 关 / ${Object.keys(proj.residx).length} 条资源`)

    // 挑一个真实存在的 mdata 载进来
    let picked = null
    for (const [key, pack] of Object.entries(proj.residx)) {
      if (!key.endsWith('/json')) continue
      const f = resolve(repo, `fls/${pack}.fls`)
      if (existsSync(f)) { picked = { pack, file: f, mapId: Number(key.split('/')[0]) }; break }
    }
    if (!picked) {
      console.log('  skip  fls/ 下没有对应的 mdata')
    } else {
      proj.addPack(`${picked.pack}.fls`, new Uint8Array(readFileSync(picked.file)))
      const view = proj.viewMap(picked.mapId)
      ok(!!view, `viewMap(${picked.mapId}) 来自 ${picked.pack}`)
      ok(!!view.mapinfo, 'mapinfo 解出来了')
      ok(view.lines.size > 0, `线路数 ${view.lines.size}，未还原名字 ${view.unknown.length}`)

      const [lineName, entry] = [...view.lines.entries()][0]
      const line = proj.lineJson(view.packName, entry)
      ok(!!line, `line ${lineName} 能解出 JSON，键 ${Object.keys(line).length} 个`)

      // 改一处再导出，重新解析应当读回改动，且其它条目不受影响
      const edited = JSON.parse(JSON.stringify(line))
      edited.__smoke__ = 12345
      proj.setLineJson(view.packName, entry.hash, edited)
      const out = proj.exportPack(view.packName)
      const proj2 = new Project()
      proj2.addPack('data0.fls', new Uint8Array(readFileSync(p0)))
      proj2.addPack(`${picked.pack}.fls`, out)
      const view2 = proj2.viewMap(picked.mapId)
      const back = view2.lines.get(lineName)
      ok(back && back.json && back.json.__smoke__ === 12345, '导出后重新解析，改动读得回来')
      ok(view2.lines.size === view.lines.size, `条目数不变 ${view2.lines.size}`)

      // 图层
      const { buildLayers, boundsOf } = await load('src/lib/geometry.ts')
      let withGeom = 0
      let namedBuild = 0, namedNpc = 0
      for (const [, e] of view.lines) {
        const ls = buildLayers(proj.lineJson(view.packName, e))
        if (boundsOf(ls)) withGeom++
        for (const l of ls) {
          if (l.key === 'build') namedBuild += l.markers.filter(m => !/^(build|dyna) \d+$/.test(m.label)).length
          if (l.key === 'npc') namedNpc += l.markers.filter(m => !/^(npc|传送门) \d+$/.test(m.label)).length
        }
      }
      ok(withGeom > 0, `${withGeom}/${view.lines.size} 条线路能画出俯视图`)

      // 关卡名 / 建筑名 / NPC 名（来自 GuGuMod 的 Dumps）
      const { levelName, levelDevName, buildName, npcName } = await load('src/lib/spawn.ts')
      ok(levelName('1101005') === '龙陵墓穴-长生殿', `levelName(1101005) = ${levelName('1101005')}`)
      ok(levelDevName('1101005') === '一幕-陆吾-BOSS', `devName(1101005) = ${levelDevName('1101005')}`)
      ok(buildName(1121) === '守卫目标', `buildName(1121) = ${buildName(1121)}`)
      ok(npcName(1201) === '二幕通关传送门', `npcName(1201) = ${npcName(1201)}`)

      // param 解读：func 11 挑战 / func 2 旧路径 prefab→怪物
      const { decodeParam, challengeInfo } = await load('src/lib/spawn.ts')
      const c = challengeInfo(1013)
      ok(c?.name === '守护封印', `challenge 1013 = ${c?.name} —— ${c?.detail}`)
      const d11 = decodeParam(11, [1013, 1], {})
      ok(d11[0]?.[1].includes('守护封印'), `func 11 解读: ${d11[0]?.[1]}`)
      const fakeLine = { monsterconf: [{ PrefabID: 2001, MonsterSID: 20011 }] }
      const d2 = decodeParam(2, [1, { '2001': 100 }, { '1': 10 }, 0, 0], fakeLine)
      ok(
        d2.some(([, v]) => v.includes('20011') && v.includes('魔化')),
        `func 2 解读: ${d2.map(([k, v]) => k + '=' + v).join(' | ')}`,
      )
      console.log(`       画布上已命名：建筑 ${namedBuild} 个 / NPC ${namedNpc} 个`)
    }
  }
}

console.log(fail ? `\n${fail} 项失败` : '\n全部通过')
process.exit(fail ? 1 : 0)
