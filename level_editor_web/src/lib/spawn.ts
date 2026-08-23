/**
 * SpawnRule 的语义层：把 json 里的 rule / func 数字翻译成人话，
 * 并给常用的几个 func 标注 param 各位是什么。
 *
 * 元数据由 tools/gen_editor_meta.py 从反编译源码里抽出来，不是手写的：
 *   rules.json  <- leveltrigger.g_RuleClass + cs_other.TRIGGER_*
 *   funcs.json  <- linespawnaction.g_SpawnFunc / levelspawnaction.g_SpawnFunc
 */
import rulesJson from '../data/rules.json'
import funcsJson from '../data/funcs.json'
import classifyJson from '../data/classify.json'
import monstersJson from '../data/monsters.json'
import baseMonsterJson from '../data/basemonster.json'
import levelsJson from '../data/levels.json'
import buildsJson from '../data/builds.json'
import npcsJson from '../data/npcs.json'
import challengesJson from '../data/challenges.json'
import rewardsJson from '../data/rewards.json'

export interface RuleMeta {
  const: string
  handler: string
  /** AttentionArgChange 会在 param 前自动补一个参数 */
  argPrefix: 'scene' | 'line' | 'default' | 'unknown'
}
export interface FuncMeta {
  const: string
  handler: string
}

export const RULES = rulesJson as Record<string, RuleMeta>
export const FUNCS = funcsJson as { line: Record<string, FuncMeta>; level: Record<string, FuncMeta> }
export const CLASSIFY = classifyJson as Record<string, string>
export const MONSTERS = monstersJson as Record<string, { name: string; base: number; wars: number[] }>
export const BASE_MONSTER = baseMonsterJson as Record<string, number[]>

export const LEVELS = levelsJson as Record<string, { name: string; dev: string; hide: number }>
export const BUILDS = buildsJson as Record<string, string>
export const NPCS = npcsJson as Record<string, string>
export const CHALLENGES = challengesJson as Record<string, { name: string; detail: string }>
export const REWARDS = rewardsJson as Record<string, { name: string; desc: string }>

/** func 11 ADDROOMCHALLENGE 的 param[0] -> 房间挑战 */
export function challengeInfo(id: number | string) {
  return CHALLENGES[String(id)] ?? null
}
export function rewardName(id: number | string): string {
  return REWARDS[String(id)]?.name ?? ''
}

/** 关卡 ID -> 中文名，来自 DataHelper.LevelInfoData */
export function levelName(id: number | string): string {
  return LEVELS[String(id)]?.name ?? ''
}
/** 策划起的内部名，像「一幕-陆吾-BOSS」，定位关卡比正式名还好使 */
export function levelDevName(id: number | string): string {
  return LEVELS[String(id)]?.dev ?? ''
}
export function levelLabel(id: number | string): string {
  const n = levelName(id)
  return n ? `${id} ${n}` : String(id)
}
/** line json 里 initbuild/dynabuild 的 SID -> 建筑名 */
export function buildName(sid: number | string): string {
  return BUILDS[String(sid)] ?? ''
}
/** scenenpc.npc / scenenpc.transfer 的 SID -> NPC 名 */
export function npcName(sid: number | string): string {
  return NPCS[String(sid)] ?? ''
}

/** rule 号的中文说明 —— 取自 docs/spawn_mechanism.md 的语料统计 */
const RULE_NOTE: Record<string, string> = {
  '0': '进入线路立即触发',
  '1': '场景事件（param: [事件ID, 1=进入/2=离开]）',
  '2': '关卡目标达成',
  '3': '整组怪清空（param: [group]）',
  '4': '关卡结束',
  '5': '击杀怪物（param: [group, prefab, 数量]）',
  '6': '血量阈值',
  '8': '场景事件（持续型）',
  '14': '房间目标',
  '15': '房间挑战',
  '17': '石化组清空',
  '18': '组内剩余数阈值',
  '19': '场景事件拓扑',
  '20': '建筑交互',
  '22': '建筑存活',
  '23': '周目判定',
}

