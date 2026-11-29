# gfcook：三角网格 / 凸包 cooking

用 PhysX **4.0** 官方源码（BSD 许可）把顶点与三角形 cook 成游戏逻辑层兼容的流（`NXS\1MESH` v15 + RTree，`NXS\1CVXM` v13），写进 `.pxsc`。

## 版本与参数的判定
- `m1logic4_dump.dll` 的源码路径是 `third\physx40\physx\source\...`；cooked 流里凸包的 `ICE\1CLHL` 版本是 8——PhysX 4.1 写 9（且多一个 `CVHL` 段），4.0 写 8 并带 `CVHL`。用 4.0 与 4.1 各编一份对照，只有 **4.0** 的凸包布局与原版一致。
- 参数：BVH33（RTree，默认）、`meshPreprocessParams = eFORCE_32BIT_INDICES`（原版的索引一律 32 位；不加会按顶点数写成 8/16 位）、其余默认（保留面重映射表、不建邻接、不建 GPU 数据）。
- 对照：`export_ref.py` 把 3 张原版 pxsc（1110306 / 1210303 / 1230111）的 190 个网格还原成输入，`compare_ref.py` 比对：**三角网格 182/182 逐字节相同**（含 RTree 页、面重映射表）；
  凸包 8 个里 8 个顶点集合一致（1e-4）、面数 7 个一致，逐字节相同 0 个——原版输入是未知的原始点云，我们喂的是它 cook 后的顶点，顶点顺序与末位浮点不同；凸包对碰撞等价，不影响使用。

## 获取源码与构建（Windows，需 Visual Studio 的 C++ 工具集与 Python 3）
1. 下载 https://github.com/NVIDIAGameWorks/PhysX/archive/refs/heads/4.0.zip，解压得到 `PhysX-4.0`（含 `physx\source`、`pxshared`）。
2. 在 vcvars64 环境里：`python build.py <PhysX-4.0 目录> <输出目录>`（或 `build.bat`，用 `VSROOT` 指 VS 安装目录）。不用 CMake、不用 PhysX 的 generate_projects；静态链接 Foundation + Common + GeomUtils + Cooking，约一分钟，产物 `gfcook.exe` 约 1.3MB。
3. 把 exe 放在 `modkit/dev/dist/gfcook.exe`（git 忽略），或设环境变量 `GFMOD_COOK=<路径>`。

## 用法
- 管道：`gfcook --pipe`（Python 封装 `gfmaps/cook.py` 用的）；清单：`gfcook manifest.txt`（每行 `mesh|convex 输入 输出`，输入格式见 gfcook.cpp 头注释）。
- 本机不是 Windows 的开发者：`GFMOD_COOK_SSH='<主机>:<远端 gfcook.exe 路径>'`，封装每条请求一次 ssh（Windows OpenSSH 连续灌入多条请求会卡死）。
- 没有 Windows 的作者：请有 Windows 的人运行一次 `gfmod build-map`，把生成的 `.pxsc` / `.map3dnavmesh` 放进地图目录（预构建模式）。
- Unity 自带 PhysX 3.4，cooked 格式不兼容，不能把 cooking 放进 Unity Editor 工具。
