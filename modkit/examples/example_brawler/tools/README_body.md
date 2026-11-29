# 拳师第三人称身体与展示模型

一个资源包里 5 个预制体（地址即名字），供英雄模型目录（`model.json`，`kind: "hero"`）按角色登记：

| 地址 | 角色 | 游戏里谁用 | 结构要点 |
|---|---|---|---|
| `pugilist_teammate` | `teammate` | 队友模型；本地主控的隐藏子节点 `TPSModel` | 根 [Animator, AnimCtrl(Center=Spine1, WeightOffset 0.05), MaterialCtrl, Rigidbody(kinematic, 75, drag 10, constraints 122), CapsuleCollider(r 0.5, h 1.6, y 0.83)]，layer 13，tag "Third person"(20022)；子节点 `LookWarPivot` `LookRoot` `TeamIcon` `All_Root`(→`Bip001`…，含 `Prop1/Prop2/Head/Spine1`) 与身体 SMR |
| `pugilist_body` | `body` | 组队大厅 / 赛季页 | 根 [Animator(默认待机), MaterialCtrl, CapsuleCollider(h 2), AniHeroRandomStateCtrl(trigger/action/type)]，根绕 Y 180°，layer 9 |
| `pugilist_show` | `show` | 结算 | 根（无 Animator）→ 第 0 个子节点 [Animator：Trigger `Win`/`Lose`；Idle→Win(循环) / Lose→LoseLoop] |
| `pugilist_show_home` | `show_home` | 主界面 | 根 → 第 0 个子节点 [Animator，单状态循环]，摆放位置照 110 |
| `pugilist_selecthome` | `selecthome` | 选人 | 根 [Animator，单状态循环]，摆放位置照 110 |

骨架是 3ds Max Biped 命名（`All_Root`(绕 Z -90°) / `Bip001` / …），每骨局部旋转（绑定姿势）照抄模板英雄 110 千岁，骨长是自己的。
动画是 110 的原版 clip 转换来的："只搬旋转"——保留全部旋转曲线，`Bip001` 的位置乘骨盆高度比 k，`Prop1/Prop2` 与 `All_Root` 的位置原样保留，
其余位置（= 110 的 Q 版骨长）和全部缩放丢掉（依据见 `modkit/dev/build/research_shell/body/NOTES.md`）。

队友 controller：原版队友 controller 的 31 个参数（名字 / 类型 / 默认值照抄，`WeaponType` 默认 1201，`IsAlive` 默认 true），两层：
- `GunPose`：`Pistol`（默认）/ `AR` / `SwordMove`，各是 `MoveDirX`/`MoveDirY` 的 2D 混合树（跑 F/R/B/L + 站立，位置照 110）；AnyState 按 `WeaponType` 切换（1201 手枪、1001 步枪、>1600 近战；弓 1505/1510/1516、矛 1213 没转换专用动作，用 AR）。
- `All Override_Die`：`null` → `down`（`IsAlive` 为否）→ `dying`（循环）⇄ `crawl`（`IsMove`，四向混合树）→ `ReliveHelp`（`IsAlive` 为是）→ `null`；`Rescuing` → 救人 start/loop/end。转换时长、exit time、Write Defaults 照 110_teammate。

两个版本，同一套构建脚本、同名预制体，只有身体网格不同：

| 版本 | 身体 | 产物 | 入库 |
|---|---|---|---|
| 基础版 | `body_mannequin.py` 生成的原创简易人偶：各骨刚性绑定的方块，深灰 + 橙色；骨长是手写的通用 1.8 m 人体比例 | `assets/pugilist/pugilist_body_basic.bundle` | 是 |
| Y Bot 版 | mixamo 的 Y Bot 改绑到同一套 Biped 骨架（`bl_ybot_rebind.py`） | `assets/pugilist/body/pugilist_ybot.bundle` | 否 |

## 重建

```
tools/build_body.sh --basic
tools/build_body.sh --ybot "<下载的 Y Bot.fbx>"
```

选项：`--hero-sid N`（`AniHeroRandomStateCtrl` 的 actionSID，默认 0；我们的 `_body` controller 默认状态就是待机，这一项只是占位）、`--no-render`、`--skip-unity`。

需要：
- 本地游戏资源包索引（`python3 modkit/assets/gfassets.py index`）与 UnityPy：clip 与模板骨架从本地游戏文件读，每次重建现转；
- Blender（Y Bot 版改绑与预览渲染）；
- 装了 Unity 2018.4.36f1 的 Windows 机：默认 ssh 主机 `CFT-Win`、G 盘共享挂在 `/Volumes/192.168.100.249`、工程副本 `G:\gfmod_unity\hero_body_proj`、任务目录 `G:\gfmod_build\pugilist_body_<版本>`。
  用环境变量 `GFMOD_UNITY_HOST` / `GFMOD_UNITY_SMB` / `GFMOD_UNITY_WIN` / `GFMOD_UNITY_EXE` / `GFMOD_BODY_PROJ` 改。