/** func 号的中文说明 + param 各位含义 */
interface FuncNote {
  desc: string
  /** param 各位的名字，长度不足的位不标注 */
  params?: string[]
  /** 是不是刷怪类（编辑器里重点高亮） */
  monster?: boolean
}
const FUNC_NOTE: Record<string, FuncNote> = {
  '1': { desc: '开关门' },
  '2': {
    desc: '点位刷怪（旧路径，从 monsterconf 里挑点）',
    params: ['iGroup', 'dPrefab {PrefabID:权重}', 'dAmount {数量:权重}', 'iDelay 秒', 'iSpawnIdx'],
    monster: true,
  },
  '3': { desc: '目标达成（出货 pyc 里是空函数，写了没用）' },
  '4': { desc: '刷奖励 NPC', params: ['dNpc {NpcSID:权重}', '数量/权重表'] },
  '5': { desc: '触发行为' },
  '6': { desc: '场景怪全灭' },
  '7': { desc: '建物件' },
  '8': {
    desc: '刷超级怪',
    params: ['iGroup', 'dPrefab {PrefabID:权重}', 'dAmount {数量:权重}', 'iDelay 秒', 'iSpawnIdx', '超级化SID', '词条SID'],
    monster: true,
  },
  '9': { desc: '线路目标点（出货 pyc 里是空函数，写了没用）' },
  '10': { desc: '移除建筑' },
  '11': { desc: '加房间挑战', params: ['挑战ID', '数量'] },
  '12': {
    desc: '区域刷怪（新路径，怪种来自 roundmonsterconfig + 区域 AssignSID）',
    params: ['iGroup', 'dArea {区域:权重}', 'lstAmount [[数量,权重]…]', 'iDelay 秒', 'iSpawnIdx'],
    monster: true,
  },
  '13': { desc: '触发建筑' },
  '14': { desc: 'NPC 路径' },
  '15': { desc: 'NPC 行为' },
  '16': { desc: '通用通知' },
  '17': {
    desc: '先随机选区域再刷怪',
    params: ['iGroup', 'dArea {区域:权重}', '选几个区域', 'lstAmount [[数量,权重]…]', 'iDelay 秒', 'iSpawnIdx'],
    monster: true,
  },
  '18': { desc: '游戏暂停' },
  '19': { desc: '开始挑战' },
  '20': { desc: '解除濒死' },
  '21': { desc: '石柱' },
  '24': {
    desc: '按区域分别配数量刷怪',
    params: ['iGroup', 'dArea {区域:权重}', '选几个区域', '{区域: {数量:权重}}', 'iDelay 秒', 'iSpawnIdx'],
    monster: true,
  },
  '25': { desc: '进入房间' },
  '29': { desc: 'NPC 显隐' },
  '31': { desc: '播 CG' },
}

export function ruleLabel(rule: number | string): string {
  const k = String(rule)
  const m = RULES[k]
  if (!m) return `rule ${k}（未知）`
  return `${k} ${m.const.replace('TRIGGER_', '')}`
}

export function ruleNote(rule: number | string): string {
  const k = String(rule)
  const m = RULES[k]
  const extra =
    m?.argPrefix === 'scene'
      ? '（实际参数前会自动补 Scene）'
      : m?.argPrefix === 'line'
        ? '（实际参数前会自动补 LineIdx）'
        : ''
  return (RULE_NOTE[k] ?? m?.handler ?? '') + extra
}

export function funcLabel(func: number | string, scope: 'line' | 'level' = 'line'): string {
  const k = String(func)
  const m = FUNCS[scope][k]
  if (!m) return `func ${k}（未知）`
  return `${k} ${m.const.replace(/^(LEVEL_)?SPA[WM]N_/, '')}`
}

export function funcNote(func: number | string, scope: 'line' | 'level' = 'line'): string {
  const k = String(func)
  return FUNC_NOTE[k]?.desc ?? FUNCS[scope][k]?.handler ?? ''
}

export function funcParamNames(func: number | string): string[] {
  return FUNC_NOTE[String(func)]?.params ?? []
}

export function isMonsterFunc(func: number | string): boolean {
  return !!FUNC_NOTE[String(func)]?.monster
}

export function monsterName(sid: number | string): string {
  const m = MONSTERS[String(sid)]
  return m ? m.name : ''
}

export function monsterLabel(sid: number | string): string {
  const n = monsterName(sid)
  return n ? `${sid} ${n}` : String(sid)
}

/** BaseSID -> 具体 MonsterSID 列表（新路径没写死 MonsterSID 时取第一个） */
export function baseToMonsters(baseSid: number | string): number[] {
  return BASE_MONSTER[String(baseSid)] ?? []
}

export function classifyName(id: number | string): string {
  return CLASSIFY[String(id)] ?? String(id)
}

/** 所有怪物，按 SID 排序，供下拉选择 */
export function allMonsters(): { sid: number; name: string; base: number }[] {
  return Object.entries(MONSTERS)
    .map(([sid, v]) => ({ sid: Number(sid), name: v.name, base: v.base }))
    .sort((a, b) => a.sid - b.sid)
}


/* ------------------------------------------------------------------ *
 * param 解读：把 Action.param 里的数字翻译成人话。
 * 形状是从 extracted/levelconf 的真实数据里采样确认的，不是猜的：
 *   func 2/8  [iGroup, {PrefabID:权重}, {数量:权重}, iDelay, iSpawnIdx, ...]
 *   func 4    [{NpcSID:权重}, 数量表]
 *   func 11   [挑战ID, 数量]
 *   func 12   [iGroup, {区域:权重}, [[数量,权重]…], iDelay, iSpawnIdx]
 *   func 17   [iGroup, {区域:权重}, 选几个, [[数量,权重]…], iDelay, iSpawnIdx]
 *   func 24   [iGroup, {区域:权重}, 选几个, {区域:{数量:权重}}, iDelay, iSpawnIdx]
 * ------------------------------------------------------------------ */

