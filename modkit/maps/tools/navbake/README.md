# navbake：用游戏自带的 RecastTool64.dll 烘焙导航网格

`navbake.py` 通过 ctypes 调用 `Gunfire Reborn_Data/Plugins/RecastTool64.dll`（x64，只依赖系统库与 VC++ 运行时），把碰撞三角形烘成 `.map3dnavmesh`。
**只能在 64 位 Windows 上运行**，需要 Python 3（带 ctypes）。dll 只读：navbake 把它复制到临时目录再加载，不往游戏目录写任何东西。
作者侧的入口是 `gfmod build-map` / `gfmod build`（经 `gfmaps/bake.py`）；直接调用：

    python navbake.py --dll <RecastTool64.dll> --geom geom.bin --out out.map3dnavmesh [--area ID:x0,y0,z0,x1,y1,z1]... [--set key=value]...

`geom.bin` = 若干块 `[u32 area][u32 浮点数个数][u32 索引个数][float32 顶点...][int32 三角形索引（从 1 开始）...]`。

## 经试验确认的接口（对 1210303 的 pxsc 几何，客户端 dump 里 `RecastToolImporter` 的声明作交叉验证）

| 函数 | 签名 | 说明 |
|---|---|---|
| `initNavLog` | `(void(*info)(const char*), void(*warn)(const char*), void(*err)(const char*))` | 三个日志回调；回调对象必须一直被引用 |
| `initCookNavMesh` | `bool (const char* gset目录, const char* 输出目录, const char* 地图名, int type)` | **type=1：几何由 `addStaticObjData` 提供（CExportInputGeom）**；其它值：从目录读 `.gset` + `.obj`（CLoadInputGeom）。成功日志 "init env succ!" |
| `addStaticObjData` | `void (float* verts, int 浮点数个数, int* tris, int 索引个数, int area)` | 个数都是**数组元素数**（顶点数 = 浮点数/3）；**三角形索引从 1 开始**（负数 = 从末尾倒数，OBJ 习惯）；`area` 把这批顶点归入该区域，区域的包围盒 = 它的顶点包围盒 |
| `addAreaBound` | `void (float* bmin, float* bmax, int area)` | 扩展某个 area 的包围盒（用于没有几何的区域如 99，以及 区域+1000 的表） |
| `cookNavMesh` | `bool (sConfBuildSettings*)` | 参数是 64 字节的设置结构体（13 个 float：cellSize, cellHeight, agentHeight, agentRadius, agentMaxClimb, agentMaxSlope, regionMinSize, regionMergeSize, edgeMaxLen, edgeMaxError, vertsPerPoly, detailSampleDist, detailSampleMaxError，然后 tileSize、multiVolumeRadiusF、multiVolumeRadiusS 三个 float）；实际生效的设置来自 gset（见下），结构体会被 gset 的内容覆盖 |

输出 `<输出目录>/<地图名>.map3dnavmesh`；`getGSettings(objpath, filename, settings*)` 是读 gset 的辅助。

### 必须有 `.gset`（偶发崩溃的根因）
`cookNavMesh` 一开头读 `<gset目录>/<地图名>.gset`（RecastDemo 的 geometry set：`s` 行 = 13 个 float + 分区方式(int) + 包围盒 6 个 float + tileSize + 两个体积半径）。
读不到时 InputGeom 里的"凸体积数 / 跳点数"是**没初始化的堆内存**：随机值非零时，`buildNavigation` 的体积循环越界读（访问违例，或死循环），
并且 `dtTileCacheParams` 的最后一个 float 也是垃圾（原版文件里是 0）。写一个合法的 gset 后：同一输入重复运行 10/10 次逐字节相同（见 `tests/test_bake.py`）。
`bake.py` 另外把那个 float 清 0，作为保险。`tileSize=72`（格），cs=ch=0.1，agent 1.8/0.6/0.5，edgeMaxError=1.8 与原版头部一致。

### 其它
- 瓦片网格原点 = 几何（所有 `addStaticObjData` 顶点）的最小角，瓦片 7.2m（72 格）。
- `areaindex`：每个出现过的 area 一张瓦片表（`x*100+y`）；原版还有"区域+1000"的表，用 `addAreaBound(区域+1000, …)` 补出（`build_map` 里这样做）。
- 多边形 area 都是 0（地面）；未用凸体积（gset 的 `v` 行）标 area；跳点（offmesh）：gset 的 `c` 行（`c x0 y0 z0 x1 y1 z1 rad bidir area flags height`）会被读入——尚未接，接口是在 `write_gset` 里追加行。
- 动态障碍：`addDynaObstacleData` / `addCookObstacleData` / `checkObstacleSplitTiles` 未用。
- 进程退出时 dll 偶尔卡住：navbake 写完结果后 `os._exit(0)`；外层带超时 + 重试。

## 与原版对照（`tests/test_bake.py`、`gfmaps/navcompare.py`）
用 pxsc 里 BLOCK + IMPENETRABLE 的碰撞体（盒子展开 12 个三角形、三角网格按位姿缩放、凸包按面扇形，排除 AIRWALL——加不加 AIRWALL 对结果影响 <1%）烘焙：
- 1210303：头部（瓦片 7.2、cs/ch 0.1、72 格、agent 1.8/0.6/0.5、maxSimplificationError 1.8）和**网格原点（203.489, -18.594, -82.763）与原版逐位相同**；
  瓦片格 10×10 与原版相同；原版 132 个瓦片/577 个多边形，烘焙 197/744。地面层（y < -4.4）两边互相覆盖 92% / 94.5%，匹配格子高度差中位数 0.05m、P95 0.20m。
  烘焙多出来的主要是墙顶等高处（y > -4.2）的一张大面——pxsc 里有这些表面的碰撞，原版导航的烘焙源（美术网格）里没有。
- 1110306：原版被覆盖 97%，烘焙被原版覆盖 75%（同样是多出高处表面）；原点只差 0.01m（y）。
- 1230111：原版被覆盖 80%（原版导航源比 pxsc 多，符合前序调研），烘焙被原版覆盖 96%。
