# 改装指南

四件事：改刷怪、改通关条件、改掉落、以及两种封包的解包/回包。

深入原理见：`docs/spawn_mechanism.md`（刷怪与通关）、`docs/levelconf_mechanism.md`
（FLS0 与关卡资源定位）、`docs/fls_entry_name.md`（legacy FLS 的 entry 名算法）、
`docs/pycdc_fixes.md`（反编译器改了什么）。

**先记住东西在哪**，改错地方是最常见的浪费：

| 想改的东西 | 在哪 | 用哪套流程 |
|---|---|---|
| 刷什么怪、几只、在哪刷、通关条件 | `mdataN.fls` 里的 line json | 第三节 |
| 关卡走哪条线路、地图、周目过滤 | `data0.fls` 里的 `levelconf.txt` | 第三节 |
| 掉落表、概率、品质权重 | `data1.fls` 里的 Python 导表 | 第四节 |
| 怪物属性、AI、技能、公式 | 同上 | 第四节 |
| 周目/幕对应刷哪些怪种 | 同上（`cl_resmgr/roundmonsterconfig.py`） | 第四节 |

> 只有**逻辑层进程**（`import C_logic` 成功的那个）读这些配置。单机/做主机时是本机，
> 联机时是主机方说了算——客户端改了对刷怪无效。

---

## 一、改刷怪

### 先确定这张地图走哪套路径

```bash
python3 -c "
import json; d=json.load(open('extracted/levelconf/1010101/mapinfo.json',encoding='utf-8-sig'))
print('newconfig =', d.get('newconfig'), '->', '新路径(区域)' if d.get('newconfig') else '旧路径(点位)')
"
```

144 张地图里 110 张新路径、28 张旧路径、6 张没这个键（当旧的）。

### 旧路径：`monsterconf` 预置点位

`SpawnRule` 里 `type="Monster"` / `func=2`：

```jsonc
{"type":"Monster","func":2,"param":[1, {"3901":1}, {"1":10}, 0, 0]}
//                                   │   └ PrefabID→权重  │  └ 本批编号
//                                   │        └ 数量→权重 └ 延迟(秒)
//                                   └ GroupID
```

- **换怪种**：改 `dPrefab` 的 key，指向 `monsterconf` 里别的 `PrefabID`
- **改数量**：改 `dAmount`，`{"3":100}` 就是固定 3 只，`{"2":50,"4":50}` 就是 2 或 4 各半
- **改具体是什么怪**：改 `monsterconf[].MonsterSID`
- **改位置**：改 `monsterconf[].Pos` / `Facing`

**数量硬上限 = 符合 `GroupID`+`PrefabID` 的 `monsterconf` 条目数**
（`iMaxCnt = min(len(点位), iAmount)`）。想多刷必须**加 monsterconf 条目**，
光调 `dAmount` 没用。加的时候 `MonsterID` 在本 line 内要唯一。

### 新路径：区域 + 周目怪表

`SpawnRule` 里 `type="AreaMonster"` / `func=12`，param 同形，但第 2 个字段是
**区域→权重**：

```jsonc
{"type":"AreaMonster","func":12,"param":[1, {"1":100}, [[3,100]], 0, -1]}
//                                        │   └ 区域号→权重  │      └ 额外怪数上限(-1 不限)
//                                        │        └ [[数量,权重],...]
//                                        └ GroupID
```

**怪种不在 json 里**。json 只决定「在哪个区域、刷几只、什么 AI」；具体刷什么由
`cl_resmgr/roundmonsterconfig.py` 按 `周目 / 幕 / 分类` 给：

```python
g_RoundMonsterConfig[周目][幕][分类]['Normal'|'Elite'] = {baseSID: power}
```

`monsterspawn[区域].AssignSID = {"11": [2021]}` 是**从那张表里挑**的白名单，
`Weight` 是分类权重，`CustomAI[baseSID].MonsterSID` 可以覆盖成具体 SID。

- **只想在某关加怪**：改 `monsterspawn[].SpawnPos` 加坐标 + 改 `dAmount`
- **想换怪种**：改 `AssignSID`（必须是 `roundmonsterconfig` 里已有的 baseSID），
  或用 `CustomAI[baseSID].MonsterSID` 定死
- **想加全新怪种**：得同时改 data1 的 `roundmonsterconfig.py`（第四节）

坐标是**取走不放回**的，`SpawnPos` 不够会报「刷怪区域%d过小」并截断。

### 改通关条件

`linegoal`：

```jsonc
{"Cond": {"rule": 3, "param": [[1, 2]]},          // 杀光 group 1 和 2
 "Action": [{"func":10,"type":"Build","param":[32003,0]}]}   // 拆掉封锁门
```

