# 地图工具链总览（modkit/maps）

mod 自带地图的逻辑层数据（`.pxsc` 物理碰撞、`.map3dnavmesh` 导航、`.hidepos`）与客户端场景（Unity 包）由下面这些部分生成。格式见 `modkit/docs/map_format.md`。

| 部件 | 作用 | 在哪运行 | 需要什么 |
|---|---|---|---|
| `gfmaps/`（Python） | 读写 pxsc / navmesh / hidepos / FLS 包 / 渲染网格 `.gfvm`（`visual.py`）；`build_map` 由 `map.json` 生成逻辑层；平面导航（`nav.mode "flat"`）纯 Python 生成；`navgraph.prune_unreachable` 剔除导航孤岛（`nav.keep_connected_from`） | 任意系统 | Python 3、numpy |
| `tools/gfcook` + `gfmaps/cook.py` | 三角网格 / 凸包 cooking（PhysX 4.0 官方源码），`meshes` 需要它 | `gfcook.exe` 只在 Windows 上 | 编一次 exe（Visual Studio C++ 工具集 + Python，见 `tools/gfcook/README.md`），然后 `GFMOD_COOK=<exe>` 或放 `modkit/dev/dist/gfcook.exe` |
| `tools/navbake` + `gfmaps/bake.py` | 用游戏自带的 `RecastTool64.dll` 烘焙导航（`nav.mode "bake"`） | 64 位 Windows（ctypes 加载 dll） | 游戏目录：`GFMOD_GAME_DIR=<游戏目录>`（读其中的 `Gunfire Reborn_Data/Plugins/RecastTool64.dll`，只读，复制到临时目录再加载）+ 64 位 Python 3 |
| `modkit/unity`（`GFModMapGen` / `GFModMapExport`） | 由 `map.json` 生成客户端场景 + 预制体并打成两个 Unity 包；从 Unity 场景导出 `map.json` + OBJ | 装了 Unity 2018.4.36f1 的机器（Windows / macOS） | 见 `modkit/unity/README.md` |
| `sdk`（`gfmod build-map` / `gfmod build`） | 把上面的产物打进 mod | 任意系统 | 见各自 README |

## 三种工作方式

1. **有 Windows 的作者**：装好 gfcook（一次性）、设 `GFMOD_COOK`、`GFMOD_GAME_DIR`，`gfmod build-map <地图目录> <地图号> --prebuilt` 生成预构建文件，之后 `gfmod build` 直接用。
2. **没有 Windows 的作者**：找有 Windows 的人替你跑一次 `--prebuilt`，把 `logic/` 目录放回地图目录；`gfmod build` 不需要任何外部工具。改了几何就要重新生成（过期会报错，不会悄悄用旧的）。
3. **开发（macOS + 远端 Windows）**：`GFMOD_COOK_SSH='<ssh 主机>:<远端 gfcook.exe>'`、`GFMOD_BAKE_SSH='<ssh 主机>|<远端工作目录>|<远端 RecastTool64.dll>'`，封装经 ssh / scp 调用。

不需要网格碰撞与斜坡的地图用 `nav.mode "flat"`（默认），全程纯 Python，没有任何外部依赖。
Unity 自带 PhysX 3.4，cooked 格式与游戏的 4.0 不兼容，所以 cooking 不能放进 Unity Editor 工具。

## 测试

`cd modkit/maps/tests && python3 -m unittest discover -s .`：纯 Python 部分总是跑；依赖外部工具的测试（`test_cook`、`test_bake` 的工具部分、`test_meshmap.FullPipelineTest`）在工具不可用时跳过。
开发机上跑全套：

    GFMOD_COOK_SSH='CFT-Win:G:\gfmod_build\gfcook40\gfcook.exe' GFMOD_BAKE_SSH='CFT-Win|G:/gfmod_build/recast|G:\gfmod_build\recast\RecastTool64.dll' python3 -m unittest discover -s .

`examples/example_temple` 是体量最大的实例（60 x 80m、24 万三角面的古建筑寺庙，素材由 Blender 批量转换，布局由数据表生成，见它的 README）。
`gfmaps/navcompare.py`（两张导航的覆盖对比）与 `gfmaps/navgraph.py`（连通块、点所在多边形、多边形顶点到碰撞面的距离）是自检 / 对照用的工具。
