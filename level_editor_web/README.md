# Gunfire 关卡编辑器（web）

浏览 / 预览 / 修改关卡的刷怪配置，改完直接导出可用的 `mdataN.fls`。
**全部在浏览器里跑，文件不上传任何服务器。**

```bash
npm install
npm run dev        # http://localhost:5183
npm test           # 解析器对拍（改了 src/lib/*.ts 必跑）
npm run build
```

## 怎么用

**最省事的走法**：点「选整个 game 目录」，直接选
`Gunfire Reborn/Gunfire Reborn_Data/StreamingAssets/game/`，292 个包一次登记完。

也可以「选文件」逐个加，或者把文件/文件夹直接拖到窗口里。三种方式都能反复用，
加过的包不会被覆盖。

1. `data0.fls` 是索引（`levelconf` 549 关 → 地图 → 线路名，`residx` 地图 → 在哪个 mdata 包），
   一进来就解析。没有它就不知道去哪个包找数据，也还原不出 entry 名字。
2. 其余 `mdataN.fls` **只登记文件句柄不读内容** —— 几百 MB 一次读进内存不现实，
   点到哪张图才解哪个包（会短暂显示「解析 mdataN.fls…」）。
3. 选地图 → 选线路 → 上面看俯视图，下面改刷怪规则。侧边栏灰掉的是还没给的包。
4. 右上「导出 mdataN.fls」下回原包位置。

## 界面上有什么

**侧边栏** —— 地图按中文关卡名列出（`大漠遗址 / 1120404 · mdata127`），
搜索框支持地图号 / 关卡号 / 关卡名 / 策划内部名，搜「守护」「陆吾」都能定位。

**俯视图** —— 没有从游戏里抠贴图，是拿 line json 里的坐标直接画的（x 横 z 纵，y 在悬浮提示里）。
建筑和 NPC 会显示中文名（悬浮看「守卫目标」「二幕通关传送门」这种）。
图层可以单独开关：刷怪区域多边形、刷怪点、精英点、展示点、玩家出生、复活点、传送点、
通关目标、建筑、场景物件、NPC、路径。滚轮缩放，拖拽平移，悬浮看坐标和该点的 AssignSID / CustomAI。

**刷怪规则** —— `Cond.rule` / `Action.func` 翻译成常量名 + 中文说明，刷怪类高亮，
param 各位标了含义，多条件 `[左, 逻辑, 右]` 递归展开。

关键是**每条 Action 下面有一段「解读」**，把 param 里的数字翻成人话（形状是从
`extracted/levelconf` 的真实数据采样确认的）：

| func | 解读出什么 |
|---|---|
| 2 / 8 | `prefab 2001(权重100) → 20011 魔化 独角金龟` —— PrefabID 去本线路 `monsterconf` 里反查 |
| 12 / 17 / 24 | `区域1(权重10) → FOOT: 20211 大漠土狼` —— 区域 Index 去 `monsterspawn` 里查 AssignSID / CustomAI |
| 11 | `1013 守护封印 —— 阻止怪物破坏封印` |
| 4 | NPC SID → 中文名 |

规则页顶部还会汇总本线路用到的房间挑战。

**刷怪区域（新路径）** —— 每个 `monsterspawn` 区域的 `AssignSID`（分类 → BaseSID）和
`CustomAI`（BaseSID → MonsterSID）可编辑，旁边显示怪物中文名和 `GetBaseMonsterMap` 的解析结果。

**预置怪（旧路径）** —— `monsterconf` 表格，直接改 `MonsterSID`。
`GroupID` / `PrefabID` / `MonsterID` 不动，通关判定按 group/prefab 计数，所以换怪不会破坏 linegoal。

两个页签顶部都有可展开的**字段说明**，讲清每一列是什么、能不能动。三个容易混的概念：

- **预置点位**（monsterconf 一条）= 地图上一个写死的刷怪位，跟等级、变体都无关
- **Grade** 才是等级：没配就取当前幕数，再加 `GetMonsterBaseGrade(关卡)`，按 `g_MonsterAttr`
  缩放 HPMax / Att / MoveSpeed 等一串属性
