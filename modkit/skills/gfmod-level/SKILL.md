---
name: gfmod-level
description: 给 GFMod 做关卡、地图与幕时使用——level()（rooms 线路、放进关卡池 slot= 或插入新关序 insert_before=、exclusive / weight、levelinfo）、gfmod export level 从原版关改起、自带地图 game_map() 与 map.json 格式（boxes / meshes / walkable / visuals、nav flat 或 bake）、地图构建工具（gfmod build-map、碰撞 cooking、寻路烘焙、预构建文件、Unity 场景包与从场景导出）、自定义幕 act()。
---

# 关卡、地图、幕

先读 `gfmod-workflow`。路径相对 `modkit/skills/gfmod-level/`。规范正文：
[level_tables.md](../../docs/level_tables.md)（编号、选关逻辑、要登记的表）、[level_insert.md](../../docs/level_insert.md)（插入关序）、[map_format.md](../../docs/map_format.md)（地图格式与产物）、
[act_tables.md](../../docs/act_tables.md)（自定义幕）、[modkit/maps/README.md](../../maps/README.md)（地图工具链）、[modkit/unity/README.md](../../unity/README.md)（Unity 工程与打包）。

## 关卡 `level()`

```python
from gfmod import game_map, level

game_map(id=8000101, dir="maps/room")                       # 自带地图（可选；也可以用原版地图号）

level(id=8100102, map=8000101,
      rooms=[(1, "levels/room_1.json"), (99, {"levels/room_99.json": 100})],   # (区域号, 线路 JSON 或 {JSON: 权重})，按顺序
      layer=1, slot=1,               # 放进第 1 幕第 1 个关序的关卡池；或 insert_before=k：在原第 k 关之前插入一个新关序
      weight=100, exclusive=False,   # exclusive=True：该池只剩这一关（测试 / 剧情用）；日常用较大的 weight（池里原版关是 10）
      like=1101177,                  # levelinfo 与客户端显示沿用的关（模板）
      info="levels/levelinfo.json",  # 可选：自己的 levelinfo
      topology=[[1, 99]])            # 可选：房间顺序
```

- 关 id：8 开头 7 位，**第 2 位 = layer（幕），百位 = 游戏类型**（1 = 歼灭，必须在目标池的 NormalWeight 里），如 `8100102`。线路 JSON、levelinfo 是 mod 目录里的文件，原样带进产物。
- 从原版关改起：`gfmod export level 1101177 -o mylevel`（读仓库的 `extracted/`，`--extracted <目录>` 指定别处）导出关的记录、levelinfo、全部线路 JSON 与可直接改的 `level_example.py`。
- 同一个池里不能混用 exclusive 与非 exclusive 的 mod 关；`insert_before` 的限制（按关序的配置整体后移、存档仍写原版关序）见 level_insert.md。
- 新怪物要在线路的 `monsterspawn` 里显式安排（`gfmod-monster`「放进关卡」）。
- 不写 `layer / slot` 的 `level(...)` 只给 `act(slots=...)` 引用（第 2 位 = 刷怪池所在的幕）。

## 自带地图

地图号 8000000–8999999。地图目录：`map.json`（必需）、`mapinfo.json`（可选，缺省按 map.json 生成）、`client/scene.bundle` + `client/assets.bundle`（Unity 工具打出）。
`map.json` 的键：`like`（客户端按地图名查的表沿用的原版地图）、`areas`、`walkable`、`boxes`（`BLOCK / AIRWALL / IMPENETRABLE`）、`meshes`（OBJ 三角网格碰撞）、`visuals`（`.gfvm` 渲染网格）、
`materials`、`nav`（`flat` 纯 Python / `bake` 用游戏的 `RecastTool64.dll`，`keep_connected_from` 剔除孤岛）、`prebuilt`、`scene`（光照 / 雾）、`client`。全表在 map_format.md。

```bash
gfmod build-map maps/room 8000101 -o /tmp/mapcheck            # 只生成逻辑层的 pxsc / 导航 / 掩体点并自检（连通块、出生点 / 刷怪点是否在导航上）
gfmod build-map maps/room 8000101 --prebuilt --game-dir <游戏目录>   # 写预构建文件：之后 gfmod build 不需要 cooking / 烘焙工具
```

- 网格碰撞要 `gfcook.exe`（PhysX 4.0，只在 Windows），烘焙要游戏目录里的 `RecastTool64.dll`；开发机经 `GFMOD_COOK_SSH` / `GFMOD_BAKE_SSH` 在测试机的 `G:\gfmod_build` 下调用。
  没有 Windows 的作者用 `nav.mode "flat"`，或请人替你跑一次 `--prebuilt`（改了几何要重新生成，过期会报错）。
- 客户端场景：Unity 2018.4.36f1 的 `GFModMapGen` 由 map.json 生成场景与预制体并打两个包（每张地图的包名唯一）；`GFModMapExport` 从已有 Unity 场景导出 map.json + OBJ。
  Unity 只在测试机上（工作副本 `G:\gfmod_unity`），见 `modkit/unity/README.md`。
- 美术模型没有碰撞时用 `gfmaps/fitcol.py` 从渲染网格提取贴合碰撞（maps/README.md）。

## 自定义幕 `act()`

```python
from gfmod import act

act(id="trial", after=0, like=1, hall=1100001,
    slots=[[8100102], [1101177, (1101178, 5)]],    # 每个关序一项：关 id 或 (关 id, 权重)
    boss=1101009, name={"SimpleCN": "试炼之幕"}, grade_offset=0)
```

`after`：0 = 排在原版第 1 幕之前、`k` = 原版第 k 幕之后、`"end"` = 最后；原版各幕顺延，最大层数 +1。`like`：按层的配置（怪物强度、精英、NPC、奖励）沿用这一幕。
客户端按层取资源与轮回里按层的表的限制见 act_tables.md。
`name` 就是玩家看到的幕名：进关文字横幅、加载界面进度条上方的小字、**结算页**（结束在 mod 幕时页一标签改成"幕名 · 第 k 关"、进度条改画本幕自己的）都取它，缺当前语言时回退 English → SimpleCN → 幕标识；所以建议至少写 `English` 与 `SimpleCN`。写进存档的层不受影响（一律不写 mod 层）。

## 诊断

逻辑层 `runtime.log`：`boot ok=True … levels=[…] maps=[…]`；关卡 / 地图 / 幕的登记与选关日志见各文档的「运行时」一节；客户端加载场景失败时看 `GFDIAG res-miss`（`owner=` 是本 mod）与 `res-preload`。
"检测到资源缺失"提示缺省被屏蔽，是不是真缺失看日志（`gfmod-debug`）。示例：`modkit/examples/example_stage`（试炼房间，mod 地图）、`example_temple`（地图工具链压力测试）、
`example_act`（自定义幕）、`example_brute`（第 1 幕的一个关卡里必刷新怪物）。