步骤（脚本里依次做）：
1. `python3 -m gfassets.herobody template` → `modkit/dev/build/pugilist_body/template.json`：110 的骨架（`All_Root` 及以下 61 个 `Bip001*` 节点的局部变换）、骨盆高度、5 种预制体的摆放（根 / Animator 节点变换、层、tag）。
2. 身体规格目录 `modkit/dev/build/pugilist_body/<版本>/spec/`（格式见 `bodyspec.py`）：`body.json`（骨架局部 TRS、网格元信息、材质）、`mesh.bin`、贴图、`layout.json`。
3. `python3 -m gfassets.herobody clips` → `spec/clips/*.anim` 与 `manifest.json`（29 个 clip：手枪 / 步枪 / 近战的站立与四向跑、倒地 / 濒死 / 爬 / 起身 / 救人、结算 win / lose / lose 循环、大厅待机）。
4. 同步 Unity 工程与规格目录到 Windows 机，跑 `-executeMethod GFModHeroBodyBuild.Run -gfmodBodySpec … -gfmodOut … -gfmodName …`（`modkit/unity/GFModAssets/Assets/Editor/GFModHeroBodyBuild.cs`）：
   按规格建 Transform 树、网格（bindpose 在 Unity 里由骨骼世界矩阵求逆）、材质（替身 shader `Lightweight Render Pipeline/M1/Character`，打包时丢弃，加载器按名字换回）、5 个 controller、generic Avatar、5 个预制体，打包。
   生成物在工程的 `Assets/GFModHeroBodyGen/`（每次重建；只该出现在 Windows 上的工程副本里）。工程的 `ProjectSettings/TagManager.asset` 带游戏的整份 tag 列表，"Third person" 才会是 20022。
5. `python3 -m gfassets.herocheck_body <包> pugilist`：离线核对（`check_body_prefab`）。
6. `body_preview.py`：从包里读骨架、网格、bindpose 与 clip，按 clip 摆姿势做蒙皮，Blender 渲正面 / 侧面（开背面剔除），拼成
   `modkit/dev/build/pugilist_body/renders/<版本>_stand.png`（绑定姿势 + 持枪站立）与 `<版本>_poses.png`（跑、倒地、濒死、爬、救人、待机、结算）。

图标：`python3 tools/make_icons.py`（Pillow，原创，拳套剪影）→ `assets/pugilist/icons/`。

## 为什么 Y Bot 版不入库

Y Bot 是 Adobe Mixamo 的第三方素材。它可以用在作品里，但不能把模型本身（包括转换后的网格、打进资源包的网格）当素材再分发。
所以仓库里只放转换脚本：使用者自己从 Mixamo 下载 Y Bot（FBX），本地跑 `build_body.sh --ybot` 生成 `assets/pugilist/body/pugilist_ybot.bundle`；
`body/` 目录不入库，模型目录里这个包登记为 `optional`，不存在就只用基础版。读 FBX 时按不可信数据处理：先拷进工作目录，Blender 用 `-b --factory-startup` 打开。
基础版人偶不从 Y Bot 派生任何数据（骨长是手写的），只用了模板 110 的骨骼局部朝向。

## 已知问题

- 跑步是 110 原版的"弹跳跑"：原版 clip 里跑步周期中段双脚离地约 0.24（110 自身尺寸），按 k≈2.4 放大后约 0.55 m。原版英雄本身就这样，不是转换造成的。
- `Bip001` 的水平位置也按 k 放大：110 的持枪站姿骨盆在根后方约 0.23（110 自身尺寸），我们的在根后方约 0.55 m（整个身体的包围盒中心约 0.4 m）；大厅待机的包围盒中心在 x、z 上各偏约 0.2–0.27 m。整体比例自洽，但和 CapsuleCollider / 名字标记的相对位置比原版偏得多；要收回来可以只放大 `Bip001` 相对一个固定锚点的偏移（锚点怎么定需要再定：各 clip 的水平偏移并不一致，站立 -0.23、近战 / 爬 0、濒死 -0.5）。
- 材质只带 `_MainTex`（色块贴图）和 `_Color`：Unity 只保存替身 shader 声明过的属性，描边等 `M1/Character` 的其它属性在游戏里取真 shader 的默认值。
- 结算 clip 用 `All_Root` 把角色摆到结算场景里的位置（照 110）；身高 1.8 m 比 110 高，镜头构图可能切到头。
- 没挂 AimIK（瞄准时不扭脊柱）；没有原版的第二渲染器 `_Alpha`（`M1/Depth`，穿墙描边），工程里没有它的替身 shader。
- clip 的事件（脚步声等）丢掉了：接收函数在原版预制体的其它组件上（MAEvent 等），新预制体没有时会报 "no receiver"。
- 弓 / 矛没有专用的移动动作（用 AR 的）；开火后坐、换弹、跳跃、近战 / 弓 / 矛的攻击层没做。
- 没在游戏里看过；结构按 IDA 里确认过的查找规则与 110 原版预制体对齐，离线核对通过。
