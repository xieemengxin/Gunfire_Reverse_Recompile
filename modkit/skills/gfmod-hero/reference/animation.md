# 英雄动作的来源

**正文在 [hero_animation.md](../../../docs/hero_animation.md)**（约定、构建描述、16 个状态与 29 个 clip 键的清单、核对与限制）；这里是用法要点。
两套动作（第一人称技能手 16 个状态、第三人称身体 29 个 clip 键）各有两种来源，可以混用；产物格式一样，Unity 构建、离线核对、联系表走同一条路。
命令都在 `modkit/examples/example_brawler/tools/` 下。

| | 脚本生成（示例拳师入库的都是这种） | 做好的骨骼动画 |
|---|---|---|
| 技能手 | `arms_anim.py` 的关键姿势（`build_arms.sh`） | Blender 里对着 68 根骨的参考骨架做，导出 FBX（`build_arms.sh --fbx`） |
| 身体 | 从原版英雄 110 的 clip 转换（`gfassets.herobody clips`） | 起始场景里按 clip 键做动作导出 FBX（`build_body.sh --anim`），或 Unity 2018.4 里做 `.anim`（`--anim-dir`） |

## 技能手

```bash
gfmod export hand 101 -o <参考目录>                                   # 参考骨架：skeleton.json、poses.json、blender_skeleton.py
build_arms.sh --emit-build <描述.json> [--career 540] [--texture <贴图>]   # 生成构建描述的起点
build_arms.sh --fbx <动作.fbx> [--mesh <网格.fbx> | --mesh script] [--build <描述.json>] [--fill-missing script] [--dest <目录>] [--skip-unity]
build_arms.sh --mesh <网格.fbx> [--build <描述.json>]                  # 只换网格，动作全用脚本版
```

- 工具只认**骨骼名**和**静止姿态的关节位置**，骨骼朝向 / roll 随意（Rigify、自建骨架都行）：动作按"相对静止姿态的世界变换"搬到标准骨架（`arms_external.py`）。
- 不写 `--mesh` 时网格取动作 FBX 里的；FBX 里缺状态默认报错并列出，`--fill-missing script` 用 `arms_anim.py` 补齐。
- 外部素材当不可信数据：先拷进 `modkit/dev/build/pugilist_arms/external/input/`，Blender 用 `--factory-startup --disable-autoexec` 读。
- 产物默认在 `modkit/dev/build/pugilist_arms/external/`（不入库）；`arms_check.py` 做通用检查（渲染开关、手在画面内、不穿近裁面、相邻帧转角、循环首末帧），联系表在 `sheets_external/`。
- 用上它：包拷进模型目录（第三方素材做的包不入库），在 `model.json` 的 `bundles` 末尾加一项 `{"file": "arms/<包>.bundle", "optional": true, "prefabs": {"hand": "pugilist_hand"}}`。

## 身体

```bash
PYTHONPATH=modkit/assets python3 -m gfassets.herobody start --body <规格目录>/body.json -o <目录> [--refs pistol_stand,pistol_run_f] [--no-blender]   # 起始素材
build_body.sh --basic --anim <body_anim.fbx>             # Blender 做的
build_body.sh --basic --anim-dir <.anim 目录>             # Unity 做的 / 现成的
python3 -m gfassets.herobody clips --body <spec>/body.json -o <spec>/clips --anim <fbx> --anim-dir <目录>   # 只转 clip 不打包
```

- 规格目录由 `build_body.sh` 生成（示例 `modkit/dev/build/pugilist_body/basic/spec/`），需要本地游戏资源包索引。
- 只能覆盖现有的 29 个键；Action 名必须是键或 `<角色>.<键>`；动作 FBX 的骨架与 `body.json` 的骨骼名 / 静止关节一致（偏差 ≤ 5 mm）；同一个键只能给一份。
- `build_body.sh --basic` 会覆盖入库的 `pugilist_body_basic.bundle`：试外部动作时设 `GFMOD_BODY_WORK=<别的工作目录>`，事后还原入库的包；外部动作的身体包也做成 `optional`。
- 打包后照常跑 `herocheck_body` 与预览联系表（`renders/<版本>_*.png`）。

## 坐标

Unity `(x, y, z)` 对应 Blender `(−x, −z, y)`；FBX 导出 `axis_forward=-Z`、`axis_up=Y`、比例 1。

限制（都没进游戏看过；技能手渲染开关只能按状态设常量、网格只支持一个材质；身体不能加新状态 / 新层、丢骨骼缩放与 clip 事件）见 hero_animation.md「没做的 / 限制」。
