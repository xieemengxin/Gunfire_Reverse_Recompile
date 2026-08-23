/**
 * 把一条 line 的 json 拆成可画的图层。
 * 坐标是 Unity 的 (x, y, z)，俯视图用 x 横、z 纵，y 只作为悬浮信息（高度）。
 */
import { buildName, npcName } from './spawn'

export type Vec3 = [number, number, number]

export interface Marker {
  pos: Vec3
  label: string
  detail?: string
}
export interface Poly {
  pts: Vec3[]
  label: string
  closed: boolean
}
export interface Layer {
  key: string
  name: string
  color: string
  markers: Marker[]
  polys: Poly[]
}

const isVec3 = (v: any): v is Vec3 =>
  Array.isArray(v) && v.length === 3 && v.every((n) => typeof n === 'number' && Number.isFinite(n))

function pushList(out: Marker[], list: any, posKey: string, label: (e: any, i: number) => string) {
  if (!Array.isArray(list)) return
  list.forEach((e, i) => {
    const p = e?.[posKey]
    if (isVec3(p)) out.push({ pos: p, label: label(e, i) })
  })
}

export function buildLayers(line: any): Layer[] {
  const layers: Layer[] = []
  const add = (key: string, name: string, color: string, markers: Marker[], polys: Poly[] = []) => {
    if (markers.length || polys.length) layers.push({ key, name, color, markers, polys })
  }

  // 刷怪区域（多边形）
  const areaPolys: Poly[] = []
  const areaCenters: Marker[] = []
  if (Array.isArray(line?.monsterarea)) {
    line.monsterarea.forEach((a: any, i: number) => {
      if (Array.isArray(a?.vertices) && a.vertices.every(isVec3)) {
        areaPolys.push({ pts: a.vertices, label: `area#${i} group=${a.group}`, closed: true })
      }
      if (isVec3(a?.center)) areaCenters.push({ pos: a.center, label: `area#${i} group=${a.group}` })
    })
  }
  add('monsterarea', '刷怪区域', '#f59e0b', areaCenters, areaPolys)

  // 新路径刷怪点：每个 monsterspawn 一组 SpawnPos
  const spawn: Marker[] = []
  if (Array.isArray(line?.monsterspawn)) {
    line.monsterspawn.forEach((s: any, i: number) => {
      const assign = s?.AssignSID
        ? Object.entries(s.AssignSID as Record<string, number[]>)
            .map(([c, l]) => `${c}:[${l.join(',')}]`)
            .join(' ')
        : '—'
      const sids = s?.CustomAI
        ? Object.entries(s.CustomAI as Record<string, any>)
            .map(([b, ai]) => `${b}→${ai?.MonsterSID ?? 0}`)
            .join(' ')
        : ''
      if (Array.isArray(s?.SpawnPos)) {
        s.SpawnPos.forEach((p: any) => {
          if (isVec3(p)) {
            spawn.push({
              pos: p,
              label: `spawn#${s?.Index ?? i}${s?.IsElite ? ' 精英' : ''}`,
              detail: `AssignSID ${assign}${sids ? ' | CustomAI ' + sids : ''}`,
            })
          }
        })
      }
    })
  }
  add('monsterspawn', '刷怪点（新）', '#ef4444', spawn)

  // 旧路径预置怪
  const conf: Marker[] = []
  if (Array.isArray(line?.monsterconf)) {
    line.monsterconf.forEach((m: any) => {
      if (isVec3(m?.Pos)) {
        conf.push({
          pos: m.Pos,
          label: `SID ${m.MonsterSID}`,
          detail: `group=${m.GroupID} prefab=${m.PrefabID} no=${m.MonsterID} grade=${m.Grade}`,
        })
      }
    })
  }
  add('monsterconf', '预置怪（旧）', '#dc2626', conf)

  const elite: Marker[] = []
  pushList(elite, line?.monsterelitepos, 'Center', (e) => `elite#${e.ID}`)
  add('elitepos', '精英点', '#a855f7', elite)

  const show: Marker[] = []
  pushList(show, line?.monstershowpos, 'Center', (e) => `show#${e.ID}`)
  add('showpos', '展示点', '#94a3b8', show)

  const born: Marker[] = []
  pushList(born, line?.bornpos, 'Pos', (e) => `出生 SID${e.SID}`)
  add('bornpos', '玩家出生', '#22c55e', born)

  const relife: Marker[] = []
  pushList(relife, line?.relifepos, 'Pos', (e) => `复活 SID${e.SID}`)
  add('relifepos', '复活点', '#4ade80', relife)

  const transfer: Marker[] = []
  pushList(transfer, line?.transferpos, 'Pos', (e) => `传送 SID${e.SID}`)
  add('transferpos', '传送点', '#06b6d4', transfer)

  const goal: Marker[] = []
  const g = line?.goalpos
  if (isVec3(g?.Pos)) goal.push({ pos: g.Pos, label: `目标 prefab=${g.Prefab}` })
  else if (Array.isArray(g)) pushList(goal, g, 'Pos', () => '目标')
  add('goalpos', '通关目标', '#eab308', goal)

  const build: Marker[] = []
  const bName = (e: any, tag: string) => {
    const n = buildName(e?.SID)
    return n ? `${n}（${tag} ${e.SID}）` : `${tag} ${e?.Prefab}`
  }
  pushList(build, line?.initbuild, 'Origin', (e) => bName(e, 'build'))
  pushList(build, line?.dynabuild, 'Origin', (e) => bName(e, 'dyna'))
  add('build', '建筑', '#3b82f6', build)

  const ob: Marker[] = []
  pushList(ob, line?.lineob, 'Origin', (e) => `ob ${e.Prefab}`)
  pushList(ob, line?.dynaob, 'Origin', (e) => `dynaob ${e.Prefab}`)
  add('lineob', '场景物件', '#64748b', ob)

  const npc: Marker[] = []
  const nName = (e: any, tag: string) => {
    const n = npcName(e?.SID)
    return n ? `${n}（${tag} ${e.SID}）` : `${tag} ${e?.GlobalPrefab}`
  }
  pushList(npc, line?.scenenpc?.npc, 'Pos', (e) => nName(e, 'npc'))
  pushList(npc, line?.scenenpc?.transfer, 'Pos', (e) => nName(e, '传送门'))
  add('npc', 'NPC / 传送门', '#ec4899', npc)

  // posline: {名字: [[x,y,z], ...]}
  const linePolys: Poly[] = []
  if (line?.posline && typeof line.posline === 'object') {
    for (const [name, pts] of Object.entries(line.posline as Record<string, any>)) {
      if (Array.isArray(pts) && pts.length > 1 && pts.every(isVec3)) {
        linePolys.push({ pts: pts as Vec3[], label: name, closed: false })
      }
    }
  }
  add('posline', '路径', '#14b8a6', [], linePolys)

  return layers
}

export interface Bounds {
  minX: number
  maxX: number
  minZ: number
  maxZ: number
}

export function boundsOf(layers: Layer[]): Bounds | null {
  let minX = Infinity, maxX = -Infinity, minZ = Infinity, maxZ = -Infinity
  const eat = (p: Vec3) => {
    if (p[0] < minX) minX = p[0]
    if (p[0] > maxX) maxX = p[0]
    if (p[2] < minZ) minZ = p[2]
    if (p[2] > maxZ) maxZ = p[2]
  }
  for (const l of layers) {
    for (const m of l.markers) eat(m.pos)
    for (const p of l.polys) p.pts.forEach(eat)
  }
  if (!Number.isFinite(minX)) return null
  if (maxX - minX < 1) { minX -= 1; maxX += 1 }
  if (maxZ - minZ < 1) { minZ -= 1; maxZ += 1 }
  return { minX, maxX, minZ, maxZ }
}
