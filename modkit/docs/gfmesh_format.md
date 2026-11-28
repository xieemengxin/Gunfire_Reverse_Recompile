# .gfmesh 格式 v1

打包时由 `gfmod build` 把模型目录里的 `meshes/*.glb` 转成 `.gfmesh`（`modkit/sdk/gfmod_sdk/mesh.py`），加载器直接读它来替换模板预制体里同名的网格。`.glb` 本身不进入产物。

全部为**小端**；**所有数据都是 Unity 坐标系**（左手系，转换已由打包器完成，加载器不用再处理 glTF 的坐标系、UV 方向或绕序）。

## 布局

```
8 字节  魔数 "GFMESH1\0"
u32 vertexCount, u32 flags, u32 submeshCount, u32 boneCount
   flags: bit0 法线  bit1 切线  bit2 UV0  bit3 UV1  bit4 顶点色  bit5 蒙皮
f32[3*n] 位置
f32[3*n] 法线            （bit0）
f32[4*n] 切线            （bit1）
f32[2*n] UV0             （bit2）
f32[2*n] UV1             （bit3）
u8[4*n]  顶点色 RGBA      （bit4）
每顶点：u16[4] 骨骼下标 + f32[4] 权重   （bit5）
boneCount 次：u16 名字字节长 + UTF-8 名字 + f32[16] bindpose（行主序：m00 m01 m02 m03 m10 …）
submeshCount 次：u32 indexCount + u32[indexCount] 下标（Unity 绕序）
```

n = vertexCount。各段按上面的顺序紧挨着排列，没有对齐填充；没置位的 flags 对应的段不存在。文件末尾不能有多余字节。没有 bit5 时 boneCount 为 0，也没有骨骼段。

## 各字段的约定

- 位置、法线、切线：Unity 坐标系。切线 w 为 ±1（Unity 约定）。
- UV：`v_unity = 1 - v_gltf`（glTF 的 V 向下，Unity 的 V 向上）。
- 顶点色：RGBA，每通道 u8（0..255，等于 0..1 的浮点 × 255 取整）。
- 骨骼与权重：骨骼下标是 `bones` 段里的序号（也就是 glb 里 skin.joints 的顺序）；每顶点 4 个影响，权重和为 1，没用到的槽位权重为 0（下标为 0）。
  glb 里超过 4 个影响的顶点取权重最大的 4 个再归一化；没有任何权重的顶点绑到骨骼 0。
- 骨骼名：glb 里关节节点的名字。加载时按**名字**去对应模板预制体里 SkinnedMeshRenderer 的骨骼，所以名字在一个网格内必须唯一（打包时检查）。
- bindpose：Unity 的 `Mesh.bindposes[i]`（网格局部 → 骨骼局部），行主序，列向量约定（平移在 m03 m13 m23）。取自 glb 的 inverseBindMatrices 做镜像变换（`S·M·S`，S = diag(-1,1,1,1)）。
- 子网格：每个 glb primitive 一个子网格，下标是对整个顶点数组的绝对下标（没有 baseVertex），拓扑固定为三角形列表，绕序是 Unity 的（顺时针为正面）。
- 非蒙皮网格：glb 里网格节点自身及其祖先的变换已经烘进顶点（位置、法线、切线）；蒙皮网格按 glTF 规范忽略网格节点的变换。

## glTF <-> Unity 转换（导出与打包互为严格逆变换）

| 数据 | Unity -> glTF（导出） | glTF -> Unity（打包） |
| --- | --- | --- |
| 位置、法线 | x 取反 | x 取反 |
| 切线 | x 取反，w 取反 | x 取反，w 取反 |
| 三角形 (a,b,c) | (c,b,a) | (c,b,a) |
| UV | (u, 1-v) | (u, 1-v) |
| 节点平移 | x 取反 | — |
| 节点旋转 (x,y,z,w) | (x,-y,-z,w) | — |
| 4x4 矩阵（bindpose / IBM） | S·M·S，再转置成 glTF 的列主序 | 先转回行主序，再 S·M·S |

## 读取参考

`gfmod_sdk.mesh.read_gfmesh(path) -> dict`（纯 Python，测试用）：键为 `flags, vertex_count, positions, normals, tangents, uv0, uv1, colors(0..1 的 k/255), bone_indices, bone_weights, bones[{name, bindpose}], submeshes`；未置位的段为 `None`（`bones` 为空表）。

## 打包器能处理的 glb 形态

索引 u8/u16/u32；JOINTS u8/u16；WEIGHTS 浮点或归一化整数；一个 mesh 多个 primitive（各自的顶点依次追加并重定位下标；多个 primitive 引用同一组属性 accessor 时共用一份顶点）；JOINTS_1/WEIGHTS_1（超过 4 个影响）；COLOR_0 为 VEC3/VEC4；节点用 TRS 或 matrix。

会报错的情形：没有法线（提示导出时勾选法线）；稀疏 accessor；Draco / meshopt 压缩；形态键；非三角形 primitive；一个 glb 里有多个网格节点；各 primitive 属性不一致；骨骼名重复；glb 的 buffer 不是内嵌的单个 BIN 块。

## glb 里的定位点

glb 的场景根下可以有名为 `locator_<名字>` 的空节点（没有 `mesh`），表示网格空间里的一个点（如枪口）。它不进入 `.gfmesh`；打包器单独读它，与 `model.json` 的 `locators` 比较后生成各预制体节点的新位置（见 `modkit/assets/README.md` 的“定位点”一节）。位置取节点世界位置：静态网格直接是世界（Unity 转换为 x 取反）；蒙皮网格要乘 `(第 0 个关节世界矩阵 × inverseBindMatrix)^-1` 才是 `.gfmesh` 顶点所在的网格空间，这样 Blender 往返里对整个网格的整体旋转不影响结果。
