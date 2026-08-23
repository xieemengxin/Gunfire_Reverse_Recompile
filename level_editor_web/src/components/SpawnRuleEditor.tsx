import { useMemo, useState } from 'react'
import {
  allMonsters,
  baseToMonsters,
  challengeInfo,
  classifyName,
  decodeParam,
  funcLabel,
  funcNote,
  funcParamNames,
  isMonsterFunc,
  monsterLabel,
  ruleLabel,
  ruleNote,
} from '../lib/spawn'

interface Props {
  line: any
  onChange: (next: any) => void
}

type Tab = 'rules' | 'areas' | 'conf' | 'goal' | 'raw'

const clone = (o: any) => JSON.parse(JSON.stringify(o))

function CondView({ cond }: { cond: any }) {
  if (!cond) return <span className="dim">—</span>
  // 多条件： [左, 逻辑, 右]
  if (Array.isArray(cond)) {
    return (
      <span>
        (<CondView cond={cond[0]} /> <b className="logic">{String(cond[1])}</b> <CondView cond={cond[2]} />)
      </span>
    )
  }
  const rule = cond.rule
  return (
    <span title={ruleNote(rule)}>
      <b>{ruleLabel(rule)}</b>
      <code className="mono"> {JSON.stringify(cond.param ?? [])}</code>
    </span>
  )
}

/** 把 param 里的数字翻成人话，翻不出来就不占地方 */
function Decoded({ func, param, line }: { func: number; param: any; line: any }) {
  const rows = decodeParam(func, param, line)
  if (!rows.length) return null
  return (
    <div className="decoded">
      {rows.map(([k, v], i) => (
        <div key={i}>
          <span className="dk">{k}</span>
          <span className="dv">{v}</span>
        </div>
      ))}
    </div>
  )
}

