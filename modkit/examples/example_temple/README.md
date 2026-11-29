# example_temple：古建筑寺庙地图（地图工具链的压力测试）

一张 60m x 80m 的寺庙院落 + 一个四波的歼灭关（关 8100103，地图号 8000201，第 1 幕第 1 关序，权重 5000）。素材是一批中国风古建筑模型，
整张图（视觉、碰撞、导航、线路）全部由脚本从一张布局数据表生成。依赖 `example_stage`（要用它的怪物"试作兵"）。

## 素材来源与授权

模型来自本机的 `…/模型/_ue/fqly_gltf/风起洛阳/`（UE 导出的 glb，`_index.json` 有清单，缩略图在同级 `fqly_thumbs/`）。
**这些素材不入库**（`.gitignore` 排除 `models/`、`maps/temple/visual|textures|client/`）；仓库里只有脚本、`map.json`（布局的碰撞部分）、线路、预构建的逻辑层与文档。
**素材的授权由使用者自行确认**。用别的素材：改 `tools/models.py`（模型清单）、`tools/layout.py`（布局），再按下面的流程重新生成。

## 布局（`tools/layout.py`，Unity 世界坐标，+z 向北）

| 区域 | 范围 | 内容 |
|---|---|---|
| 入口广场 | z 0..14 | 出生点 (30, 3)；山门（门洞 3.5m）、石狮、石灯、缸、碑、货箱、鼓 |
| 壕沟 + 拱桥 | z 14..28.75 | 深 2.74m、东西贯通到围墙，只有中间一座拱桥（桥面 3.3m，拱高 1.26m；碰撞是按模型桥面剖面做的三角网格），两岸石栏 + 空气墙 |
| 中庭 | z 28.75..56 | 中央大佛塔（10m 宽、14m 高）、两座小塔、缸、碑、钟、货箱作掩体；两侧偏院各一座偏殿，**绕偏殿一圈是一个环路**；偏院西 / 东侧是坡道的入口 |
| 大殿台基 | z 56..80，高 3.5m | 正面台阶（x 25..35，14 级，26.6 度，台阶碰撞用斜面）、两侧窄坡道（x 0..4.6 / 55.4..60，z 41..56，13 度，外侧围墙、内侧挡墙）；大殿在北端、门朝南（门洞 2m，**殿内可进**），传送门在殿内 (30, 3.5, 74)；佛像、尊者像、钟、缸、石灯、香案；台基前沿石栏 |
| 围墙 | 四周 | 红墙 6m 高 + 碰撞墙 + 30m 高的空气墙（含顶盖） |

环路：中庭 -> 偏殿南侧 -> 西侧坡道 -> 台基 -> 正面台阶 -> 中庭；另一处是绕偏殿一圈。窄通道：桥面（可走宽度约 2m）、门洞、坡道（约 4m）。

## 生成流程

```
export GFTEMPLE_ASSETS="<素材根>/fqly_gltf/风起洛阳"
tools/build_all.sh        # 下面各步依次执行
```

1. `tools/convert_models.py`（Blender）：glb -> `models/<键>.npz`（Unity 坐标的顶点 / 法线 / UV / 三角形 / 材质，原点在底面中心）+ `models/tex/*.jpg`（主色贴图，缩到 <= 1024（小件 512））。
   单位核对：这些 glb 已经是米（缩略图清单与 `_index.json` 的厘米数一致，4m 的地砖、14m 高的佛塔等逐个量过）；减面用 Collapse（按材质分界），清单在 `tools/models.py`。
2. `tools/build_scene.py`：读布局表 + 模型，生成 `maps/temple/`：`visual/*.gfvm`（按 40m 空间格 + 材质合并成 13 块渲染网格）、`textures/`、`meshes/*.obj`（桥面、台阶斜面、坡道与挡墙的碰撞网格）、`map.json`。
   碰撞：每个模型按 `COLLIDERS` 用 `gfmaps/fitcol.py` 从渲染网格提取贴合碰撞——建筑（大殿、偏殿、山门）是墙 / 柱 / 檐 / 屋顶各自成盒（门洞、柱间是空的，殿内能进，屋檐下沿高于头顶），
   实心摆件（塔、佛像、缸、灯、石狮……）是每层凸包棱柱叠成的小三角网格（最多约 1600 面）；桥面、台阶与坡道用斜面网格；碰撞体都是 `render:false`，视觉与碰撞分开。`tools/col_report.py` 输出前后对比。
   直接由布局数据生成 `map.json`（而不是先搭 Unity 场景再 `GFModMapExport` 导出）：没有往返，确定性好，布局改一行重跑就行。
3. `tools/make_prebuilt.py`：`gfmod build-map --prebuilt`：烘焙导航（`nav.keep_connected_from` = 出生点，只保留可达连通块）+ cook 网格碰撞 -> `maps/temple/logic/`（入库）。
4. `tools/make_level.py`：线路 `levels/temple.json`；刷怪点候选由布局区域给出，用导航校验并贴到可走面（不在主连通块里的丢弃）。
5. `tools/check_map.py`：导航单连通块；出生点、每个刷怪点、传送门都在主连通块里；导航顶点到碰撞面的竖直距离统计；可走多边形随机采样向下找碰撞面（无"脚下无碰撞"的洞）。
6. `tools/unity_pack.sh`：同步到装了 Unity 的 Windows 机跑 `GFModMapGen`，取回 `maps/temple/client/{scene,assets}.bundle`；`tools/check_bundles.py` 用 UnityPy 自检并统计。
7. `sdk/gfmod build modkit/examples/example_temple -o <输出目录>`。`tools/preview.sh`：Blender 渲染俯视 / 斜视预览与碰撞俯视图到 `modkit/dev/build/example_temple/preview/`。

## 怪物与波次（`tools/make_level.py`）

四波：1) 中庭北侧 2 只试作兵 + 两侧偏院 4 只近战（原版 2081）；2)（清完后）广场出现（玩家背后）3 只左弩兵（2101）+ 3 只近战，要过桥追；
3) 台基后角 2 只中型远程（2141）、台基前沿 3 只左弩兵、大殿前 2 只试作兵；4) 精英（3123，第 1 幕精英池）+ 3 只近战（台阶口 / 坡道）。清完全部组 -> 通关，传送门在大殿前。
所选原版怪都在第 1 幕第 1 周目的刷怪池里（`roundmonsterconfig`），写法照原版线路（`AssignSID` + `CustomAI[BaseSID].MonsterSID`）。怪物的搜索 / 视野半径设成 99（地图大、障碍多，让它们主动来找人）。

## 体量（`check_bundles.py` 与 `check_map.py` 的输出）

渲染 217,496 三角面、13 个渲染器（129 个子网格 = 每趟约 129 次绘制）、51 个材质、50 张贴图（压缩后约 21MB）；碰撞 298 个盒子 + 65 个网格实例（26 个不同的 OBJ，共约 7500 三角面）+ 11 个空气墙；
导航 93 个瓦片、678 个多边形；`assets.bundle` 约 23MB。