1645 条 line 的实际分布：`rule=3 KILLGROUP` 1306 条、**空 `{}` 或缺失 333 条（进线路
立即通关）**、`rule=0 INIT` 54、`rule=1 SCENEEVT` 25、`rule=5 KILLMONSTER` 只有 9。

- `rule=3` 的 `param` 是 `[[组ID列表]]`，**列表里每个组都清空**才算，判定是
  `Wait`（抽好没建出来的）和 `Live`（活着的）都为空
- `rule=5` 的 `param` 是 `[组, prefab, 数量]`，按**累计击杀次数**判定
- 想「必须杀光才能过」→ 用 `rule=3` 把所有 group 列进去
- 想「秒过」→ 把 `Cond` 设成 `{}`

`Action` 里 `func=3 "Goal"` 和 `func=9 "GoalPos"` 在出货的 pyc 里**是空函数**
（对着字节码确认过），写不写都一样。真正有用的是 `func=10` 拆建筑、`func=1` 开门、
`func=6` 清场（把场上剩余怪物全打死）。

### 换线路（不用碰 mdata）

`data0` 的 `levelconf.txt`：

```jsonc
"1100001": {"map": 2000101,
            "arealine": {"1": {"1_0000001": 100, "1_0000002": 0}, "99": {}},
            "topology": [[1]], "roundfilter": {}}
```

`arealine` 是 `区域 → {line名: 权重}`。1318 个非空区域里 **492 个有多个候选**，
另有 **565 个候选权重被配成 0**（配好了但抽不到）——把 0 改成非 0 就启用了一条现成线路。
这是唯一不碰 mdata 就能改刷怪和通关条件的办法。

`roundfilter` 控制这关在哪些周目/人数下出现；`topology[0]` 决定 room 划分。

---

## 二、改掉落

掉落全在 `data1` 的 Python 导表里，两层：

### 第一层：谁掉、掉几次、多大概率

`cl_wardata/w30XX/monster.py` 里每个怪物类的 `m_Reward`：

```python
class CMonsterData1020(baseconfig.CMonsterData):
    m_SID = 1020
    m_Reward = {
        1: { 202: (10000, 2) },     # 周目1：抽 MiniGame 202，万分比 10000，抽 2 次
        2: { 202: (10000, 2) } }    # 周目2
```

判定逻辑（`cl_minigame.GetMiniGameTimes`）：

```python
iRatio = cl_formula.GetFormulaResult(oOwner, iRatio, {})   # 支持写公式
# 两条消息让别的系统（幸运词条之类）改 Ratio / OriTimes / OverflowTimes
for _ in range(iOriTimes):
    if oGame.Random(10000) < iRatio:
        iTimes += 1
```

所以 **`iRatio` 是万分比**（10000 = 必掉），**`iOriTimes` 是抽几次**，每次独立判定。

- 想让某怪必掉 → `(10000, 1)`
- 想翻倍 → `iOriTimes` 改 2
- 想按周目区分 → 每个周目 key 单独配
- `w30XX` 的 XX 是战场编号，主模式是 `w3001`，配套管理器是 `cl_wardata/wm3001.py`

### 第二层：掉什么、什么品质

`cl_wardata/w30XX/minigame.py` 里的 `CMiniGameData<SID>`：

```python
class CMiniGameData101(CDropCashGameData):     # 金币
    m_SID = 101
    m_TypeBase = { WARRIOR_NORMAL: 3, WARRIOR_BOSS: 10,
                   NWARRIOR_NPC_LOCKEDBOX: 40, ... }   # 按怪物类型给基数

class CMiniGameData5xx(CDropRelicGameData):    # 遗物
    m_ChooseWeight  = { 1301: 10, 1011: 30, 1111: 15, ... }   # 物品SID → 权重
    m_QualityWeight = { 1: 55, 2: 30, 3: 12, 4: 3 }           # 品质 → 权重
    m_FilterList    = []
```

按基类分门别类（都在 `cl_minigame/` 下）：`mg_cash` 金币、`mg_bullet` 子弹、
`mg_equip` 武器、`mg_relic` 遗物、`mg_talent` 天赋、`mg_key` 钥匙、`mg_dice` 骰子、
`mg_wand` 法杖、`mg_gscash`、`mg_keyitem`、`mg_dogmedal`、`mg_goldencup`。

- **改掉落比例** → `m_ChooseWeight`（相对权重，不用凑成 100）
- **改品质分布** → `m_QualityWeight`
- **改金币/子弹数量** → `m_TypeBase`，值可以是数字也可以是 lambda 公式
  （如 `Func16(a=10, b=100)`）