export function SpawnRuleEditor({ line, onChange }: Props) {
  const [tab, setTab] = useState<Tab>('rules')
  const [bulkSid, setBulkSid] = useState('')
  const monsters = useMemo(() => allMonsters(), [])

  const rules: any[] = Array.isArray(line?.SpawnRule) ? line.SpawnRule : []
  // 本线路 func 11 引用到的房间挑战，顶部汇总一下
  const usedChallenges = useMemo(() => {
    const seen = new Map<string, { name: string; detail: string }>()
    for (const r of rules) {
      for (const a of r?.Action ?? []) {
        if (String(a?.func) !== '11') continue
        const id = String(a?.param?.[0])
        const c = challengeInfo(id)
        if (c) seen.set(id, c)
      }
    }
    return [...seen.entries()]
  }, [rules])
  const areas: any[] = Array.isArray(line?.monsterspawn) ? line.monsterspawn : []
  const confs: any[] = Array.isArray(line?.monsterconf) ? line.monsterconf : []

  function patch(fn: (draft: any) => void) {
    const d = clone(line)
    fn(d)
    onChange(d)
  }

  /** 把整条线路的怪全换成一个 SID（新路径 CustomAI + 旧路径 monsterconf） */
  function bulkReplace() {
    const sid = Number(bulkSid)
    if (!Number.isFinite(sid) || sid <= 0) return
    const base = monsters.find((m) => m.sid === sid)?.base ?? sid
    patch((d) => {
      for (const c of d.monsterconf ?? []) c.MonsterSID = sid
      for (const a of d.monsterspawn ?? []) {
        const tmpl =
          Object.values(a.CustomAI ?? {})[0] ??
          Object.values(a.DefaultAI ?? {})[0] ??
          { DefCnt: 1 }
        const next = clone(tmpl)
        next.MonsterSID = sid
        if (!next.DefCnt) next.DefCnt = 1
        if (a.AssignSID && Object.keys(a.AssignSID).length) {
          a.AssignSID = Object.fromEntries(Object.keys(a.AssignSID).map((c) => [c, [base]]))
        }
        a.CustomAI = { [String(base)]: next }
      }
    })
  }

  return (
    <div className="editor">
      <div className="tabs">
        {(
          [
            ['rules', `刷怪规则 ${rules.length}`],
            ['areas', `刷怪区域（新） ${areas.length}`],
            ['conf', `预置怪（旧） ${confs.length}`],
            ['goal', '通关目标'],
            ['raw', '原始 JSON'],
          ] as [Tab, string][]
        ).map(([k, label]) => (
          <button key={k} className={'tab' + (tab === k ? ' on' : '')} onClick={() => setTab(k)}>
            {label}
          </button>
        ))}
        <span className="spacer" />
        <span className="bulk">
          全线路换怪
          <input
            list="monster-list"
            placeholder="MonsterSID"
            value={bulkSid}
            onChange={(e) => setBulkSid(e.target.value)}
          />
          <button onClick={bulkReplace} disabled={!bulkSid}>
            应用
          </button>
        </span>
        <datalist id="monster-list">
          {monsters.map((m) => (
            <option key={m.sid} value={m.sid}>
              {m.name}
            </option>
          ))}
        </datalist>
      </div>

      {tab === 'rules' && (
        <div className="scroll">
          <details className="fieldhelp">
            <summary>刷怪规则是怎么跑的？（重要：随机在「进线路」那一刻就抽完了）</summary>
            <div className="helpbody">
              <p>
                常见的误解是「走到某处 → 触发时才从权重表里抽怪」。
                <b>实际相反：进线路那一刻就全抽定了，Cond 只是个开关。</b>
              </p>
              <pre className="mono flow">{`LineInit（进线路，一次性）
  遍历所有 SpawnRule 的 Action，刷怪类就调 AddSpawnInfo
  → 按 dPrefab / dAmount 的权重，把「刷哪些怪、几只、占哪些点位」
    全部抽定，塞进 Wait 池

LineStart
  把每条 SpawnRule 的 Cond 注册进 LevelTrigger

Cond 满足 → DownSpawn → StartSpawn → CreateMonsters
  只是把 Wait 池里那批已经定好的放出来`}</pre>
              <p>
                硬证据：<code>StartSpawn</code> 解包 param 时把 <code>dPrefab</code> 和{' '}
                <code>dAmount</code> 直接丢掉了（<code>(iGroup, _, _, iDelay, iSpawnIdx)</code>），
                触发时根本不看权重。
              </p>
              <p>所以：</p>
              <ul>
                <li>同一次进图反复触发<b>不会重抽</b>；重进线路才重抽</li>
                <li>改权重影响的是 LineInit 那一次抽取，不是触发瞬间</li>
                <li>Cond 只决定「什么时候放 / 放不放」，<b>不决定放什么</b></li>
              </ul>
              <p>
                <b>两条路径的 Wait 池机制不一样</b>，这直接决定 <code>iSpawnIdx</code>（param 最后一位）有没有用：
              </p>
              <table className="grid help">
                <tbody>
                  <tr>
                    <td>旧路径</td>
                    <td>
                      <code>Wait[iSpawnIdx] = 这批</code> —— 拿 param[4] 当键，
                      <b>同一 group 下 iSpawnIdx 重复会互相覆盖</b>，前面那批直接丢。
                      触发时也用 param[4] 定位。
                    </td>
                  </tr>
                  <tr>
                    <td>新路径</td>
                    <td>
                      <code>Wait[自增序号] = 这批</code> —— <b>完全忽略 param[4]</b>，
                      按登记顺序排成 FIFO；每次触发取 <code>CurWait</code> 指针那一批，然后指针 +1。
                    </td>
                  </tr>
                </tbody>
              </table>
              <p className="dim">
                实测印证：旧路径 132 条线路里 iSpawnIdx 重复的<b>一条都没有</b>（重复会丢批次，配表时不敢重）；
                新路径 1191 条里 1014 条都有重复，因为那个字段压根没用。
                <b>所以在旧路径上新增刷怪批次，务必给一个没被占用的 iSpawnIdx。</b>
              </p>
              <p>
                另外 Cond 也不只是「走到某处」——只有 rule 1 是位置触发：
              </p>
              <ul className="condlist">
                <li><code>0 INIT</code> 进线路立即</li>
                <li><code>1 SCENEEVT</code> 进入 / 离开某个场景事件区 ← 位置触发</li>
                <li><code>5 KILLMONSTER</code> 杀够 N 只</li>
                <li><code>3 KILLGROUP</code> 整组清空</li>
                <li><code>18 GROUPREST</code> 组内剩余数低于阈值</li>
                <li><code>20 BUILDINTERACT</code> 建筑交互</li>
              </ul>
            </div>
          </details>
          {usedChallenges.length > 0 && (
            <div className="chalbar">
              本线路房间挑战：
              {usedChallenges.map(([id, c]) => (
                <span key={id} className="chal" title={c.detail}>
                  <b>{c.name}</b> <i className="dim">{id}</i>
                </span>
              ))}
            </div>
          )}
          {rules.length === 0 && <p className="dim pad">这条线路没有 SpawnRule。</p>}
          {rules.map((r, ri) => (
            <div className="rule" key={ri}>
              <div className="rule-head">
                <span className="idx">#{ri}</span>
                <span className="cond">
                  条件 <CondView cond={r.Cond} />
                </span>
              </div>
              {(r.Action ?? []).map((a: any, ai: number) => {
                const names = funcParamNames(a.func)
                return (
                  <div className={'action' + (isMonsterFunc(a.func) ? ' monster' : '')} key={ai}>
                    <div className="action-head">
                      <span className="type">{a.type}</span>
                      <b title={funcNote(a.func)}>{funcLabel(a.func)}</b>
                      <span className="dim">{funcNote(a.func)}</span>
                    </div>
                    {names.length > 0 && (
                      <div className="paramnames mono dim">
                        {names.map((n, i) => (
                          <span key={i}>
                            [{i}] {n}
                          </span>
                        ))}
                      </div>
                    )}
                    <Decoded func={a.func} param={a.param} line={line} />
                    <textarea
                      className="mono"
                      rows={Math.min(6, JSON.stringify(a.param ?? []).length / 90 + 1)}
                      value={JSON.stringify(a.param ?? [])}
                      onChange={(e) => {
                        let v: any
                        try {
                          v = JSON.parse(e.target.value)
                        } catch {
                          return
                        }
                        patch((d) => {
                          d.SpawnRule[ri].Action[ai].param = v
                        })
                      }}
                    />
                  </div>
                )
              })}
            </div>
          ))}
        </div>
      )}

      {tab === 'areas' && (
        <div className="scroll">
          <details className="fieldhelp">
            <summary>新路径的怪是怎么定的？</summary>
            <div className="helpbody">
              <p>
                新路径不摆固定点位，而是划<b>刷怪区域</b>（画布上橙色多边形），
                区域里预生成一堆 <code>SpawnPos</code>，刷的时候从里面随机取。怪种分三步定：
              </p>
              <ol>
                <li>
                  <b>AssignSID</b> 指定了「分类 → BaseSID」→ 走这条，具体 SID 取
                  <code>CustomAI[BaseSID].MonsterSID</code>。
                  注意 BaseSID <b>必须同时存在于</b> <code>roundmonsterconfig[周目][幕][分类]</code>，
                  否则代码会 SendAlert 报错并<b>跳过这个区域</b>（一只都不刷）。
                </li>
                <li>
                  <b>没有 AssignSID</b> → 从 <code>roundmonsterconfig[周目][幕][分类]</code> 里按权重随机抽 BaseSID，
                  再 <code>GetBaseMonsterMap(BaseSID)[0]</code> 拿具体 SID。
                </li>
                <li>
                  数量：<code>fPower = max(1 / 该 BaseSID 的权重, 1)</code>，再随机取整；
                  <b>点位不够就按点位数截断</b>。
                </li>
              </ol>
              <p className="dim">
                所以在这一页把 MonsterSID 改成同一只，只覆盖第 1 种情况；
                第 2 种得改 data1 里的 <code>cl_resmgr/roundmonsterconfig.py</code>，那不在本编辑器管辖内。
              </p>
            </div>
          </details>
          {areas.length === 0 && <p className="dim pad">这条线路不走新路径（没有 monsterspawn）。</p>}
          {areas.map((a, i) => (
            <div className="area" key={i}>
              <div className="area-head">
                <span className="idx">区域 #{a.Index ?? i}</span>
                {a.IsElite ? <span className="badge elite">精英</span> : null}
                <span className="dim">
                  点位 {(a.SpawnPos ?? []).length} · 权重 {JSON.stringify(a.Weight ?? {})}
                </span>
              </div>
              <div className="kv">
                <label>AssignSID</label>
                <div>
                  {Object.entries((a.AssignSID ?? {}) as Record<string, number[]>).map(([cls, list]) => (
                    <div key={cls} className="assign">
                      <span className="cls">{classifyName(cls)}</span>
                      <input
                        className="mono"
                        value={list.join(',')}
                        onChange={(e) => {
                          const v = e.target.value
                            .split(',')
                            .map((s) => Number(s.trim()))
                            .filter((n) => Number.isFinite(n))
                          patch((d) => {
                            d.monsterspawn[i].AssignSID[cls] = v
                          })
                        }}
                      />
                      <span className="dim mono">
                        {list.map((b) => `${b}→${baseToMonsters(b).map(monsterLabel).join('/') || '?'}`).join('  ')}
                      </span>
                    </div>
                  ))}
                  {!a.AssignSID || Object.keys(a.AssignSID).length === 0 ? (
                    <span className="dim">未指定 —— 怪种由 roundmonsterconfig[周目][幕] 随机</span>
                  ) : null}
                </div>
              </div>
              <div className="kv">
                <label>CustomAI</label>
                <div>
                  {Object.entries((a.CustomAI ?? {}) as Record<string, any>).map(([base, ai]) => (
                    <div key={base} className="assign">
                      <span className="cls">Base {base}</span>
                      <input
                        className="mono"
                        list="monster-list"
                        value={ai?.MonsterSID ?? 0}
                        onChange={(e) => {
                          const v = Number(e.target.value)
                          patch((d) => {
                            d.monsterspawn[i].CustomAI[base].MonsterSID = Number.isFinite(v) ? v : 0
                          })
                        }}
                      />
                      <span className="dim">
                        {monsterLabel(ai?.MonsterSID ?? 0)} · DefCnt {ai?.DefCnt ?? 0}
                      </span>
                    </div>
                  ))}
                  {!a.CustomAI || Object.keys(a.CustomAI).length === 0 ? (
                    <span className="dim">空 —— SID 由 GetBaseMonsterMap(BaseSID)[0] 决定</span>
                  ) : null}
                </div>
              </div>
            </div>
          ))}
        </div>
      )}

      {tab === 'conf' && (
        <div className="scroll">
          <details className="fieldhelp">
            <summary>这些「预置点位」是干什么的？各列什么意思</summary>
            <div className="helpbody">
              <p>
                <b>一条 monsterconf = 地图上一个写死的刷怪位</b>，策划在编辑器里摆好的。
                画布上「预置怪（旧）」那些红点就是它们。它跟怪物的「魔化」「升级」都没关系。
              </p>
              <table className="grid help">
                <tbody>
                  <tr>
                    <td>Pos / Facing</td>
                    <td>坐标和朝向。怪就在这个点原地出生。</td>
                  </tr>
                  <tr>
                    <td>GroupID</td>
                    <td>
                      分组。<code>linegoal</code> 和 <code>Cond</code> 的击杀判定（rule 3 KILLGROUP、
                      rule 5 KILLMONSTER、rule 18 GROUPREST）都按组数数。<b>别乱改</b>，改了通关条件会错乱。
                    </td>
                  </tr>
                  <tr>
                    <td>PrefabID</td>
                    <td>
                      抽取桶的名字。<code>SpawnRule</code> 里 func 2 的 <code>dPrefab</code> 就是按它挑点位的：
                      同一个 PrefabID 下的所有点位算一个池子，抽中一次消耗一个点，抽完就退出。
                      <b>它不是怪物 ID</b>——全库 3322 条里 98.9% 恰好满足 <code>MonsterSID/10 == PrefabID</code>，
                      但有 1.1% 不成立（如 PrefabID 1019 → MonsterSID 2091），所以只能查表不能算。
                    </td>
                  </tr>
                  <tr>
                    <td>MonsterID</td>
                    <td>线路内唯一编号（代码里叫 MonsterNo），运行时用来定位这一只。</td>
                  </tr>
                  <tr>
                    <td>MonsterSID</td>
                    <td>
                      <b>真正刷什么怪，改这一列就行。</b>
                      改它不会影响通关判定（判定看 Group/Prefab）。
                    </td>
                  </tr>
                  <tr>
                    <td>Grade</td>
                    <td>
                      <b>怪物等级</b>，这才是「升级策略」。逻辑在 <code>linemonsterctrl</code>：
                      配了就用配的，没配就用<b>当前幕数</b>；然后再加上场景基准等级
                      <code>GetMonsterBaseGrade(关卡)</code>，最后 <code>max(1, …)</code>。
                      等级会按 <code>g_MonsterAttr</code> 缩放 HPMax / Att / MoveSpeed / AttSpeed / Toughness 等一整串属性。
                    </td>
                  </tr>
                </tbody>
              </table>
              <p className="dim">
                另外：怪物名字里的<b>「魔化」只是名字的一部分</b>（581 个怪里 108 个带这前缀，
                是章节妖气主题的叫法），不是等级也不是品级。同一个 DataSID 下
                <code>20011/20012/20013/20014</code> 全叫「魔化 独角金龟」，是 AI / 属性预设不同的同名变体。
              </p>
            </div>
          </details>
          {confs.length === 0 && <p className="dim pad">这条线路不走旧路径（没有 monsterconf）。</p>}
          {confs.length > 0 && (
            <table className="grid">
              <thead>
                <tr>
                  <th>#</th>
                  <th title="线路内唯一编号（MonsterNo）">MonsterID</th>
                  <th title="分组，通关判定按组计数，别乱改">Group</th>
                  <th title="抽取桶，func 2 的 dPrefab 按它挑点位；不是怪物 ID">Prefab</th>
                  <th title="真正刷什么怪，改这列">MonsterSID</th>
                  <th>怪物</th>
                  <th title="等级增量：没配就用当前幕数，再加场景基准等级">Grade</th>
                  <th title="固定坐标，怪在这里原地出生">Pos</th>
                </tr>
              </thead>
              <tbody>
                {confs.map((c, i) => (
                  <tr key={i}>
                    <td className="dim">{i}</td>
                    <td className="mono">{c.MonsterID}</td>
                    <td className="mono">{c.GroupID}</td>
                    <td className="mono">{c.PrefabID}</td>
                    <td>
                      <input
                        className="mono sid"
                        list="monster-list"
                        value={c.MonsterSID}
                        onChange={(e) => {
                          const v = Number(e.target.value)
                          patch((d) => {
                            d.monsterconf[i].MonsterSID = Number.isFinite(v) ? v : 0
                          })
                        }}
                      />
                    </td>
                    <td className="dim">{monsterLabel(c.MonsterSID)}</td>
                    <td className="mono">{c.Grade}</td>
                    <td className="mono dim">
                      {Array.isArray(c.Pos) ? c.Pos.map((n: number) => n.toFixed(1)).join(', ') : '—'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}

      {tab === 'goal' && (
        <div className="scroll pad">
          <h4>linegoal</h4>
          {line?.linegoal ? (
            <>
              <p>
                条件 <CondView cond={line.linegoal.Cond} />
              </p>
              {(line.linegoal.Action ?? []).map((a: any, i: number) => (
                <div className="action" key={i}>
                  <div className="action-head">
                    <span className="type">{a.type}</span>
                    <b>{funcLabel(a.func)}</b>
                    <span className="dim">{funcNote(a.func)}</span>
                  </div>
                  <code className="mono">{JSON.stringify(a.param ?? [])}</code>
                  <Decoded func={a.func} param={a.param} line={line} />
                </div>
              ))}
              <p className="dim">
                注意：func 3 (GoalOk) 和 func 9 (GoalPos) 在出货 pyc 里是空函数，配了不生效。
                真正开门的是关卡级的 LevelGoal。
              </p>
            </>
          ) : (
            <p className="dim">没有 linegoal。</p>
          )}
        </div>
      )}

      {tab === 'raw' && (
        <div className="scroll">
          <textarea
            className="mono raw"
            value={JSON.stringify(line, null, 1)}
            onChange={(e) => {
              try {
                onChange(JSON.parse(e.target.value))
              } catch {
                /* 输入中途不合法就先不提交 */
              }
            }}
          />
        </div>
      )}
    </div>
  )
}
