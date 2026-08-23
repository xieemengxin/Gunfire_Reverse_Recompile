import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Project, layerOfLevel, type MapView, type PackEntry } from './lib/project'
import { nameHashSelfTest } from './lib/namehash'
import { MapCanvas } from './components/MapCanvas'
import { SpawnRuleEditor } from './components/SpawnRuleEditor'
import { levelDevName, levelName } from './lib/spawn'

const ACTS = [1, 2, 3, 4]

export default function App() {
  const projRef = useRef(new Project())
  const proj = projRef.current
  const [, force] = useState(0)
  const bump = useCallback(() => force((n) => n + 1), [])

  const [act, setAct] = useState<number | null>(null)
  const [mapId, setMapId] = useState<number | null>(null)
  const [lineName, setLineName] = useState<string | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [q, setQ] = useState('')

  const selfTest = useMemo(() => nameHashSelfTest(), [])

  const fileRef = useRef<HTMLInputElement>(null)
  const dirRef = useRef<HTMLInputElement>(null)
  const [busy, setBusy] = useState<string | null>(null)

  async function onFiles(files: FileList | File[] | null) {
    if (!files) return
    setErr(null)
    const all = [...files]
    if (!all.length) return // 用户取消了选择，不算错误
    const list = all.filter((f) => f.name.toLowerCase().endsWith('.fls'))
    if (!list.length) {
      setErr(`选了 ${all.length} 个文件，但没有 .fls`)
      return
    }
    // data0 先进，才建得起名字表；其余只登记句柄，用到再读
    list.sort((a, b) => (a.name.startsWith('data0') ? -1 : b.name.startsWith('data0') ? 1 : 0))
    let handles = 0
    for (const f of list) {
      try {
        if (/^data0\.fls$/i.test(f.name)) {
          setBusy(`解析 ${f.name}…`)
          proj.addPack(f.name, new Uint8Array(await f.arrayBuffer()))
        } else {
          proj.addFileHandle(f)
          handles++
        }
      } catch (e: any) {
        setErr(`${f.name}: ${e.message ?? e}`)
      }
    }
    if (handles) proj.notes.push(`已登记 ${handles} 个包，选到哪张图才解哪个`)
    setBusy(null)
    bump()
  }

  /** 选完必须清空，否则再选同一个文件不会触发 change */
  async function handleInput(e: React.ChangeEvent<HTMLInputElement>) {
    const el = e.currentTarget
    await onFiles(el.files)
    el.value = ''
  }

  async function openMap(mapId: number, packName: string) {
    if (!proj.packs.has(packName)) {
      setBusy(`解析 ${packName}.fls…`)
      try {
        await proj.ensurePack(packName)
      } catch (e: any) {
        setErr(`${packName}: ${e.message ?? e}`)
      }
      setBusy(null)
    }
    setMapId(mapId)
    setLineName(null)
    bump()
  }

  // webkitdirectory / directory 是非标准属性，用 setAttribute 最稳
  useEffect(() => {
    const el = dirRef.current
    if (!el) return
    el.setAttribute('webkitdirectory', '')
    el.setAttribute('directory', '')
  }, [])

  // 整窗拖放
  useEffect(() => {
    const stop = (e: DragEvent) => {
      e.preventDefault()
      e.stopPropagation()
    }
    const drop = (e: DragEvent) => {
      stop(e)
      if (e.dataTransfer?.files?.length) void onFiles(e.dataTransfer.files)
    }
    window.addEventListener('dragover', stop)
    window.addEventListener('drop', drop)
    return () => {
      window.removeEventListener('dragover', stop)
      window.removeEventListener('drop', drop)
    }
  }, [])

  const view: MapView | null = mapId != null ? proj.viewMap(mapId) : null
  const entry: PackEntry | null = view && lineName ? view.lines.get(lineName) ?? null : null
  const lineJson = entry && view ? proj.lineJson(view.packName, entry) : null
  const dirty = entry && view ? proj.edits.get(view.packName)?.has(entry.hash) : false

  // 按幕分组的地图列表
  const mapRows = useMemo(() => {
    const byMap = new Map<number, string[]>()
    for (const [levelId, conf] of Object.entries(proj.levelconf)) {
      if (act !== null && layerOfLevel(levelId) !== act) continue
      const arr = byMap.get(conf.map) ?? []
      arr.push(levelId)
      byMap.set(conf.map, arr)
    }
    const kw = q.trim().toLowerCase()
    return [...byMap.entries()]
      .map(([m, levels]) => {
        const sorted = levels.sort()
        const named = sorted.map((id) => levelName(id)).filter(Boolean)
        return {
          mapId: m,
          levels: sorted,
          // 一张图挂多个关卡，取第一个有名字的当标题
          title: named[0] ?? '',
          dev: levelDevName(sorted[0]) ?? '',
          pack: proj.residx[`${m}/json`] ?? '?',
          loaded: proj.knowsPack(proj.residx[`${m}/json`] ?? ''),
        }
      })
      .filter((r) => {
        if (!kw) return true
        if (String(r.mapId).includes(kw) || r.pack.toLowerCase().includes(kw)) return true
        if (r.title.toLowerCase().includes(kw) || r.dev.toLowerCase().includes(kw)) return true
        return r.levels.some(
          (id) =>
            id.includes(kw) ||
            levelName(id).toLowerCase().includes(kw) ||
            levelDevName(id).toLowerCase().includes(kw),
        )
      })
      .sort((a, b) => a.mapId - b.mapId)
  }, [proj, act, q, proj.packs.size, proj.pending.size, proj.levelconf])

  const missing = useMemo(
    () => proj.missingPacksForAct(act),
    [proj, act, proj.packs.size, proj.pending.size],
  )

  function download(name: string, bytes: Uint8Array) {
    const buf = bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength) as ArrayBuffer
    const blob = new Blob([buf], { type: 'application/octet-stream' })
    const a = document.createElement('a')
    a.href = URL.createObjectURL(blob)
    a.download = name
    a.click()
    URL.revokeObjectURL(a.href)
  }

  return (
    <div className="app">
      <header>
        <h1>Gunfire 关卡编辑器</h1>
        {/* input 必须参与布局，Safari 对 display:none 的 file input 不弹窗，
            所以用 visually-hidden，并且靠 label 转发点击而不是 JS .click() */}
        <label className="btn">
          选文件
          <input ref={fileRef} className="vh" type="file" multiple accept=".fls" onChange={handleInput} />
        </label>
        <label className="btn">
          选整个 game 目录
          <input ref={dirRef} className="vh" type="file" multiple onChange={handleInput} />
        </label>
        <span className="dim small">
          {proj.hasIndex
            ? `已登记 ${proj.packs.size + proj.pending.size} 个包`
            : '先给 data0.fls，或直接把整个 game 目录拖进来'}
        </span>
        {busy && <span className="badge">{busy}</span>}
        <span className="spacer" />
        {selfTest && <span className="err">nameHash 自检失败：{selfTest}</span>}
        {proj.editCount() > 0 && <span className="badge">{proj.editCount()} 处改动</span>}
        {view && proj.editCount(view.packName) > 0 && (
          <button
            className="btn primary"
            onClick={() => download(`${view.packName}.fls`, proj.exportPack(view.packName))}
          >
            导出 {view.packName}.fls
          </button>
        )}
      </header>

      {err && <div className="banner err">{err}</div>}
      {proj.notes.length > 0 && <div className="banner">{proj.notes[proj.notes.length - 1]}</div>}

      {!proj.hasIndex ? (
        <div className="empty dropzone">
          <h2>先载入 <code>data0.fls</code></h2>
          <p className="dropnote">也可以把 <code>game</code> 文件夹或一堆 <code>.fls</code> 直接拖到窗口任意位置。</p>
          <p>
            它带着 <code>levelconf</code>（549 关 → 地图 → 线路名）和 <code>residx</code>
            （地图 → 在哪个 mdata 包）。有了索引才知道该去哪个 mdata 找线路数据。
          </p>
          <p className="dim">
            路径通常是 <code>Gunfire Reborn/Gunfire Reborn_Data/StreamingAssets/game/</code> 或你自己的
            <code> fls/</code> 备份目录。全部解析都在浏览器里跑，文件不上传。
          </p>
        </div>
      ) : (
        <div className="body">
          <aside>
            <div className="filter">
              <button className={'chip' + (act === null ? ' on' : '')} onClick={() => setAct(null)}>
                全部
              </button>
              {ACTS.map((a) => (
                <button key={a} className={'chip' + (act === a ? ' on' : '')} onClick={() => setAct(a)}>
                  第 {a} 幕
                </button>
              ))}
            </div>
            <input
              className="search"
              placeholder="搜地图号 / 关卡号 / 关卡名，如「陆吾」「守护关」"
              value={q}
              onChange={(e) => setQ(e.target.value)}
            />
            {missing.length > 0 && (
              <details className="hint">
                <summary>
                  还缺 {missing.length} 个包才能看全{act === null ? '所有幕' : `第 ${act} 幕`}
                </summary>
                <div className="mono small misslist">{missing.join('  ')}</div>
              </details>
            )}
            <div className="maplist">
              {mapRows.map((r) => (
                <div key={r.mapId}>
                  <button
                    className={'maprow' + (mapId === r.mapId ? ' on' : '') + (r.loaded ? '' : ' miss')}
                    onClick={() => {
                      if (!r.loaded) return
                      void openMap(r.mapId, r.pack)
                    }}
                    title={r.levels.map((id) => `${id} ${levelName(id)} / ${levelDevName(id)}`).join('\n')}
                  >
                    <span className="mapname">
                      <b>{r.title || r.mapId}</b>
                      <i className="dim small">
                        {r.mapId} · {r.pack}
                      </i>
                    </span>
                    <em>{r.levels.length} 关</em>
                  </button>
                  {mapId === r.mapId && view && (
                    <div className="linelist">
                      {[...view.lines.keys()].sort().map((n) => (
                        <button
                          key={n}
                          className={'linerow' + (lineName === n ? ' on' : '')}
                          onClick={() => setLineName(n)}
                        >
                          {n}
                          {proj.edits.get(view.packName)?.has(view.lines.get(n)!.hash) && <i className="dirty" />}
                        </button>
                      ))}
                      {view.unknown.length > 0 && (
                        <div className="dim small pad">
                          另有 {view.unknown.length} 条名字未还原的条目
                        </div>
                      )}
                    </div>
                  )}
                </div>
              ))}
            </div>
          </aside>

          <main>
            {!lineJson ? (
              <div className="empty small">
                <p>左边选一张地图，再选一条线路。</p>
                {view && (
                  <p className="dim">
                    地图 {view.mapId} 在 {view.packName}，{view.mapinfo?.newconfig ? '走新刷怪路径' : '走旧刷怪路径'}。
                  </p>
                )}
                {view && (
                  <ul className="levellist">
                    {view.levels.map((id) => (
                      <li key={id}>
                        <b>{id}</b> {levelName(id)}
                        <span className="dim small"> {levelDevName(id)}</span>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            ) : (
              <>
                <div className="crumb">
                  <b>
                    {view!.levels.map((id) => levelName(id)).filter(Boolean)[0] || `地图 ${view!.mapId}`} / {lineName}
                  </b>
                  <span className="dim small">
                    {view!.mapinfo?.newconfig ? '新路径（monsterspawn + roundmonsterconfig）' : '旧路径（monsterconf 点位）'}
                    {' · '}area {lineJson.area} · LineLoc {lineJson.LineLoc}
                  </span>
                  <span className="spacer" />
                  {dirty && (
                    <button
                      className="btn"
                      onClick={() => {
                        proj.revert(view!.packName, entry!.hash)
                        bump()
                      }}
                    >
                      撤销本线路改动
                    </button>
                  )}
                </div>
                <MapCanvas line={lineJson} title={`${view!.mapId}/${lineName}`} />
                <SpawnRuleEditor
                  line={lineJson}
                  onChange={(next) => {
                    proj.setLineJson(view!.packName, entry!.hash, next)
                    bump()
                  }}
                />
              </>
            )}
          </main>
        </div>
      )}
    </div>
  )
}