- **「魔化」只是名字前缀**（581 个怪里 108 个带），不是等级也不是品级。同一 DataSID 下
  `20011/20012/20013/20014` 全叫「魔化 独角金龟」，是 AI/属性预设不同的同名变体

**全线路换怪** —— 右上角填一个 MonsterSID，把当前线路的新旧两条路径一次性收敛成同一只怪。

> 注意新路径还有第三处：没有 `AssignSID` 的区域，怪种由
> `cl_resmgr/roundmonsterconfig.py` 的 `[周目][幕][分类]` 随机决定，那是 data1 里的
> Python 表，**不在这个编辑器的管辖范围**。要整幕统一换怪，那张表也得一起改。

## 元数据从哪来

`src/data/*.json` 全部由 `tools/gen_editor_meta.py` 从反编译源码里抽取，不是手写的：

| 文件 | 来源 |
|---|---|
| `rules.json` | `leveltrigger.g_RuleClass` + `cs_other.TRIGGER_*` |
| `funcs.json` | `linespawnaction.g_SpawnFunc` / `levelspawnaction.g_SpawnFunc`（按作用域分开，号会撞） |
| `classify.json` | `cs_fight.MONSTER_CLASSIFY_*` |
| `basemonster.json` | `cl_wardata/w3001.m_BaseMonsterMap` |
| `roundmonster.json` | `cl_resmgr/roundmonsterconfig.g_RoundMonsterConfig` |
| `monsters.json` | GuGuMod 的 `Dumps/怪物.json`（SID → 中文名） |
| `levels.json` | `Dumps/LevelInfoData.json`（关卡 ID → 正式名 + 策划内部名） |
| `levelchoose.json` | `Dumps/LevelChoose.json`（战场 → 层 → 候选关卡池 / Boss 关） |
| `builds.json` | `Dumps/Build.json`（**按 line json 的 `SID` 索引**，不是 `Prefab`） |
| `npcs.json` | `Dumps/FightNpc.json`（同上，`scenenpc[].SID`） |
| `challenges.json` | `Dumps/RoomChallenge.json`（挑战 ID → 名字 + 描述） |
| `rewards.json` | `Dumps/Reward.json` |
| `extralines.json` | `tools/levelconf_extra_lines.txt`（levelconf 没引用的孤儿 line） |

游戏内的 dump 方法在 `tools/gugumod_dumps/DumpLevelTables.cs`。

游戏更新后重新生成：`npm run meta`。

## 实现要点

`src/lib/` 三个文件是从 Python 工具逐行移植的，`npm test` 会拿真实 `fls/data0.fls`、
`fls/mdata1.fls` 和 Python 侧产物对拍：

- `namehash.ts` ← `tools/namehash_pure.py`，32×32→64 位乘法用 BigInt
- `fls0.ts` ← `tools/fls0_repack.py`，含 TOC 加解密和内容 XOR；**原样重建逐字节一致**
- `project.ts` —— 名字还原、地图/线路组装、改动记录、导出

已验证：data0 / mdata1 往返逐字节一致；改一条 line 导出后重新解析读得回来；
浏览器导出的包用 `tools/fls0_repack.py` 能正常 list / dump。

## 没做的

- 不解 Unity 资源，所以没有怪物立绘和官方小地图（`StreamingAssets/assetbundles` 是 3462 个
  `dataNNN` 包，浏览器里解贴图不现实）。怪物只显示 SID + 中文名。
- `lineob`（场景物件）不在 `Build.json` 里，仍只显示 Prefab 号。
- `ChallengePos.json`（挑战点坐标）486 条里只有 10 条非空，而且是按关卡 ID 索引、
  不是按线路，暂时没画到画布上。
- 只处理 FLS0（`data0` / `mdataN`）。`data1`~`data3` 是另一种格式（改魔改 ZIP 的 legacy FLS），
  用 `tools/fls_repack_v1.py`。
- 不改 `roundmonsterconfig.py` —— 那在 data1 里，属于 Python 回编译流程。
