/**
 * 工程模型：把上传的 data0 / mdataN 组装成「关卡 → 地图 → 线路」的可浏览结构，
 * 并记录改动、导出重打包后的 fls。
 *
 * 名字还原的思路和 tools/unpack_levelconf.py 一样：包里 entry 只有 hash，
 * 拿所有可能的资源名去 nameHash 建一张反查表再匹配。候选名来自
 *   - 固定名 mapinfo.txt / levelinfo.txt
 *   - levelconf 里所有 arealine 引用到的 line 名
 *   - extralines.json（levelconf 没引用、但包里确实存在的孤儿 line）
 *   - residx 里每个 mapid 的二进制资源 <mapid>.<后缀>
 */
import { nameHash } from './namehash'
import { buildFls0, decodeTextEntry, encodeTextEntry, isFls0, parseFls0, type Fls0Entry } from './fls0'
import extraLines from '../data/extralines.json'

export interface LevelConfEntry {
  map: number
  arealine: Record<string, Record<string, number>>
  topology?: number[][]
  roundfilter?: Record<string, unknown>
}

export interface PackEntry {
  hash: number
  /** 还原出来的资源名，如 '1_0203001.txt'；认不出来就是 null */
  name: string | null
  /** 文本资源（.txt/.json）才会解出 json */
  json: unknown | null
  size: number
  raw: Uint8Array
}

export interface Pack {
  packName: string
  fileName: string
  bytes: Uint8Array
  entries: PackEntry[]
}

export interface MapView {
  mapId: number
  packName: string
  /** 关卡 id 列表（levelconf 里 map == mapId 的） */
  levels: string[]
  mapinfo: any | null
  levelinfo: any | null
  /** line 名 -> entry */
  lines: Map<string, PackEntry>
  /** 认不出名字的条目 */
  unknown: PackEntry[]
}

const BIN_SUFFIXES = ['hidepos', 'pxsc', 'map3dnavmesh', 'flynav']
const TEXT_SUFFIX = /\.(txt|json)$/i

export class Project {
  levelconf: Record<string, LevelConfEntry> = {}
  residx: Record<string, string> = {}
  packs = new Map<string, Pack>()
  /** packName -> (hash -> 新的 json 文本)。导出时套用。 */
  edits = new Map<string, Map<number, string>>()
  /** 已登记但还没解析的包：packName -> File。
   *  游戏目录下有 292 个 fls、好几百 MB，一次全读进内存不现实，
   *  所以只登记文件句柄，选到哪张图才解哪个包。 */
  pending = new Map<string, File>()
  /** hash -> 资源名 */
  private hash2name = new Map<number, string>()
  notes: string[] = []

  get hasIndex() {
    return Object.keys(this.levelconf).length > 0
  }

  /** 登记一个文件句柄，不读内容。 */
  addFileHandle(file: File): string {
    const packName = file.name.replace(/\.fls$/i, '')
    if (!this.packs.has(packName)) this.pending.set(packName, file)
    return packName
  }

  /** 这个包在不在（已解析或已登记） */
  knowsPack(packName: string): boolean {
    return this.packs.has(packName) || this.pending.has(packName)
  }

  /** 要用某个包时才真正读盘 + 解析 */
  async ensurePack(packName: string): Promise<boolean> {
    if (this.packs.has(packName)) return true
    const f = this.pending.get(packName)
    if (!f) return false
    this.addPack(f.name, new Uint8Array(await f.arrayBuffer()))
    this.pending.delete(packName)
    return true
  }

  /** 上传一个 .fls。data0 会顺带建索引。 */
  addPack(fileName: string, bytes: Uint8Array) {
    if (!isFls0(bytes)) throw new Error(`${fileName} 不是 FLS0 包（data1~data3 是另一种格式，这里用不上）`)
    const packName = fileName.replace(/\.fls$/i, '')
    const raw = parseFls0(bytes)

    const isData0 =
      raw.length === 2 &&
      raw.some((e) => e.hash === nameHash('levelconf.txt')) &&
      raw.some((e) => e.hash === nameHash('residx.txt'))

    if (isData0) {
      const lc = raw.find((e) => e.hash === nameHash('levelconf.txt'))!
      const ri = raw.find((e) => e.hash === nameHash('residx.txt'))!
      this.levelconf = JSON.parse(decodeTextEntry(lc.data, lc.hash))
      this.residx = JSON.parse(decodeTextEntry(ri.data, ri.hash))
      this.rebuildNameTable()
      this.notes.push(
        `${fileName}：索引已载入，${Object.keys(this.levelconf).length} 关 / ${Object.keys(this.residx).length} 条资源`,
      )
    }

    this.packs.set(packName, {
      packName,
      fileName,
      bytes,
      entries: raw.map((e) => this.decorate(e)),
    })

    // data0 之后才建得起名字表，已经载入的包要重新认名
    if (isData0) this.reresolveAll()
    return packName
  }

