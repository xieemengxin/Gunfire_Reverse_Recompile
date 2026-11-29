# 英雄动作的来源

两条路，产物一样：技能手是 16 个状态的 Animator（状态名 = `model.json` 的 `hand.states`），身体是 Biped 骨架上的一套 controller。

## 1. 脚本生成（示例拳师的做法）

- 技能手：`modkit/examples/example_brawler/tools/arms_anim.py` 里 `POSES`（关键姿势）与 `STATES`（每个状态的关键帧、时长、是否循环、下一个状态），
  `arms_blender.py` 在 Blender 里烘成 clip，`build_arms.sh` 一条命令重建并核对（`arms_check.py`、联系表 `arms_sheet.py`）。状态表与关键约定：`tools/README_arms.md`。
- 身体：从原版英雄 110 的 clip 转换（只搬旋转，`Bip001` 位置按骨盆高度比放大），见 `tools/README_body.md`。

## 2. 外部做好的骨骼动画

在 Blender 里对着导出的 68 根骨参考骨架（`gfmod export hand 101`，`blender_skeleton.py` 建骨架）做 16 个状态的动作，
用 `blender_skeleton.export_fbx` 导出（自动加 `0Rest` take、删掉不属于骨架的动作；导出参数固定），在构建描述 `<名字>_build.json` 的 `controller.states[].take` 里指到各 take。
每个 clip 要打满 68 根骨，并带渲染器开关曲线；完整步骤见 [replace_model.md](replace_model.md) 第 3 节。

坐标与轴：Unity `(x,y,z)` 对应 Blender `(−x,−z,y)`；手的局部轴 −X 指向手指、+Y 是掌心；扭转骨同位同父。

"直接导入做好的骨骼动画"（重定向到技能手 / 身体骨架的工具）由另一项工作实现，提交后的说明在 `modkit/docs/` 的英雄动作文档里，以它为准。
