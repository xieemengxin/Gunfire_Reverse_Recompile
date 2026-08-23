# data0 / mdataN 与 levelconf 加载机制

关卡的刷怪、通关目标、出生点这些配置是 JSON，封在 `data0.fls`（索引）+ `mdataN.fls`
（内容）里，包内 entry 用文件名 hash 标识。这篇把整条链路还原出来：包格式怎么解、
hash 怎么算、游戏按什么顺序把哪些名字拼出来去查。

工具：`tools/unpack_levelconf.py`（还原成带真实文件名的 json）、
`tools/namehash_pure.py`（hash 算法）、`tools/fls_unpacker_improved.py`（FLS0 解包）。

> 注意：这套 hash 和 legacy FLS（data1~data3）包内 entry 名用的**不是同一个算法**。
> 那套见 `docs/fls_entry_name.md`（两个 64 位、不折叠大小写）；这套是单个 32 位、
> 先转大写。别混用。

---

## 一、FLS0 包格式（data0 / mdataN）

```
+0   4  魔数 "0SLF"（LE u32 = 0x464C5330）
+4   4  entry 数量 count
+8   4  TOC 偏移 toc
...     文件数据区
toc  16*count  TOC，每条 16 字节，且是加密的
```

TOC 每条 `<u32 file_hash><u32 enc_unk><u32 enc_size><u32 enc_offset>`，按下标 `i` 解：

```python
offset = enc_offset ^ (enc_size * i * 0xF718FE + 0x0D59D16C)
size   = enc_size   ^ (file_hash * enc_unk + 0x0DF25E)
```

数据本身再按 file_hash 派生的 key 做 32 位 XOR（尾部不足 4 字节按字节 XOR）：

```python
key = (file_hash + 9581739) ^ 0x937F4912
```

`data0.fls` 里只有 **2 条**；`mdataN.fls` 一张地图一到两个包。

---

## 二、文件名 hash

`tools/namehash_pure.py` 的 `name_hash(filename)`，逆向自 `m1logic4.dll`：

```
C_frscene.ReadFile(file, resource)
  -> sub_18020D350(file)   # 规范化：小写转大写、'\' -> '/'
  -> sub_18020F760(name)   # 核心 hash，返回 u32
```

返回值就是 FLS0 包里的 `file_hash`。已用 unicorn 跑原机器码对拍过
（`tools/fls_namehash.py` 是对拍基准）。

自检：

```
name_hash("levelconf.txt")  = 0xA4ECD129
name_hash("residx.txt")     = 0xF7EEE385
name_hash("mapinfo.txt")    = 0xA298F892
name_hash("levelinfo.txt")  = 0x65C60E29
name_hash("1_0203001.txt")  = 0x21DD1A03
```

前两个正好就是 `data0.fls` 里那两条 entry。

---

## 三、加载链路

代码在 `clientlogic/clinterface/cllib/lib_load.py` 和
`clientlogic/cl_wardata/levelconf/load.py`（本仓库 `decompiled_data1_full/` 下）。

### 1. `lib_load.SetResourcePath()` —— 建包表

```python
dResPackage = {'residx.txt': 'data0'}          # 先硬编码，才能读到 residx
C_logic.SetResourcePackage(dResPackage)
dResourceMap = LoadResource('', 'residx', 'json')
for k, v in dResourceMap.items():              # k 形如 "1010101/json"
    fileK = k.replace('/', '.')                #      -> "1010101.json"
    if 'json' in fileK:
        fileK = fileK.replace('json', 'txt')   #      -> "1010101.txt"
    dResPackage[fileK] = v                     #      -> "mdata1"
C_logic.SetResourcePackage(dResPackage)
```

### 2. `lib_load.LoadResource(sResource, sFile, sSuffix)` —— 拼真实文件名

```python
sRealFile = '%s.txt' % sFile   if sSuffix == 'json' else '%s.%s' % (sFile, sSuffix)
sLoadRes  = C_frscene.ReadFile(sRealFile, sResource)
```

逻辑层强制把 `json` 后缀换成 `txt`（`g_TestResourcePath` 为真时走外部目录，不换）。

### 3. `C_frscene.ReadFile(sRealFile, sResource)` —— 定位

```
包    = dResPackage["<sResource>.<sRealFile 的后缀>"]      # sResource 为空时 key 就是 sRealFile
条目  = 该 FLS0 包里 file_hash == name_hash(sRealFile.upper())
```

### 4. `levelconf/load.py` —— 什么时候读什么

```
Init()            -> LoadBaseResource()  读 levelconf.txt（sResource=''，在 data0）
GetLevelConfData(iLevel)
  -> LoadMapResource(iMap)    读 "<iMap>" 组下的 mapinfo.txt
  -> LoadLevelResource(iMap)  读 "<iMap>" 组下的 levelinfo.txt
  -> GetLineNamesByLevel(iLevel)   # 取 levelconf[iLevel]['arealine'] 各 area 的 key
  -> LoadLineResource(iMap, sLineName)  读 "<iMap>" 组下的 <sLineName>.txt
```

**所以一张地图的 json 包里，entry 名只可能是 `mapinfo` / `levelinfo` / 某个 line 名，
后缀统一 `.txt`。** line 名完全由 `levelconf` 的 `arealine` 驱动，是数据而不是约定。

---

## 四、资源清单