### 掉落位置

- 普通怪掉在自己脚下
- **BOSS 掉在 `mapinfo.bossrewardpos`**（`GetSceneConfigPos('bossreward', 1, False)`，
  **取了不消耗**，每次随机挑一个；没配就 `WarrewardLog.Alert` 然后掉在某个活着的英雄脚下）
- 怪身上有 `FixDropPos` 就优先用它（`CheckDropInfo` 是个 OBB 范围校验）
- 奖励 NPC 用 `mapinfo.rewardpos`，那条路径**是消耗的**，用一个少一个

去重键 `'MonsterReward%d' % AID` 存在**被杀的那只怪身上**，所以同一关里刷两只同种 boss
会各掉各的。

---

## 三、data0 / mdataN：解包 → 改关卡 → 回包

### 解包

```bash
# data0（只有 levelconf.txt + residx.txt 两条）
python3 tools/fls_unpacker_improved.py fls/data0.fls -o extracted/extracted_data0

# 所有地图的关卡 json，还原成真实文件名
python3 tools/unpack_levelconf.py
# -> extracted/levelconf/<mapid>/mapinfo.json / levelinfo.json / <line名>.json
#    + manifest.csv（每个文件在哪个 mdata 包、包内 hash、被哪些关卡的哪个 area 引用）
```

不关心名字、只想原样进出，用通用模式（往返逐字节一致）：

```bash
python3 tools/fls0_repack.py dump fls/mdata225.fls --out work/mdata225
# -> 0x<HASH>.json（文本，已解密）/ 0x<HASH>.bin（二进制，原样）
```

### 查这张地图在哪个包

```bash
grep '^1010101,' extracted/levelconf/manifest.csv | head -1
# 或直接看 residx: "1010101/json" -> "mdata1"
```

### 回包

```bash
# A. 按真实名字（unpack_levelconf.py 的产物）
python3 tools/fls0_repack.py pack fls/mdata1.fls \
    --src extracted/levelconf/1010101 --out out/mdata1.fls

# B. 按 hash（dump 的产物）
python3 tools/fls0_repack.py pack fls/mdata225.fls \
    --src work/mdata225 --out out/mdata225.fls

# C. 单个文件
python3 tools/fls0_repack.py pack fls/mdata1.fls \
    --set 1_0203001.txt=my_line.json --out out/mdata1.fls
```

工具自动按扩展名决定加不加 XOR（`.json`/`.txt` 加，navmesh/pxsc/hidepos/flynav 这类
引擎直读的二进制不加），TOC 重新按 hash 升序并重算加密字段。`--allow-new` 允许新增条目。

### 改 data0

```bash
python3 tools/fls0_repack.py pack fls/data0.fls --out out/data0.fls \
    --set levelconf.txt=my_levelconf.json --set residx.txt=my_residx.json
```

### 推荐姿势：新包 + residx 重定向（不动原包）

DLL 里没有 `mdata` 硬编码，包名纯粹来自 residx 数据，解析就是 `<包名> + ".fls"`
（`0x18020F120`）。所以：

```bash
# 1) 从原包复制一份改完，存成新名字
python3 tools/fls0_repack.py pack fls/mdata1.fls \
    --src extracted/levelconf/1010101 --out out/mymod.fls

# 2) 改 residx 把这张地图指过去： "1010101/json": "mdata1" -> "mymod"
python3 tools/fls0_repack.py pack fls/data0.fls \
    --set residx.txt=my_residx.json --out out/data0.fls

# 3) mymod.fls 放进 fls/
```

回滚只要换回 data0。两个注意点：重定向是**整组**的（这张地图的 mapinfo/levelinfo/所有
line 都得在新包里齐全，缺一个就 `resourcefail`）；二进制资源是**独立条目**
（`<mapid>/pxsc` 等仍指向原包，要一起搬得逐条改）。

### 自检

```bash
python3 tools/fls0_repack.py verify fls/data0.fls fls/mdata*.fls
# -> 逐字节一致 289，不一致 0
```

---

## 四、data1：解包 → 改 Python → 回包

data1（以及 data2/data3）是 legacy FLS，里面是**魔改 opcode 的 pyc**，链路长一些。

### 解包 → 反编译

```bash
# 1) 解包（entry 名是 hash，输出按序号命名）
python3 tools/fls_unpacker_improved.py fls/data1.fls -o extracted/extracted_data1

# 2) 还原乱序 opcode（需要标准 Python 3.6）
python3.6 tools/gunfire_pyc_convert.py convert-dir \
    --in-dir extracted/extracted_data1 --out-dir converted/converted_data1 \
    --map-json tools/opcode_map.json --real-names

# 3) 反编译（相对路径调用，头部的 # Path 才是相对的）
cmake --build pycdc/build -j8
python3 tools/pycdc_roundtrip_check.py --in-dir converted/converted_data1 --verify
```