  private decorate(e: Fls0Entry): PackEntry {
    const name = this.hash2name.get(e.hash) ?? null
    let json: unknown | null = null
    if (name && TEXT_SUFFIX.test(name)) {
      try {
        json = JSON.parse(decodeTextEntry(e.data, e.hash))
      } catch {
        json = null
      }
    } else if (!name) {
      // 名字不认识，但内容可能仍是文本，试一把
      try {
        const t = decodeTextEntry(e.data, e.hash)
        if (t.startsWith('{') || t.startsWith('[')) json = JSON.parse(t)
      } catch {
        json = null
      }
    }
    return { hash: e.hash, name, json, size: e.data.length, raw: e.data }
  }

  private reresolveAll() {
    for (const pack of this.packs.values()) {
      pack.entries = parseFls0(pack.bytes).map((e) => this.decorate(e))
    }
  }

  private rebuildNameTable() {
    const add = (n: string) => this.hash2name.set(nameHash(n), n)
    add('levelconf.txt')
    add('residx.txt')
    add('mapinfo.txt')
    add('levelinfo.txt')
    for (const conf of Object.values(this.levelconf)) {
      for (const lines of Object.values(conf.arealine ?? {})) {
        for (const lineName of Object.keys(lines)) add(`${lineName}.txt`)
      }
    }
    for (const n of extraLines as string[]) add(`${n}.txt`)
    for (const key of Object.keys(this.residx)) {
      const mapId = key.split('/')[0]
      for (const s of BIN_SUFFIXES) add(`${mapId}.${s}`)
    }
  }

  /** 某个包里能看到哪些地图 */
  mapsOfPack(packName: string): number[] {
    const out = new Set<number>()
    for (const [key, pack] of Object.entries(this.residx)) {
      if (pack !== packName) continue
      const [mapId, suffix] = key.split('/')
      if (suffix === 'json') out.add(Number(mapId))
    }
    return [...out].sort((a, b) => a - b)
  }

  /** 所有已载入包覆盖到的地图 */
  loadedMaps(): { mapId: number; packName: string }[] {
    const out: { mapId: number; packName: string }[] = []
    for (const packName of this.packs.keys()) {
      for (const mapId of this.mapsOfPack(packName)) out.push({ mapId, packName })
    }
    return out.sort((a, b) => a.mapId - b.mapId)
  }

  /** 缺哪些 mdata 才能看全（按幕过滤） */
  missingPacksForAct(act: number | null): string[] {
    const want = new Set<string>()
    for (const [levelId, conf] of Object.entries(this.levelconf)) {
      if (act !== null && layerOfLevel(levelId) !== act) continue
      const p = this.residx[`${conf.map}/json`]
      if (p && !this.knowsPack(p)) want.add(p)
    }
    return [...want].sort()
  }

  viewMap(mapId: number): MapView | null {
    const packName = this.residx[`${mapId}/json`]
    if (!packName) return null
    const pack = this.packs.get(packName)
    if (!pack) return null

    const levels = Object.entries(this.levelconf)
      .filter(([, c]) => c.map === mapId)
      .map(([id]) => id)
      .sort()

    // 这张地图会用到的 line 名（levelconf 驱动）
    const wanted = new Set<string>()
    for (const id of levels) {
      for (const lines of Object.values(this.levelconf[id].arealine ?? {})) {
        for (const n of Object.keys(lines)) wanted.add(n)
      }
    }

    const lines = new Map<string, PackEntry>()
    const unknown: PackEntry[] = []
    let mapinfo: any = null
    let levelinfo: any = null
    for (const e of pack.entries) {
      if (e.name === 'mapinfo.txt') mapinfo = e.json
      else if (e.name === 'levelinfo.txt') levelinfo = e.json
      else if (e.name?.endsWith('.txt')) lines.set(e.name.replace(/\.txt$/, ''), e)
      else if (!e.name && e.json) unknown.push(e)
    }
    // 包里一张 mdata 可能装了多张图，只保留本图引用到的 + 孤儿
    return { mapId, packName, levels, mapinfo, levelinfo, lines, unknown }
  }

  /** 取一条 line 的当前内容（含未导出的改动） */
  lineJson(packName: string, entry: PackEntry): any {
    const ed = this.edits.get(packName)?.get(entry.hash)
    return ed ? JSON.parse(ed) : entry.json
  }

  setLineJson(packName: string, hash: number, obj: unknown) {
    let m = this.edits.get(packName)
    if (!m) {
      m = new Map()
      this.edits.set(packName, m)
    }
    m.set(hash, JSON.stringify(obj))
  }

  revert(packName: string, hash: number) {
    this.edits.get(packName)?.delete(hash)
  }

  editCount(packName?: string): number {
    if (packName) return this.edits.get(packName)?.size ?? 0
    let n = 0
    for (const m of this.edits.values()) n += m.size
    return n
  }

  /** 把改动写回，得到新的 .fls 字节 */
  exportPack(packName: string): Uint8Array {
    const pack = this.packs.get(packName)
    if (!pack) throw new Error(`没有载入 ${packName}`)
    const ed = this.edits.get(packName)
    const entries: Fls0Entry[] = parseFls0(pack.bytes).map((e) => {
      const text = ed?.get(e.hash)
      return text ? { hash: e.hash, data: encodeTextEntry(text, e.hash) } : e
    })
    return buildFls0(entries)
  }
}

/** GetLevelLayer: iLevel // 100000 % 10 —— 第几幕 */
export function layerOfLevel(levelId: string | number): number {
  return Math.floor(Number(levelId) / 100000) % 10
}