const isObj = (v: unknown): v is Record<string, number> =>
  !!v && typeof v === 'object' && !Array.isArray(v)

/** 旧路径：PrefabID 在本线路的 monsterconf 里对应哪些怪 */
function prefabMonsters(line: any, prefabId: string | number): string {
  const hit = new Set<number>()
  for (const m of line?.monsterconf ?? []) {
    if (String(m?.PrefabID) === String(prefabId) && m?.MonsterSID) hit.add(m.MonsterSID)
  }
  if (!hit.size) return ''
  return [...hit].map(monsterLabel).join(' / ')
}

/** 新路径：区域 Index 里配了哪些怪 */
function areaMonsters(line: any, areaIdx: string | number): string {
  const area = (line?.monsterspawn ?? []).find((a: any) => String(a?.Index) === String(areaIdx))
  if (!area) return ''
  const out: string[] = []
  for (const [base, ai] of Object.entries((area.CustomAI ?? {}) as Record<string, any>)) {
    const sid = ai?.MonsterSID
    out.push(sid ? monsterLabel(sid) : `Base ${base}`)
  }
  if (!out.length) {
    for (const [cls, list] of Object.entries((area.AssignSID ?? {}) as Record<string, number[]>)) {
      const names = list.map((b) => baseToMonsters(b).map(monsterLabel).join('/') || `Base ${b}`)
      out.push(`${classifyName(cls)}: ${names.join(', ')}`)
    }
  }
  if (!out.length) out.push('未指定，由 roundmonsterconfig 随机')
  return `${area.IsElite ? '精英 ' : ''}${out.join('；')}`
}

const weighted = (d: Record<string, number>) =>
  Object.entries(d).map(([k, w]) => `${k}(权重${w})`).join('  ')

/** 返回若干行「字段 → 人话」，编辑器直接渲染 */
export function decodeParam(func: number | string, param: any, line: any): [string, string][] {
  const f = String(func)
  const p: any[] = Array.isArray(param) ? param : []
  const out: [string, string][] = []

  if (f === '11') {
    const c = challengeInfo(p[0])
    out.push(['挑战', c ? `${p[0]} ${c.name} —— ${c.detail}` : `${p[0]}（未知，dump RoomChallenge 后可见）`])
    if (p[1] !== undefined) out.push(['数量', String(p[1])])
    return out
  }

  if (f === '4') {
    if (isObj(p[0])) {
      out.push([
        'NPC',
        Object.entries(p[0])
          .map(([sid, w]) => `${npcName(sid) || rewardName(sid) || sid}(权重${w})`)
          .join('  '),
      ])
    }
    return out
  }

  if (f === '2' || f === '8') {
    out.push(['组', String(p[0])])
    if (isObj(p[1])) {
      const parts = Object.entries(p[1]).map(([pid, w]) => {
        const mons = prefabMonsters(line, pid)
        return `${pid}(权重${w})${mons ? ' → ' + mons : ''}`
      })
      out.push(['怪物 prefab', parts.join('  ') || '（空）'])
    }
    if (isObj(p[2])) out.push(['数量', weighted(p[2]) || '（空，按点位数）'])
    if (p[3]) out.push(['延迟', `${p[3]} 秒`])
    if (f === '8' && (p[5] || p[6])) out.push(['超级化 / 词条', `${p[5]} / ${p[6]}`])
    return out
  }

  if (f === '12' || f === '17' || f === '24') {
    out.push(['组', String(p[0])])
    if (isObj(p[1])) {
      const parts = Object.entries(p[1]).map(([idx, w]) => {
        const mons = areaMonsters(line, idx)
        return `区域${idx}(权重${w})${mons ? ' → ' + mons : ''}`
      })
      out.push(['刷怪区域', parts.join('\n') || '（空）'])
    }
    const amount = f === '12' ? p[2] : p[3]
    if (Array.isArray(amount)) {
      out.push(['数量', amount.map((a: any) => (Array.isArray(a) ? `${a[0]}只(权重${a[1]})` : String(a))).join('  ')])
    } else if (isObj(amount)) {
      out.push([
        '各区域数量',
        Object.entries(amount).map(([k, v]) => `区域${k}: ${isObj(v) ? weighted(v as any) : v}`).join('  '),
      ])
    }
    const delay = f === '12' ? p[3] : p[4]
    if (delay) out.push(['延迟', `${delay} 秒`])
    return out
  }

  return out
}