`residx` 共 607 条：144 张地图 × 4 类（`json` / `hidepos` / `pxsc` / `map3dnavmesh`）
+ 29 条 `flynav` + 2 条自指（`levelconf.json` / `residx.json` → `data0`）。

| sResource | sFile | sSuffix | 真实文件名 | 所在包 |
|---|---|---|---|---|
| `''` | `levelconf` | json | `levelconf.txt` | `data0` |
| `''` | `residx` | json | `residx.txt` | `data0` |
| `<mapid>` | `mapinfo` | json | `mapinfo.txt` | `residx["<mapid>/json"]` |
| `<mapid>` | `levelinfo` | json | `levelinfo.txt` | 同上 |
| `<mapid>` | `<line名>` | json | `<line名>.txt` | 同上 |
| `''`（引擎侧） | `<mapid>` | hidepos / pxsc / map3dnavmesh / flynav | `<mapid>.<后缀>` | `residx["<mapid>/<后缀>"]` |

非 json 那 461 条已全部验证：包内 hash 就是 `name_hash("<mapid>.<后缀>")`，无一例外。

---

## 五、line 名的形态

`<area>_<7 位数字>`，7 位再拆成 `<aa><bb><sss>`（2+2+3）。levelconf 引用到的有 840 个，
`area` 前缀 1..33。

包里实际存在 1934 条 json entry：

* **1812 条**直接命中 levelconf 引用的名字（line 跨地图复用，要用全局名字表匹配，
  按单张地图匹配会漏）
* **112 条**是 levelconf 里没有任何关卡引用的孤儿 line（多出来的关卡分支/废弃数据），
  名字靠 `name_hash` 暴力反推回来，存在 `tools/levelconf_extra_lines.txt`
* **1 条**没反推出来：`0x6158BEFF`（map 1110305 / mdata225）。内容是 line 结构
  （`area: 15`，带 `survivalData` / `thunderstormsafepos` / `phasechallengepos`），
  但 `15_<0000000..9999999>.txt` 全空间扫过没命中，命名规则应该不一样。它不被
  levelconf 引用，属于死数据，导出时落成 `_unknown_0x6158BEFF.json`。

反推方法：`area` 字段就是名字里的前缀，把前缀固定后穷举 7 位数字（10^7 一个前缀，
纯 Python 约 60 秒）即可。

---

## 六、配置结构

### `levelconf.txt` —— 549 关

```json
"1100001": {
  "map": 2000101,
  "arealine": { "1": { "1_0000001": 100, "1_0000002": 0 }, "99": {} },
  "topology": [[1]],
  "roundfilter": {}
}
```

* `map` —— 用哪张地图（决定去哪个 mdata 包找 json）
* `arealine` —— `area -> { line名: 权重 }`；**权重 0 表示不参与随机**，改这里就能换 line
* `topology` —— area 之间的连接关系
* `roundfilter` —— 轮次过滤（30 关没有这个字段）

### `<line>.txt` —— 一条线路的全部布点

```
LineLoc / Merge / area          线路位置、是否合并、所属 area
monsterconf                     怪物模板（AIConfig / 属性 / 掉落）
SpawnRule                       刷怪规则：[{Cond:{rule,param}, Action:[{type,func,param}]}]
monsterarea / monsterspawn      刷怪区域（多边形 vertices + center）与刷怪点
bornpos / relifepos             玩家出生点 / 复活点
linegoal                        通关目标：{Cond:{rule,param}, Action:[{type,func,param}]}
goalpos / posline / lineob      目标点 / 路径 / 场景物件
initbuild / dynabuild / dynaob  初始建筑 / 动态建筑 / 动态物件
scenenpc / scenesummon / staticevt
```

改刷怪就是改 `SpawnRule` + `monsterconf`；改通关条件改 `linegoal`。

### `levelinfo.txt` —— 同一张地图上各关卡的差异

```json
"1101005": { "Difficult": 1, "MonsterAttrAdj": [["HPMax", [204,1,5000,0], 0], ...],
             "SpawnRule": [], "TriEvt": {...}, "EnterEffect": 0 }
```

`GetLevelConfData` 会把 `levelconf[iLevel]` 合并进 `levelinfo[iLevel]`
（`CLevelJsonUnit.AddConfigData`），所以两边都能配。

### `mapinfo.txt`

`shoppos` / `rewardpos` / `hideob` 等地图级布点。

---

## 七、还原出来

```bash
python3 tools/fls_unpacker_improved.py fls/data0.fls -o extracted/extracted_data0
python3 tools/unpack_levelconf.py            # -> extracted/levelconf/<mapid>/<name>.json
python3 tools/unpack_levelconf.py --verify   # 只看命中率
python3 tools/unpack_levelconf.py --with-binary   # 连 navmesh/pxsc/hidepos 一起导出
```

当前结果：

```
levelconf: 549 关 / 144 张地图；line 名 952 个（其中补充 112 个）
json 条目 1934，按名字还原 1933，未解析 1
```

产物：

* `extracted/levelconf/<mapid>/mapinfo.json`、`levelinfo.json`、`<line名>.json`
* `manifest.json` / `manifest.csv` —— 每个文件在哪个 mdata 包、包内 hash 是多少、
  被哪些关卡的哪个 area 引用

有了 hash 算法，改完 json 要塞回 `mdataN` 只需按 `name_hash(name + '.txt')` 找到
对应 entry 覆盖（注意重算 TOC 的加密字段和 XOR）。