`decompiled_data1_full/` 就是产出。改这里的 `.py`。

### 回包

```bash
# 单文件
python3 tools/fls_repack_v1.py --fls fls/data1.fls \
    --src decompiled_data1_full/clientlogic/cl_wardata/w3001/minigame.py \
    --source-root decompiled_data1_full --out-fls out/data1.fls

# 整棵树
python3 tools/fls_repack_v1.py --fls fls/data1.fls \
    --src decompiled_data1_full --source-root decompiled_data1_full \
    --out-fls out/data1.fls --manifest-out out/data1_manifest.json --keep-going
```

流程是：用 `tools/m1logic_python3.6_macos` 把 `.py` 编成魔改 pyc → 按 pyc 里的
`co_filename` 匹配原包条目 → 替换 payload、重算 CRC/大小/偏移 → 重建中央目录。
原样重建是**逐字节一致**的（data1/2/3 都验过）。

### 新增模块

包内 entry 名是 `"%llx%llx" % (H(prefix_key), H(path_key))`，不是路径。工具会先从
已有条目**反推出每个目录用的是哪套约定**（data1：23915 条 `strip=1 prefix=''` +
26 条 `strip=2 prefix='clinterface/'`，全部 25533 条零误差），再给新文件套用同目录的约定：

```bash
mkdir -p work/clientlogic/cl_mymod
cat > work/clientlogic/cl_mymod/hello.py <<'PY'
MY_FLAG = 12345
def Hello(x):
    return x * 2
PY

python3 tools/fls_repack_v1.py --fls fls/data1.fls --src work \
    --source-root work --out-fls out/data1.fls --allow-add
# [add] clientlogic/cl_mymod/hello.pyc -> entry 31983958ffffffffe1ea417cd6fa64a1 (strip=1 prefix='')
```

之后 `import cl_mymod.hello` 就能加载。算名字可以单独查：

```bash
python3 tools/fls_entry_name.py name cl_mymod/hello.pyc
python3 tools/fls_entry_name.py selftest
```

### 改完必须跑的检查

```bash
python3 tools/pycdc_roundtrip_check.py --in-dir converted/converted_data1
```

三个数字：`decompile warnings` 应当是已知的 5；`bytecode diff` / `source instability`
不该比基线（892 / 344）更差。

### data1 的坑

- **有 5 个文件反编译不可靠**，会被上面的检查列出来（`ac_pfative.py`、`parallel.py`、
  `comenhance.py`、`customaction.py`、`weaponanalyse.py`），里面有 `None.<attr>` 这种
  运行必崩的占位。改这些模块前先对照 `pycdas` 输出手工修正。
- `~x` 这类一元运算曾经因为 recompiler 的 opcode 映射错误编出错的字节码，已修
  （`docs/pycdc_fixes.md` 第五节），确保用的是仓库里当前的 `tools/m1logic_python3.6_macos`。
- 反编译产物里 `# Path:` / `# RelativePath:` 头部是回包定位用的，别删。

---

## 五、典型任务速查

| 任务 | 改哪 | 命令 |
|---|---|---|
| 某关多刷 3 只怪 | line json 的 `SpawnRule` param[2]（旧路径还要加 `monsterconf` 点位） | `fls0_repack.py pack --src` |
| 换一关的刷怪线路 | `levelconf.arealine` 权重 | `fls0_repack.py pack --set levelconf.txt=` |
| 必须杀光才能过关 | line json 的 `linegoal.Cond` 改 `rule=3` 列全 group | `fls0_repack.py pack --src` |
| 某怪必掉某物 | `w30XX/monster.py` 的 `m_Reward` 改 `(10000, N)` | `fls_repack_v1.py` |
| 提高传说品质率 | `w30XX/minigame.py` 的 `m_QualityWeight` | `fls_repack_v1.py` |
| 加一件新遗物进掉落池 | `w30XX/minigame.py` 的 `m_ChooseWeight` | `fls_repack_v1.py` |
| 某周目加新怪种 | `cl_resmgr/roundmonsterconfig.py` | `fls_repack_v1.py` |
| 加一个全新 Python 模块 | 新建 `.py` | `fls_repack_v1.py --allow-add` |

改完记得：FLS0 那边 `verify` 自检，data1 那边跑 `pycdc_roundtrip_check.py`，
输出统一放 `out/`，别覆盖 `fls/` 里的原包。
