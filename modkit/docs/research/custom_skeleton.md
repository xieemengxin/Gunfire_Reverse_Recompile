# 调研：mod 英雄完全使用自定义骨骼

> **状态（2026-12-01）：方案不采用。** 按本调研做过的实现（构建期自动改绑、第三人称保留作者骨架、第一人称运行时重定向与双臂 IK，加载器 0.5.0 的 `hand_rig`）只离线通过、未实机，已整体移除。
> 平台只收按游戏骨架绑定的模型：第三人称全身一套、第一人称双臂一套，要求见 [modeling_requirements.md](../modeling_requirements.md)。
> 本文只作为游戏机制的依据保留（挂手入口、武器骨架、第三人称挂点、握持表、当前二进制复核）；第 6–10 节的方案与计划不再执行。

日期 2026-11-30。只读调研：IDA（`reverse_bin/GameAssembly.dll.i64`，地址是 IDA 里的 VA）、Il2CppDumper 的 `dump.cs` / `stringliteral.json`（`modkit/dev/build/stubs/work/dump/`）、
本地资源缓存（`modkit/dev/build/assets/cache/`，UnityPy 离线读）、仓库现有文档与工具。**没进游戏、没用测试机。**

以上是初版调研范围。**初版 IDA 库与 dump 不是同一版二进制**，正文旧 VA 不能直接用于测试机；2026-11-30 补做了测试机原文件的只读哈希核对和当前入口对照，见第 13 节。这不是刚发生更新的证据；已有 `character_shader_interface.md` 第 3 节也注明过两个来源版本不同。尚未实机游玩验证。

标注：**[IDA]** 反编译 / 反汇编看到的；**[资源]** 离线读游戏资源包得到的；**[dump]** `dump.cs` 里的保留方法；**[推断]** 没有直接证据的推理；**[待实机]** 必须进游戏确认。

用户的问题："不能完全使用自己自定义的骨骼吗？持枪是游戏自己映射的骨骼脚本对吧。"——对：持枪时是游戏脚本按**骨骼名字**把英雄手臂网格重新绑到武器预制体自带的那副手臂骨架上。
下面先给结论，再给依据与方案。

---

## 0. 结论

**能做到"作者用自己的骨架"（任意骨数、命名、比例）。第三人称全部在构建期完成（重定向 + 生成挂点，加载器不用改）；第一人称需要加载器在运行时接管挂手并每帧做姿态重定向 + IK。** 无法绕过的限制：

1. **持枪动作的来源只有模板骨架。** 武器动作只驱动武器预制体里的 68 根 Biped 骨（`<武器>_Right|_Left/Home/Bip001`），而且每个 clip 都把手臂骨的位置 / 缩放写死成模板值。
   作者骨架在持枪时只能"跟随"模板：作者的手钉在模板手的位置（可加偏移），胳膊长短差由 IK 吸收，手指跟着模板的 4 根手指（模板**没有小指**，作者的小指只能跟无名指或保持静止）。
   作者多出来的骨（袖子、护甲、飘带）没有持枪动作，只能静止、跟父骨走或由弹簧物理驱动。
2. **第一人称的模板骨架是放大约 1.7–1.8 倍的人体**（上臂 0.552 m、前臂 0.448 m、手掌到中指尖约 0.32 m，`ref_hand101/skeleton.json`）。真人比例的作者骨架（臂长约 0.55 m）从模板肩膀够不到模板手腕。
   作者骨架必须**整体等比缩放到模板臂长**（构建期自动算），保留的只是比例差（上臂 / 前臂 / 手掌之比），不是绝对尺寸。
3. **渲染器包围盒不能在运行时改。** 游戏裁掉了 `SkinnedMeshRenderer.localBounds` 与 `updateWhenOffscreen` 的 setter / getter（[dump] 只留了 quality / rootBone / bones / sharedMesh / skinnedMotionVectors / BakeMesh）。
   复用武器上原有的手臂渲染器时，包围盒是模板手臂的（以模板手骨为根）；作者手臂比模板大很多时有被视锥剔除的风险。要么让作者的网格不超出这个范围，要么改用自带包围盒的渲染器（代价见 6.2）。
4. **游戏有多处代码按 Biped 名字找节点**：第一人称武器上的 `hero_fpp_101_A_L`（双持关左手）、`Bip001 L/R Finger0`（挂特效）；第三人称**必需** `Bip001 Prop1 / Prop2 / Head / Bip001` 四个（武器挂点，缺了枪不显示或掉到场景根）、根的直接子节点 `TeamIcon`（名牌，缺了可能空引用）、`AnimCtrl.Center` 字段（为空每帧空引用）。
   作者骨架不叫这些名字时，由平台构建期生成同名空节点挂到对应骨上（必须打包时就在预制体里：查找结果连"找不到"也缓存），挂点朝向照抄模板英雄；第一人称武器上则复用原节点。除此之外，**没有代码依赖骨骼名字、骨数或 `GetBoneTransform`**（第 5 节）。
5. **原版的"通用"技能手状态**（`Throw`、`SKill`、`52009_charge / 52009_shoot`，由部分原版武器动作与 S8 赛季技能对技能手 Animator 设 Trigger）在 mod 的技能手 controller 里不存在——这与是否自定义骨架无关，现状就不播；自定义骨架方案可以在构建期把 101 的这几个 clip 重定向到作者骨架补上。
6. 第一人称的方案依赖每帧执行顺序（武器 Animator 之后、蒙皮之前），**不能放在渲染回调里**（见 6.4），只能放 LateUpdate；LateUpdate 之间的先后不可控，所以若有原版脚本在 LateUpdate 里改模板手臂骨，那一帧会差一帧（[待实机]，目前没找到这样的脚本）。

推荐路线（第 10 节）：先做**共用的骨骼映射与构建期工具**（第 0 阶段），再做**构建期自动改绑**（第 1 阶段：作者给任意骨架，工具自动改绑 / 重定向成现有格式，加载器不改，立刻能用，但第一人称比例被压成模板的），
然后**第三人称完全自定义骨架**（第 2 阶段：构建期重定向 + 挂点，加载器不改），最后**第一人称运行时重定向**（第 3 阶段：加载器接管 `ChangeHandSkin`，每帧解算）。

---

## 1. 现状（一句话版）

- 第一人称技能手（`modeldata.HandModelFile`）：作者必须用原版 101 技能手的 68 根 `Bip001…` 骨，名字 / 层级 / 静止关节与模板一致（构建 2 mm 核对），手臂骨只转不移不缩放（`hero_animation.md` 1.2、`hero_from_scratch.md` 第 8 节）。
- 第三人称（队友 / 展示）：改绑到照抄 110 的 61 节点 Biped 骨架，动作从 110 只搬旋转（`README_body.md`、`bl_ybot_rebind.py` 的 Mixamo 对应表）。

---

## 2. 第一人称：挂手的全部入口

`HeroHandSkinCtrl` 是静态类（[dump] `dump.cs:933042`），全局字段：`HeroHandTrans`（技能手实例）、`herohandleftsmr / herohandrightsmr`（技能手里的 `hero_fpp_<N>_A_L/R` 两个 SMR）、
`HeroHandMat`（技能手根上的 `MaterialCtrl`）、`HeroHandCL`（`SkillHandController`）、`InstallationHand`、`SeasonHand`、`weaponbondsList`（临时骨骼表）。字段偏移 [IDA] `HeroHandSkinCtrl_StaticFields`：0x30 HeroHandMat、0x38 HeroHandTrans、0x40 InstallationHand、0x48 SeasonHand、0x50 HeroHandCL、0x58 rightsmr、0x60 leftsmr、0x68 weaponbondsList。

### 2.1 真正"换骨骼"的只有一个函数：`ChangeHandSkin`

| 函数 | 地址 | 做了什么 |
|---|---|---|
| `ChangeHandSkin(int shape, Transform weapontrans, Transform[] rbones, SkinnedMeshRenderer _handskin, string _Handpath)` | 0x1817c6710 | `target = GetHandSkinned(shape, weapontrans, _Handpath)`（`weapontrans.Find(_Handpath)` 上的 SMR）；对源 SMR `_handskin.bones` 的每根骨，在 `rbones` 里**按名字**找第一个同名 Transform，找到才加进表（找不到的跳过，数组变短、与 bindposes 错位）；然后 `target.bones = 表`、`target.sharedMaterials = _handskin.materials`（**源的实例化材质**，技能手与武器手共用同一批材质实例）、`target.sharedMesh = _handskin.sharedMesh`。**不改 rootBone、bounds、层、不克隆网格、不动 bindpose**（bindpose 在网格里，用源网格自带的）。 |
| `GetHandSkinned` | 0x1817c6e80 | `weapontrans.Find(path).GetComponent<SkinnedMeshRenderer>()`，没有就报错返回 null。 |

全游戏只有 `ChangeHandSkin` 写 `SkinnedMeshRenderer.bones`（[IDA] `set_bones` 的调用者只有它和两个网格简化库），也只有它在玩法代码里写 `sharedMesh`。所以**接管这一个函数就接管了全部挂手**。

### 2.2 它的三个调用方（= 全部挂手入口）

| 入口 | 地址 | 调用链与时机 | 目标对象 |
|---|---|---|---|
| **武器手** `ChangeWeaponHand(shape, weapontrans, matCtrl)` | 0x1817c6b00 | `OC1stPlayer.PropDescChange`（0x180e261a0）新建 `Weapon`、`Weapon.SetWeaponAniTrans` 之后调 `ChangeHeroHand(weapon)`（0x1817c6960，调用点 0x180e26927）→ 对 `MainWeapon`（`_Right`）与 `DeputyWeapon`（`_Left`，有才有）各调一次。`PropDescChange` 的调用者：`OC1stPlayer.BornView`（出生 / 复活 / 进关）、`OC1stPlayer.PropChange`（背包武器变化：捡枪、丢枪、换枪、买枪）。只给**新建**的武器挂手，背包里没变的武器保留。 | `weapontrans.Find("Home/Bip001")`（没有就报 `{0} {1} 不存在Home/Bip001,请检查`）；`rbones = Home/Bip001.GetComponentsInChildren<Transform>()`；`ChangeHandSkin(…, leftsmr, "Home/hero_fpp_101_A_L")`、`(…, rightsmr, "Home/hero_fpp_101_A_R")`；之后 `matCtrl.AddRenderedByOne(leftsmr.gameObject)`、`(rightsmr.gameObject)`——把**技能手 SMR 的实例材质**加进武器 `MaterialCtrl.matList`（shader 在白名单里才加，并按 matList[0] 的 alpha 设 `_Color.a`），武器的透明 / 隐身 / 边缘光效果因此也作用到手上。 |
| ↳ 同一处还做 | 0x1817c6960 | `ChangeHeroHand` 最后：`MainWeapon` 上有 `WeaponSkillHand` 组件时 `WeaponSkillHand.ChangeSkillHand(Game.Utility.CreateTexture(ModelData.Path))`（0x18140bf50）：把这把武器上额外的"手形"部件（`skillMats` 列表里的 SMR）的 `_MainTex` 换成英雄手的贴图；贴图为空时取武器手 SMR（`leftHandMat` / `rightHandMat`）当前材质的 `_MainTex`。 | 武器自带的 SMR |
| ↳ 随后 | 0x180e27810 / 0x180e27a40 | `PropDescChange` 里紧接着 `RefreshWeaponHandOverrideMaterial(weapon)` / `RefreshWeaponOverrideMaterial(weapon)`：遍历武器 `MatCtrl.rdList`，**名字以 `hero_fpp_` 开头**的渲染器套"手"的覆盖材质（`OCMat.GetOverrideMaterials(1)`），其余套武器的。 | 武器 `MaterialCtrl.rdList` |
| **装置手** `InitInstallationHand(path)` | 0x1817c7140 | `HeroHandSkinCtrl.Init` 末尾（路径 `InstallationMgr.Get1stPlayerHandPath(HeroID)`）与 `TryInitInstallationHand`（0x1817c8070，`InstallationLogic1st.Init / InitHand` 调）；**只在 `InstallationHand` 还不存在时**实例化、挂到主相机下、`ChangeHandSkin(0, InstallationHand, 全部子 Transform, leftsmr, "hero_fpp_101_A_L")` 与 R。 | 装置（可操控的机关 / 载具，`OCDeviceBase.TryToFly` 用 `InstallationHand` 当飞行目标）的第一人称手 |
| **赛季手** `InitSeasonHand()` | 0x1817c7430 | `HeroHandSkinCtrl.Init` 末尾；只在 `SeasonHand` 不存在时实例化 `Res/Effects/Prefabs/Season/S8/seasonhand`（[dump] 常量 `SEASONHANDPATH`）、挂到主相机下、同样 `ChangeHandSkin(…, "hero_fpp_101_A_L/R")`。 | S8 赛季技能用的第一人称手（`SkillFunction.GetSkillTar` 目标类型 13） |

`HeroHandSkinCtrl.Init`（0x1817c76e0，`StartHero` ← `HeroCtrlMgr.SetHeroCtrl`，每次建本地英雄 = 进局 / 换关）本身**不换骨骼**：实例化 `HandModelFile` 为 `HeroHandTrans`、挂到主相机下；
`HeroHandMat = GetComponent<MaterialCtrl>`、`HeroHandCL = GetComponent<SkillHandController>`；在实例的**直接子节点**里 `Find` `hero_fpp_<N>_A_L/R`（N：SID 201 → 102，205 或 0 → 101，其它 → `herodata.Career`）取 SMR；
`HandSkinModelFile` 不同于 `HandModelFile` 且上一步没取到时，另实例化它当网格来源（mod 英雄两者相同，不走）。

### 2.3 不换骨骼、但会动到手的入口

| 时机 | 地址 | 对手做了什么 |
|---|---|---|
| 切枪 | `OC1stPlayer.PropCurWeaponChange` 0x180e24af0 → `HeroMotionCtrl.SetCurWeapon / SwitchCurWeapon / HideWeaponImmedia`（0x1817caca0 / 0x1817ca210 / 0x1817ca140） | 只切武器对象的显隐与武器 Animator 的收 / 拔动作。每把武器的手在创建时已经挂好，**切枪不重新挂手**。 |
| 开镜 / 机瞄、换弹、开火、冲刺 | `HeroMotion.CurWeaponSign`、`CurReloadState`、`CurWeaponZoom`、`WeaponMotionCtrl` 等 | 武器 Animator 状态 + 程序化晃动（`WeaponMotionCtrl.LateUpdate` 0x181403a90、`WeaponFollowCamera.LateUpdate` 0x1813fb810、`WeaponFollowHero.LateUpdate` 0x1813fc0f0、`WeaponFovFollowCtrl.LateUpdate` 0x1813fceb0）改的是武器根 / 父节点，不改手骨。没有检视动作（字符串表里没有 Inspect 一类）。 |
| 双持 | `HeroMotion.CurDoubleHold.HideLeftHand / ShowLeftHand`（0x1817b3510 / 0x1817b3fe0） | 在另一把武器（`OpWeaponTrans`）下 `GOUtility.GetTransformByName("hero_fpp_101_A_L")` → `SetActive(false/true)`：**按名字关掉左手渲染器节点**。另有 `PlayPullOutLeftHandAni / PlayPutDownLeftHandAni`（武器 Animator 的 `PullOutLeftHand / PutDownLeftHand`）。 |
| 投掷 / 部分武器动作 / 赛季技能 | `CActionBase.Animator_SetTrigger(skill, "Throw", 4, …)`（例 `SkillBolt.CAction1409.Action` 0x1815f0270，另有 1410 / 1412 / 1414 / 12031）、`CAction52009`（0x1826f6220，`52009_charge / 52009_shoot`）、`SKill`（多个原版英雄 Cartoon） | 目标类型 4 = `GetHeroHandTran(true)`：第三人称模型显示时是它，否则是**技能手**。对技能手 Animator 设 Trigger；mod 技能手的 controller 没有这些参数 / 状态就不播（Animator 只记警告）。 |
| 技能（平台 `weapon_down / weapon_up`、形态进出） | `ModSkills.cs` → `CActionBase.AllWeaponDown / AllWeaponUp` | 只收 / 拔武器；技能手的动作由 `hand_anim`（加载器 CrossFade）切。**不重新挂手。** |
| 死亡 / 复活 / 换关 | `HeroCtrlMgr.SetHeroCtrl` → `StartHero` → `Init`；`BornView` → `PropDescChange` | 技能手重新实例化；武器按背包重建（新建的才挂手）。`ClearHero`（0x1817c6de0）只清 `HeroHandTrans / HeroHandCL` 等引用，**不清 `SeasonHand` / `InstallationHand`**（它们只在不存在时才创建与挂手）。 |
| 材质 | `OC1stPlayer.RefreshSkillHandOverrideMaterial`（0x180e27350）、`SetTransparent`（0x180e286b0）、Bolt `CBehaviorAction.Enable/DisableFresnelAnimation / StateShaderEffect / MatListEdgeLight` | 作用于 `HeroHandMat`（技能手的 `MaterialCtrl`）与武器的 `MaterialCtrl`。 |

结论：骨骼层面的接管点只有 `ChangeHandSkin` 一个；渲染器层面还要照顾三处按名字的约定——武器上的节点名 `Home/hero_fpp_101_A_L/R`（双持隐藏、覆盖材质前缀 `hero_fpp_`）、`MaterialCtrl` 的材质列表、`WeaponSkillHand` 的 SMR 引用。

---

## 3. 武器骨架（资源）

[资源] 只读本地缓存（`modkit/dev/build/assets/cache`），覆盖 13 把 Biped 武器：1002、1101、1105、1201、1202、1214、1306、1404、1410、1412、1601、1602、1603（26 个 `_Right / _Left`）。
缓存里没有 1001 / 1005 / 1301 的 controller 与 Avatar；**1001、1301 的 `Home` 下不是 Biped（`FullBodyIK / Left_Shoulder…`，没有 `Bip001`）**，1005 没有 `Home`——这几把 `ChangeWeaponHand` 找不到 `Home/Bip001` 直接报错返回，不挂英雄手（原版也如此，显示预制体自带的手）。
普查脚本与逐把数值在调研时的临时目录，没有入库；要复现用 `research_shell/arm_test/weapon_check.py` 的读法。

### 3.1 预制体结构

- 根 `<N>`：`MaterialCtrl`（`renderList` 每把都含 `hero_fpp_101_A_L/R` 两个节点，例 1202：`[hero_fpp_101_A_L, hero_fpp_101_A_R, weapon_pistol_1]`）、`CameraSettingByGun`。
- `<N>_Right`（主手）/ `<N>_Left`（副手，双持用；1202、1601–1603 上默认 inactive）：`WeaponNormalCtrl`、`WeaponMotionCtrl`、`Animator`、`AnimCtrl`。
  Animator 全部：Generic Avatar（`<N>_PoseAvatar`，79–183 节点，以 `Home` 为根）、`cullingMode = AlwaysAnimate`、`updateMode = Normal`、无根运动、没有 Optimize（`hasTransformHierarchy = 1`）。
  controller 多为 `1202` / `1205` / `1202_dw` 的 Override；**没有切入切出、冲刺、开镜、检视状态**（这些是程序化的，2.3）。
- `Home` 是相机空间的武器原点（`WeaponNormalCtrl.PositionOffset = −Home.localPosition`，头骨在 `Home` 原点正下方）[推断]。
- `Home/Bip001`：26 侧里 25 侧恰好是 `WEAPON_FPP_BONES` 的 68 根、顺序一致（1214_Left 缺 11 根 `*Nub`）。层级要点：Clavicle 的父是 Neck，UpArmTwist 的父是 Clavicle，ForeTwist 的父是 UpperArm，**`Prop1 / Prop2` 的父是 `Bip001` 根**（第一人称，不在手上）。
  `Bip001` 在 `Home` 下位置 (0, −1.22…−1.43, 0)，朝向是标准 Biped 朝向再绕 Y 偏航 0° / 30°（1201、1202、1306）/ 50.4°（1002），**肩的位置因武器而异**（右肩站姿 (0.39…0.51, −0.24…−0.45, −0.32…0.17)）。
- **没有任何节点挂在手骨、手指骨、前臂骨下**。武器骨链（`<N>_Bone001…`、`1102_Bone007`）、弹匣、`muzzle`（下挂 `FireLight`）都是 `Home` 的子节点、独立打帧跟手。
  近战 1601 的刀链挂在 `Bip001 Prop1` 下，1601–1603 的刀光特效组挂在 `Bip001` 根下。没有握把 / IK 目标一类的挂点。
- `Home/hero_fpp_101_A_L/R`：第 8 层、`enabled = 1`、`updateWhenOffscreen = 0`、rootBone `Bip001 L|R Hand`、各 17 根骨；**骨骼顺序因武器、因侧而不同**（所以原版只能按名字映射）；
  `localBounds` 中心约 (0.09–0.37, −0.18–0.37, ±0.03–0.31)、半径约 (0.38–0.71, 0.16–0.47, 0.17–0.45)；多数枪网格为空、运行时由 `ChangeHandSkin` 填；1410 两侧手臂节点 inactive。
  1602 另有两个手臂形状的特效 SMR `hero_fpp_101_A_R001/R002`（自己的 rootBone，平时 inactive，网格是预置的，不走英雄手）。

### 3.2 武器 clip

- 每个播放的 clip 都给 68 根骨打了位置 + 旋转 + 缩放曲线。**手臂骨（Clavicle 以下，含扭转骨与手指）的位置 / 缩放曲线全部是常量，值等于 101 标准骨长与 ±1**（位置差 ≤ 5e-5 m）；
  预制体静止骨长不同的（1202_Left、1410：上臂 0.463 / 前臂 0.406）也被 clip 写回标准值；**没有 clip 改手臂骨长，换弹也不改**。手臂骨只变旋转。
- `Bip001` 根：枪的 clip 里位置 / 旋转都是常量；近战会动（1601 攻击位移最大 0.39 m，1602 `skill_03_loop` 0.92 m）。`Prop1 / Prop2` 自由打帧（离静止最远 1.37 m）。
- 绑在 `hero_fpp_101_A_L/R` 上的曲线：**没有**渲染开关、没有材质属性；只有 1601、1602 给 `hero_fpp_101_A_R` 节点打了 ≤ 7 mm 的位置曲线（复用原节点时照样生效，无害）。
- 动画事件：70 个武器 clip 共 3 个事件（1214 的消融开关、1602 的 `OnceAnimStart`），**没有任何事件参数是骨骼名或挂点名**；音效、抛壳、特效不走动画事件。

### 3.3 手腕位置与伸展比（模板 IK 余量）

伸展比 = |手腕 − 上臂关节| / 1.0003 m（模板上臂 + 前臂），`Home` 空间逐帧，只统计手在画面附近的帧：

| 类别 | 帧数 | p50 | p90 | p99 | 最大 | > 0.95 的帧 | > 0.98 的帧 |
|---|---|---|---|---|---|---|---|
| 枪 | 3012 | 0.890 | 0.963 | 0.965 | 1.000 | 18.9% | 0.3% |
| 近战 | 1989 | 0.856 | 0.965 | 1.000 | 1.000 | 31.9% | 7.1% |

枪的站姿 / 开火最大约 0.97，超过 0.98 只在换弹过渡帧；近战挥砍常常完全伸直。藏起的那只手下垂伸直（0.994–0.996）。
枪里右手与武器根骨基本刚性（≤ 2 cm，开火时转 5–13°）；近战本身就有 ≤ 11 cm、≤ 79° 的相对漂移。

**含义**：作者手臂按 7.1 等比缩放到模板臂长（上臂 + 前臂 = 1.0 m）后，可达性与模板相同；若不缩放（或作者故意要短手臂），枪的可见姿态需要总长 ≥ 模板的 0.97 倍，近战挥砍必然够不着（需要允许拉伸或接受脱手）。
接近伸直时肘的方向不稳定，用模板的肘铰链轴定平面（6.3）。

### 3.4 原版技能手的旁证

- 101 / 102 / 110 / 112 / 114 / 116 / 117 / 118 / 119 / 121 / 103 的技能手都是同一副 68 骨（112、121、103 有增删），根上 Animator + `SkillHandController` + `MaterialCtrl`；
  多个英雄有挂在 Forearm / ForeTwist1 / Hand 上的武器骨、剑骨、特效节点（例 114 的剑骨挂 L Hand、112 的 `bone00 / bone09` 链挂 Forearm）——作者自己的技能手可以同样把道具挂在自己的骨上，与平台无关。
- 技能手 clip 的手臂骨位置 / 缩放同样是常量，等于该技能手自己的骨长。
- **先例**：118 的手臂（`118_weaponhands`）骨长与 101 不同（前臂 0.514 对 0.448），持枪时照样被 101 骨长的武器骨架按名字驱动——原版自己就容忍约 6 cm 的骨长错配。IDA 已证实 `ChangeHandSkin` 只是按名字重绑（2.1），所以这个先例成立：网格按自己的 bindpose 蒙在不同长度的骨上，表现为前臂略被压缩。

---

## 4. 手部的其它用途

| 用途 | 位置 | 依赖什么 | 自定义骨架的影响 |
|---|---|---|---|
| 技能 / 武器特效的挂载目标 | `SkillBolt.SkillFunction.GetSkillTar`（0x1816ef000）：目标类型 2 / 9 = 当前武器（`GetCurWeaponTran`）、10 = `GetCurOtherShowWeapon`、**4 = `GetHeroHandTran(true)`（第三人称模型显示时是它，否则技能手 `HeroHandTrans`，0x180e24160）**、8 = `InstallationHand`、13 = `SeasonHand`、1 = 受击者、3 = 英雄根 | 之后各 Cartoon / CAction 常在目标下按 Biped 名找骨（`Bip001 R Hand`、`Finger`、`Forearm`、`Prop1/2`…） | 武器 / 装置 / 赛季目标下找到的是模板骨（仍在、仍被驱动），作者手钉在模板手上，位置大致对；技能手目标下作者骨架没有 Biped 名时找不到——**给技能手生成 Biped 同名挂点**（第 9 节构建期），按名查找就都有落点 |
| 武器手上的常驻特效 | `Weapon.AddHandEffect`（0x180c28500）/ `ShowAllHandEffect`（0x180c29170，`Weapon` 构造时补挂）：`CacheWeaponDynamicDate.hand1stEffectObjLst` 按节点名存特效，`GOUtility.GetTransformByName(weapon.Parent, 名字)` 找父节点；写入方是 Bolt `CBehaviorAction.AddWeaponHandEffect`（0x1810324e0），调用者 `CAction32009 / 32013 / 32014 / 32016 / 32423`（引用 `Bip001 L/R Finger0`） | 武器根下按名字找到的第一个节点 | 克隆骨改名后找到的是模板拇指骨；作者拇指与模板拇指不完全重合时特效偏几厘米。可选：挂手后把这类特效的父节点迁到映射的作者骨（第 4 阶段） |
| 瞄准 / 投掷线起点 | `HeroWarSign.SightLineSign.Start`（0x181234e50）、`ThrowPathSign.Start`（0x181236cc0）、`CustomParabolaSign.Init`（0x18150deb0）读 `HeroHandCL.SimLineStart / SimLineMid / ThrowLineStart / ThrowLineMid` | 技能手根上 `SkillHandController` 的引用 | 作者技能手照旧提供这几个空节点（现状已要求） |
| 材质效果 | `HeroHandMat`（技能手 `MaterialCtrl`）：Bolt 菲涅尔 / 状态 shader / 边缘光、`OC1stPlayer.SetTransparent`、`RefreshSkillHandOverrideMaterial`；武器 `MaterialCtrl`：见 2.2 | 渲染器 / 材质引用 | 复用原节点（6.2）不受影响 |
| 双持隐藏左手 | 2.3 | 节点名 `hero_fpp_101_A_L` | 复用原节点不受影响；**作者左右手必须是两块网格** |
| 技能手动画 | `CActionBase.Animator_SetTrigger(…, 4, …)`：`Throw`、`SKill`、`52009_*` | 技能手 controller 的参数 / 状态 | 与骨架无关；可选构建期补重定向状态（第 0 节第 5 条） |
| 近战判定、投掷物出手点、相机震动、界面世界坐标 | — | 没找到按手骨取位置的客户端代码（近战 / 投掷的判定在逻辑层；字符串表里没有 grip / IK / magazine 一类） | [推断] 无影响；没有逐个核对所有 Bolt 行为 |

`GOUtility.GetTransformByName`（0x181729bf0）按根节点实例号缓存"名字 → Transform"（找不到的 null 也缓存），第一次查时先找直接子节点、再深度优先递归找第一个同名节点；所以**挂在武器下的作者骨架克隆必须改名**，否则可能被当成模板骨找到。

---

## 5. 第三人称

[IDA] 队友的根 = `TeamModelFile` 实例；本机的根 = `Common/HeroNew`，`TPSModel` 是它的直接子节点。大多数查找走 `GOUtility.GetTransformByName`（0x181729bf0）：
先在直接子节点里 `Transform.Find`，再深度优先递归（`GetTransformByNameWithFind` 0x181729a70），找到第一个就停；结果按"根实例号 + 名字"缓存，**找不到的 null 也缓存**（`reFindIfCacheNull = false`）。
所以挂点必须**打包时就在预制体里**，运行时补节点不生效；作者骨架里有同名节点时，深度优先先遇到的胜出。

### 5.1 mod 英雄会走到的按名查找

| 节点 | 谁查（地址） | 方式 | 缺了会怎样 |
|---|---|---|---|
| `Bip001 Prop1` | `OC3rdPlayer.InitTransCom` 0x180e2ea40（→ `RWeaponRoot`）、`SetCurWeapon` 0x180e31120 | 递归 | 主武器第三人称模型留在挂架下、挂架被关，**武器不显示**（不崩） |
| `Bip001 Prop2` | 同上（→ `LWeaponRoot`）、`SetDeputyWeapon` 0x180e31f60 | 递归 | 双持时 `SetParent(武器, null)` 不判空，武器掉到场景根；`SetCopyManLayer` 0x180e30fd0 缺 Prop1 / Prop2 时**空引用**（只在服务端标记 copy man 时，场景未确认） |
| `Bip001` | `InitTransCom`（→ `Bip001Root`）、`SetCurWeapon`、`FakerDeadEventCallBack` 0x180e2e410；近战武器技能 `SkillBolt.Cartoon9601xx / 9602xx`、`CAction9691` 经 `CrtArgMuzzleTransform("Bip001")` 0x181310f20 | 递归 | 外形 1704 的武器挂这里，缺了掉到场景根；队友端 1601–1603 的挥砍特效刷在世界原点（不崩） |
| `Bip001 Head` | `InitTransCom`（→ `HeadRoot`）、`SetCurWeapon`、`SetDeputyWeapon` | 递归 | 武器第三人称预制体的第二个子节点（SpecialModel3rd）挂头上；`SetDeputyWeapon` 不判空，掉到场景根 |
| `TeamIcon` | `NewPlayerManager.AddTeammateName` 0x18136e820 / `AddTeammateSign` 0x18136e980、`UISignManager.AddRelicMarkObject` 0x18124bfa0 | **根的直接子节点** | **必须有**：`UITeamName.Unify_DisplayRealPos` 0x180a56250、`UISignBase.Unify_GetIconWorldPos` 0x181249760 不判空，可能空引用 |
| `AnimCtrl.Center`（组件字段，不是名字） | `OC3rdMove.FaceUpdate` 0x180e29fd0 每帧调 `AnimCtrl.CallThirdPersonIKPos` 0x1814678e0 | 序列化引用 | **为空每帧空引用**（与有没有 AimIK 无关）；`AnimCtrl` 自己不赋值，必须在预制体里指定（指胸骨即可，名字任意） |
| `HookRopeRoot` | `OC3rdMove.InitTransCom` 0x180e2a640、`OC1stPlayer.InitTransCom` 0x180e24340 | 直接子节点 | 退到根（原版 110 也没有） |
| `LookRoot` | `OC3rdMove.InitTransCom`、`SalvationManager.CreateTeamerWatchModel` 0x180b7fe20 | 直接子节点 | 退到根；有它时代码会把它的 localPosition 改写成 (0.7, 2, 0) |
| `CenterPoint` | `NewPlayerObject.CreateModel` 0x181379a30 / `ChangeHeroTpsModel` → `centerPointTrans` | 递归 | 退到根（原版队友本来就没有） |
| `Bip001 Footsteps` | Bolt `CAction1005`（死亡）0x182bd9fb0、`CAction3 / 11`（复活）、79xx 通用 buff，经 `CBehaviorAction.CreateEffect` 0x18103ded0 / `CreateOnceEffect` 0x181040310 | 递归 | 退到 `centerPointTrans`，特效位置差一点 |
| `Bip001 Spine` / `CenterPoint` | 元素状态特效 `ClientStateView.createEffect` 0x181d21f30 | 递归 | 退到 centerPoint |
| `Bip001 Pelvis` → `Body` | 死亡消散 `OCRagdollBase.AddDisappearEffect` 0x181903be0 | 递归 | 都找不到就跳过 |
| 名字以 `_Alpha` 结尾的 SMR | `OC3rdPlayer.InitTransCom`；`OC1stPlayer.InitTransCom` 对 TPSModel | `GetComponentsInChildren<SMR>` 按名字分组 | 没有时透明状态下身体整组消失（已知限制） |

只作用于怪物或原版英雄专属技能、mod 英雄不会走到的：`Mon_Hit_Part`（怪物受击部位）、`OCBodyPart`、`AddWeakness*`、`OCRagdollNormal.AddRagdoll`、`CreateOnceEffect` 目标类型 5（硬取 `Bip001 Head`，只有怪物 3915 的 `CAction79` 用）、`hero/13xx / 14xx` 等原版英雄 Cartoon；引用骨名的 572 个 Bolt 类绝大多数属于这一类。
未确认的一处：`CBehaviorAction.SetAllRootActive` 0x181046ef0 对目标 `Find("All_Root")` 不判空，只被 Bolt 行为 50548 调用，作用对象没查清；若作用于玩家模型，没有 `All_Root` 会空引用、有则被整体开关——最稳的做法是照原版保留一个名为 `All_Root` 的节点作作者骨架的父（见 8.2），作者自己的骨不要再用这个名字。
没有被代码引用的：`LookWarPivot`、`HeadNub`、`Spine1`（只在原版英雄技能里）；玩家没有"受击部位"查找。

### 5.2 第三人称武器挂载

- 路径 `WeaponDefine.Get3rdWeaponPath` 0x1817eac40 → `Res/Characters/{Weapons|WeaponSkins}/{外形}/{外形}_TPP`，与英雄无关；`OC3rdPlayer.PropDescChange` 0x180e2fe00 实例化挂到根下作挂架，第 0 个子节点作 `Weapon3rd`、第 1 个（有的话）作 `SpecialModel3rd`。
- 装备：`Weapon3rd.SetParent(Prop1, false)`（外形 1704 改挂 `Bip001`）→ `animator.Rebind()` → 设 `WeaponType`、`IsDW`；左手 / 双持挂 `Prop2`。**不要求手骨**，只要求这几个挂点。
- 握持调整 `ThirdPlayerWeaponMananger.SetThirdWeaponTran` 0x180f71c20：主武器按 `HeroWeaponConfig[武器 SID]` 列表匹配 `heroID == 英雄 SID`，命中就写局部位置 / 欧拉角 / 缩放；mod 英雄查不到，保持武器预制体里的局部变换。
  字符串键只用于双持 `DoubleWeaponConfig["{武器}_{英雄}_{left|right}"]`（0x180f71650）与 SID 219 / 220 的专用表。**`hero_from_scratch.md` 第 9 节写的"按 `"{武器}_{英雄}"` 查"不准确，应改正。**
- 因为武器保持预制体里的局部变换，**挂点的局部轴朝向必须照抄模板英雄绑定姿势下的朝向**（相对模型根），不能随作者骨的轴走，否则枪是歪的；原版 clip 给 `Prop1 / Prop2` 打的位移曲线（弓、矛、手枪的握持偏移）要转写到生成的挂点上。

### 5.3 Animator 与额外骨

- 第三人称 Animator 全靠参数哈希驱动（`OC3rdMove`：`MoveDirX/Y`、`IsMove`；`OC3rdPlayer`：`WeaponType`、`IsDW`；Bolt 1005：`Die`、`IsAlive`；`AnimCtrl.AniCallBackFunc` 0x181467460 把 clip 事件"参数名_类型"转成 SetX）。
  **没有游戏代码调用 `GetBoneTransform`**（只在 FinalIK 的自动识别里），**没有代码在 LateUpdate 里写骨骼**；`AimIK` 的骨是序列化的对象引用，`AnimCtrl.Start` 0x181469fd0 只设权重与目标点。结论：clip 只按路径绑定，骨架命名不受代码约束（5.1 的名字除外）。
- 额外骨：`GetComponentsInChildren<SkinnedMeshRenderer>`（按 `_Alpha` 分组；Prop1 / Prop2 下的不算身体）、`GetComponentsInChildren<Transform>`（大厅 `CreateTeamHero3DModel` 0x1811c56f0 全设第 9 层）、
  `GetComponentsInChildren<CapsuleCollider>`（死亡时 `DeadView` 0x181904af0 把 `isTrigger` 设为 false——**作者骨上挂的 CapsuleCollider 死后会变实体碰撞**）。`MaterialCtrl.Awake` 只认序列化的 `renderList`，**必须显式列出全部渲染器**。
  每个名字只查一次（有缓存）、换武器时 `Animator.Rebind` 一次：125 根骨的开销可以忽略。
- 展示模型（结算 `ShowModelOnWarEnd` 0x180bc4cd0、大厅、主界面 `PC3DModeTransManager`）没有按骨名查找；clip 事件接收者（`AnimCtrl.AniCallBackFunc`、`MAGameObj.OnCustomTrigger` 0x180834700）不按骨名找东西。

---

## 6. 方案：第一人称运行时重定向

### 6.1 思路与开关

- 只对模型目录声明了自定义骨架（`model.json` 的 `fpp.mode = "retarget"`，第 9 节）的**本地 mod 英雄**启用（`HeroWar.Active?.Model`）。原版英雄、没声明的 mod 英雄一律走原版代码，补丁前缀第一行判断后直接放行。
- 技能手（`HandModelFile`）就是作者自己的预制体：作者骨架 + 作者 Animator + 作者做的状态，`hand_anim` 照旧 CrossFade，**不需要重定向**。
- 需要重定向的只是"原版动作驱动的手"：武器手（每把武器 `_Right` / `_Left` 各一副）、装置手、赛季手。三者都经 `ChangeHandSkin`。

### 6.2 接管 `ChangeHandSkin`：每个模板骨架挂一副作者骨架，复用原渲染器节点

Harmony 前缀（`HeroHandSkinCtrl` 的 private static 方法，签名 `(int, Transform, Transform[], SkinnedMeshRenderer, string)`；调用是原生 `call`，没有被内联，[IDA] 0x1817c6ca4 / 0x1817c6cd5），自定义骨架时返回 false 跳过原版。
补丁能拦到这些原生调用已有实机证据：加载器现有的诊断后缀 `HandSkinDiagPatch`（`HeroWar.cs`）在用户的实机日志（`modkit/dev/build/pugilist_arms/rework/game_logs/LogOutput_latest.log` 第 299–319 行）里依次打出
`InitInstallationHand`（这一关没有装置，没挂手）→ `GetHandSkinned / ChangeHandSkin` ×2 → `InitSeasonHand` → `Init`，进局后 `ChangeHandSkin` ×2 → `ChangeWeaponHand` ×2 → `ChangeHeroHand`（开局武器 1202：主手挂了，副手那次调用没有走到 `ChangeHandSkin`）。

做法：

1. `target = weapontrans.Find(_Handpath).GetComponent<SkinnedMeshRenderer>()`（与 `GetHandSkinned` 相同）。
2. 模板根：`rbones` 里第一个名为 `Bip001` 的 Transform（武器手是 `rbones[0]`；装置 / 赛季手在全部子节点里找）。
3. 作者骨架克隆：每个模板根一份（L / R 两次调用共用），从模型包里的 `fpp_rig` 预制体（构建期生成：作者骨架的静止姿态、已按第 7 节等比缩放）实例化，挂在**模板根的父节点**（武器是 `Home`）下，
   与 `Bip001` 同级；全部节点改名加前缀（如 `gfmod:`），层 8。改名是为了不和 Biped 同名：`GOUtility.GetTransformByName`（0x181729bf0，按根实例号缓存、递归找第一个同名）在武器根下找 `hero_fpp_101_A_L`、`Bip001 R Finger0` 时不能找到克隆。
   克隆不在武器 Animator 的绑定路径里（clip 路径相对 `Home`、都是 `Bip001/...`），不会被武器动作写。
4. **复用武器上的原渲染器节点**（`Home/hero_fpp_101_A_L/R`），只换它的内容：`sharedMesh = _handskin.sharedMesh`、`sharedMaterials = _handskin.materials`（与原版一样共用技能手的实例材质，`MaterialCtrl.AddRenderedByOne` 照旧生效）、
   `bones` = 源 SMR 的骨骼按**相对路径**映射到克隆上的对应节点（克隆就是同一副骨架，路径一一对应，不靠名字）。`rootBone` 不动（仍是模板的 `Bip001 L|R Hand`，见下"包围盒"）。
   这样原版所有按名字 / 按引用的约定都自动成立：双持按名字关左手节点、覆盖材质按 `hero_fpp_` 前缀、`WeaponSkillHand.leftHandMat / rightHandMat`、`MaterialCtrl.rdList` 的显隐原因、`GhostShadow` 的 `BakeMesh`。
5. 登记到驱动表：模板根、克隆根、每侧手臂链与手指的映射（索引）、静止偏移（构建期算好，放在 `client.json` 的英雄模型描述里，见第 9 节）。日志 `GFDIAG hand-rig bind where=<武器/装置/赛季> path=… bones=<n> mapped=<m> missing=<…>`。

模板根销毁（丢枪、换关）时克隆随之销毁；驱动表按 `Pointer` 存、每帧先判 `== null` 剔除。

**包围盒（限制 3）**：武器上的手臂 SMR 的 `localAABB` 是原版资源里的（以模板手骨为根，约等于前臂 + 手的范围），运行时改不了（[dump] `localBounds` / `updateWhenOffscreen` 被裁剪）。
作者的手被钉在模板手上（6.3），所以只要作者手臂网格在"手腕向肘方向约一节前臂、手掌向外一掌"的范围里，包围盒仍然有效；只要包围盒还和视锥相交，整块网格照常画。
超出很多的（巨型拳套、长袖到上臂）有两个退路：
- (a) **作者自带渲染器**：克隆里带作者自己的 SMR（构建期在 Unity 里设 `updateWhenOffscreen = true` 或放大 `localBounds`，这两个是序列化字段，打包时设就行），原节点 `sharedMesh = null`；
  代价是每帧要把原节点的 `activeSelf`（双持关左手）、`Renderer.enabled`（`MaterialCtrl` 的禁用原因）、`sharedMaterials`（覆盖材质）同步过去，且 `WeaponSkillHand`、`GhostShadow` 看到的是空网格。
- (b) rootBone 改指一个专门的空节点并给它放大缩放，借缩放把包围盒撑大（Unity 的 SMR 包围盒随 rootBone 的变换走；蒙皮结果与 rootBone 无关）——**[待实机]**，不确定 2018.4 的实现是否这样，第 3 阶段先验证再定。

### 6.3 每帧解算

**时机**：武器 Animator 写完模板骨之后、`PostLateUpdate` 的蒙皮之前。放在加载器注入组件的 `LateUpdate` 里（现成写法：`NodePins` / `SkillInput` 的注入组件）。
解算全部用"模板骨在它父空间（`Home`）里的姿态"推出"克隆骨在同一空间里的姿态"，克隆与模板同在 `Home` 下，所以别的脚本之后在 LateUpdate 里挪相机、晃武器根（`WeaponMotionCtrl` / `WeaponFollowCamera` / `WeaponFovFollowCtrl` 改的都是武器根与父节点）不影响结果，**与这些 LateUpdate 的先后无关**；
只有"在我们之后又改模板手臂骨本身"的脚本会造成一帧不同步，目前没找到（[待实机] 开火后坐、快速转身时手与枪是否同步）。

只解算 `模板根.activeInHierarchy` 的那几副（当前武器，双持时两副，赛季 / 装置手在用时一副）。

**每侧手臂**（下标 t = 模板当前帧，r = 模板静止，a = 作者；O 是构建期的静止偏移，定义见第 7 节）：

1. 锁骨（映射了才做）：`R_a(clavicle) = R_t(clavicle) · O_clavicle`。
2. 肩对齐：作者上臂关节的位置直接设成模板上臂关节的位置 `S = P_t(UpperArm)`（克隆骨可以平移，蒙皮跟着走；肩在第一人称画面外）。
3. 目标：手腕 `T = P_t(Hand) + R_t(Hand) · offset_pos`（偏移在 `model.json`，缺省 0）。
4. 两段 IK（解析解）：上臂长 a、前臂长 b（作者、已缩放）；`d = clamp(|T − S|, |a − b| + ε, (a + b) · (1 + stretch))`；
   弯曲平面取模板肘关节的铰链轴（Biped 的肘只绕 UpperArm 局部 Z 转，`README_arms.md`「关键约定」）：`n = R_t(Forearm) · Z`，肘点 `E = S + a·(cosα·u + sinα·(n × u))`，`u = (T − S)/|T − S|`，`cosα = (a² + d² − b²)/(2ad)`。
   用模板的铰链轴而不是"模板肘点"定平面，手臂接近伸直时也不会翻肘。[资源] 核对过：缓存里 13 把武器的 344 个"clip × 前臂"按 60 fps 逐帧采样，前臂局部旋转偏离纯 Z 轴的最大角是 0.00°——武器动作里肘确实是纯铰链。
5. 上臂：先拷旋转 `R0 = R_t(UpperArm) · O_upper`（带上模板的扭转），再加一个摆动把作者上臂的骨向 `R0 · axis_upper` 转到 `E − S`。前臂同理（指向 `T − E`）。
   够不着时（`d` 被夹住）手腕离目标 `|T − S| − d`，记 `GFDIAG hand-rig reach-short`（按武器限次）。允许的拉伸 `stretch` 缺省 0.03：超出部分把前臂骨沿骨向平移（网格沿前臂拉长一点），不缩放骨骼。
6. 手：`R_a(Hand) = R_t(Hand) · O_hand · offset_rot`。位置由链条自然落在 T。
7. 扭转骨（作者映射了 `upper_arm_twist` / `lower_arm_twist` 才做）：从前臂到手的绕骨向扭转按比例分（缺省 0.5），与模板的 `ForeTwist` 做法一致。
8. 手指：每节 `R_a = R_t · O`（世界旋转，父骨已经设好）。模板手指：拇指 `Finger0/01/02`、食指 `Finger1x`、中指 `Finger2x`、无名指 `Finger3x`，**没有小指**；
   作者的小指缺省跟无名指的相对弯曲（`little: "ring"`），也可选 `rest`（保持静止）。作者多出来的指节（UE5 的掌骨、Rigify 的 `palm`）不映射，保持静止局部。
9. 没映射的骨一律不动（静止局部姿态，跟父骨走）；作者要它们动就在第 3 阶段之后接弹簧（`DynamicBone` / `SpringBone` 游戏里都有，[dump] `dump.cs:997361` / `1009072`，要补脚本桩，未评估）。

`O`、骨向 `axis_*`、骨长、映射表都由构建期算好写进 `client.json`，加载器只做上面的乘法与 IK。**同一套公式**写一份 C#（加载器）和一份 Python（离线预览 / 构建期核对），两边用同一组测试数据（平台硬规则 10 的做法）。

### 6.4 为什么不放在渲染回调里

`Camera.onPreCull`、`RenderPipeline.beginFrameRendering / beginCameraRendering`（[dump] 都在；LWRP 的 `LightweightRenderPipeline.Render` 0x1834d6180 先调 `BeginFrameRendering` 再逐相机 `BeginCameraRendering`）都在 `PostLateUpdate` 的蒙皮更新之后，
在那里改骨骼，这一帧的蒙皮已经算完，手会比枪慢一帧（[推断]：Unity 2018 的玩家循环里 `PostLateUpdate.UpdateAllSkinnedMeshes` 在 `FinishFrameRendering` 之前）。
另：SRP 下 `Camera.onPreCull` 一般不触发（内置渲染器才发），平台现有的俯视镜头（`SkillPresent.cs` `CameraRig`）用的正是它，**建议实机核对俯视镜头是否生效**，不生效就改挂 `RenderPipeline.beginCameraRendering`（与本方案无关，顺带发现）。

### 6.5 与原版、别的英雄的兼容

- 补丁前缀只在"本局本地英雄是声明了自定义骨架的 mod 英雄"时接管；别的情况原样放行，原版行为不变。
- 队友是别的玩家：第一人称手只有本地英雄有，队友只走第三人称（第 8 节），联机双方各自解算自己的手。
- `SeasonHand` / `InstallationHand` 只在不存在时才创建与挂手（2.2）：本局换成别的英雄后它们可能还挂着上一个英雄的网格——原版也是这样。自定义骨架时，驱动表在 `HeroWar.End` 清空，并把这两副手的 `sharedMesh` 置空（避免留着一副不再被驱动的作者手）。[待实机] 它们跨局是否存活。
- 加载器版本：新增 `model.json` 键与 `client.json` 字段，按平台规则递增 `loader_version` 并登记 `features`（`gfmod-platform-dev`「版本与功能表」）；旧加载器读到会把这个 mod 剔出。

### 6.6 性能

每副在用的骨架每帧：两侧手臂链（锁骨、上臂、前臂、手 + 扭转）约 10 根、手指约 24–30 根；每根读 1–2 次模板变换、写 1–2 次克隆变换，约 150–250 次 interop 调用，加上几十次四元数乘法。
按每次 interop 调用 0.1–0.3 µs 估，**约 20–80 µs / 副**，同时最多 2 副（双持）——不到 0.2 ms。没有托管分配（变换数组在挂手时缓存）。不用 `GetComponentsInChildren` 之类每帧遍历。

### 6.7 用到的引擎 API 与裁剪核对（[dump]，加载器 `StrippedCheck` 会再查）

| API | 状态 | 用途 |
|---|---|---|
| `SkinnedMeshRenderer.bones` get/set、`sharedMesh` get/set、`rootBone` get/set、`BakeMesh` | 在 | 挂手 |
| `SkinnedMeshRenderer.localBounds`、`updateWhenOffscreen` | **裁剪** | 包围盒只能打包时设（6.2 退路 a） |
| `Renderer.enabled` get/set、`sharedMaterials` / `materials` get/set、`bounds` get | 在 | 同步显隐 / 材质（退路 a） |
| `Transform.position / rotation / localPosition / localRotation / localScale` get/set、`Find`、`GetChild`、`childCount`、`SetParent(p, bool)`、`localToWorldMatrix`、`lossyScale` | 在 | 解算 |
| `Transform.SetPositionAndRotation`、`GetPositionAndRotation` | **不在** | 改成分两次设 |
| `Animator.Update(float)`、`Rebind`、`Play / CrossFade(string,…)`、`cullingMode` / `updateMode` set、`GetBoneTransform`、`isHuman`、`speed` | 在 | 技能手 / 离线核对用；方案不需要手动驱动武器 Animator |
| `Animator.CrossFadeInFixedTime` | **裁剪** | （已知，`HandAnim.cs`） |
| `RenderPipeline.add_beginFrameRendering / add_beginCameraRendering` | 在 | 不用于本方案（6.4），可用于诊断 |
| `Application.onBeforeRender`（`add_onBeforeRender`） | **不在**（只剩 `InvokeOnBeforeRender`） | — |
| Unity 内置约束（`ParentConstraint`、`RotationConstraint`、`AimConstraint`…） | **整个类不在** | 不能用约束代替脚本 |
| FinalIK `LimbIK`、`AimIK`、`FullBodyBipedIK`、`IKExecutionOrder` | 在（游戏程序集） | 可选：两段 IK 也可以交给 `LimbIK`，但要补桩、处理执行顺序，不如自己写解析解 |
| `DynamicBone`、`SpringBone` | 在（游戏程序集） | 额外骨的弹簧（以后） |
| `Object.Instantiate(original, parent, bool)`、`Destroy`、`GameObject.SetActive / activeSelf / activeInHierarchy / AddComponent`、`Behaviour.enabled`、`ClassInjector.RegisterTypeInIl2Cpp` | 在 / 已在用 | 克隆、注入组件 |
| `Mesh.bindposes / boneWeights / bounds` get/set | 在 | 方案不需要运行时改网格（改绑都在构建期） |

---

## 7. IK 与比例

### 7.1 先等比缩放，再谈比例差

第一人称模板是放大的人体（[资源] 101 技能手 = 武器 `Home/Bip001`，骨长一致）：

| 段 | 模板长度 | 真人约 | 倍数 |
|---|---|---|---|
| 锁骨 → 上臂关节 | 0.386 m | 0.18 m | — |
| 上臂（UpperArm → Forearm） | 0.552 m | 0.30 m | 1.8 |
| 前臂（Forearm → Hand） | 0.448 m | 0.26 m | 1.7 |
| 手腕 → 中指尖（Finger2 + 21 + 22 + Nub） | 0.32 m | 0.19 m | 1.7 |

所以**构建期按臂长等比缩放作者骨架**：`k = (0.552 + 0.448) / (a₀ + b₀)`（a₀、b₀ 是作者静止姿态的上臂 / 前臂长，两侧取平均）。缩放烘进骨架、网格与作者动作的位置曲线（Unity 导入的 globalScale 或我们自己的转换），运行时节点缩放全是 1。
技能手与武器手用同一个 k，两者在画面里大小一致。`model.json` 可写 `fpp.scale` 覆盖（例如故意要粗短的手臂），构建期给出 k 与缩放后各段长度。

缩放后剩下的是**比例差**：上臂 / 前臂之比不同 → 肘的位置不同（IK 处理）；手掌与手指相对手臂偏大 / 偏小 → 握把处手指穿模或悬空（偏移 / 单独缩放手掌处理，7.4）。

### 7.2 握持位置取哪里

- **取模板手骨（`Bip001 L|R Hand`）的位置与朝向**。理由：武器的握把、扳机、护木、换弹时手上的东西都是按模板手做的动画；游戏代码里没有握把 / IK 目标的约定（字符串表里没有 grip / IK target 一类，只有 1703 的 `Home/weapon_1703_right/position` 这种专用节点），武器上也没有给手用的挂点（第 3 节的资源普查结论）。
- 作者手的"握持点"与模板手的不一定重合（手掌厚度、腕关节在手掌里的位置不同）：`fpp.offsets.<L|R>.pos / rot` 在**模板手骨空间**里加偏移，缺省由构建期按两边手的特征点算一个（作者中指根 / 食指根 / 腕关节三点对模板同样三点做刚体对齐），作者可再微调。
- 不取"武器上的挂点"：没有统一的挂点，且每把武器都要单独配，量太大。

### 7.3 肘部朝向（pole）

- 用模板前臂的铰链轴（Biped 肘只绕 UpperArm 局部 Z 转）定弯曲平面（6.3 第 4 步）：作者的肘总在模板肘所在的那个平面里、朝同一侧弯，手臂接近伸直时也不翻。
- 作者上臂 / 前臂之比与模板不同时，肘在这个平面里前后移动几厘米，画面上基本只看到前臂角度略变。

### 7.4 手指与大幅动作

- 手指拷模板的世界旋转（带静止偏移），所以握拳 / 扣扳机的弯曲程度一致；作者手指比模板长时指尖会陷进枪身。可调：`fpp.hand_fit`：`none`（缺省）/ `scale`（把作者手掌骨按两边"腕 → 中指根"长度比单独缩放，手掌网格跟着缩，指长也随之匹配）/ 每指 `curl` 偏移。
- 换弹（手伸到弹匣、离相机很近）、近战挥砍、投掷：手钉在模板手上，所以手与弹匣 / 刀柄的相对位置正确；风险在作者手臂**比模板粗**时前臂穿进枪身或穿过近裁面（0.1 m）。离线预览（9.4）对每把武器的每个 clip 抽帧查"三角形穿近裁面""手腕到目标距离""手指尖到模板指尖距离"，出联系表。
- 模板手臂骨的位置 / 缩放在武器 clip 里是常量（第 3 节），所以"模板手的位置 = 模板骨链的 FK 结果"，不会出现模板自己拉长手臂的情况，IK 的够得着与否只取决于比例差。

---

## 8. 第三人称：构建期重定向 + 挂点

### 8.1 动画怎么绑定 [资源]

`110_teammate` 根上的 Animator：Generic Avatar（`110_skinAvatar`，148 节点，非人形）、`hasTransformHierarchy = 1`（没 Optimize）、`cullingMode = 1`（CullUpdateTransforms）、无根运动；
63 个 clip 共 22122 条绑定**全是 Transform 路径**（`All_Root/Bip001/…`），没有 muscle 曲线，另有 5 条 MonoBehaviour 曲线绑在根上。所以第三人称 clip 只按路径绑定，骨架叫什么、有几根都可以——只要 clip 是按作者骨架的路径生成的。
平台现在本来就是每个 mod 自己生成 controller 与 clip（`GFModHeroBodyBuild`），换成作者骨架只是换"clip 写给哪副骨架"。

第三人称里 `Bip001 Prop1` 挂在 `R Hand`、`Prop2` 挂在 `L Hand`（与第一人称不同）；根下另有 `TeamIcon`、`LookRoot`、`LookWarPivot`、`effect`。110 的预制体里**没有** `CenterPoint`、`HookRopeRoot`。

### 8.2 要生成的挂点（依据 5.1、5.2）

| 节点 | 挂在作者哪根骨（标准角色） | 朝向 / 位置 | 必需 |
|---|---|---|---|
| `Bip001 Prop1` | `r_hand` | 世界朝向照抄 110 绑定姿势里的 `Prop1`（相对模型根），位置 = 110 的 Prop1 相对右手的偏移按手长比缩放；原版 clip 里 Prop1 的位移曲线转写到这个节点 | 是 |
| `Bip001 Prop2` | `l_hand` | 同上（左手） | 是 |
| `Bip001 Head` | `head` | 照抄 110 的 `Bip001 Head` 朝向 | 是 |
| `Bip001` | `hips` | 照抄 110 的 `Bip001` 朝向（挥砍特效取它的旋转） | 是 |
| `TeamIcon` | 根的直接子节点 | 高度按身高比（110 是 (0, 2, 0)） | 是 |
| `AnimCtrl.Center` 指向 | `chest`（可指生成的 `Bip001 Spine1` 空节点） | — | 是（字段） |
| `All_Root` | 作者骨架根的父节点（根的直接子节点） | 单位变换或作者原根 | 建议（5.1 未确认的 50548） |
| `Bip001 Footsteps` | 骨盆在地面的投影（挂根下，用位置曲线跟骨盆水平位置） | — | 可选，改善死亡 / 复活 / buff 特效位置 |
| `Bip001 Spine`、`Bip001 Pelvis` | `spine`、`hips` | 照抄 110 朝向 | 可选（状态特效、死亡消散） |
| `LookRoot`、`HookRopeRoot`、`CenterPoint` | 根的直接子节点 | 110 的位置按身高比 | 可选（缺了退到根；原版 110 没有后两个） |

注意：作者骨不能与这些名字重名（深度优先先遇到的胜出）；作者骨上**不要挂 `CapsuleCollider`**（死后变实体碰撞）；`MaterialCtrl.renderList` 列全部作者渲染器；需要透明效果时另做 `_Alpha` 渲染器（现状也没有）。

### 8.3 做法

1. **骨架与映射**：作者 FBX / glTF / VRM 读进来（Blender 无界面，`--factory-startup --disable-autoexec`），用第 9 节的映射库得到标准角色 → 作者骨。
2. **静止对齐**：把作者骨架摆成与 110 绑定姿势同骨向（逐骨把"关节 → 子关节"方向转到 110 的方向，手掌法线对齐定扭转），得到每根映射骨的静止偏移 `O`（与第一人称同一个库）。
3. **重定向 29 个 clip 键**：对 110 的每个 clip（现有 `gfassets.herobody` 已能读并采样），逐帧取 110 各骨的世界旋转 → `R_作者 = R_110 · O` → 换成作者骨的局部旋转；
   骨盆位置按腿长比缩放（现有"`Bip001` 位置乘骨盆高度比 k"的推广）；可选踩地修正（`tpp.feet = "plant"`：腿做两段 IK，让脚踝贴住 110 缩放后的脚踝轨迹，减少滑步）。
   作者自己的 clip（`--anim` / `--anim-dir`）照旧可以覆盖任何键，而且可以给任意骨（含额外骨）打帧。
4. **额外骨**：缺省不出曲线（保持静止局部姿态，跟父骨走，Animator 也不为它们花钱）；作者 clip 里有的照用；要飘动的以后接 `DynamicBone`（游戏里有，要补桩，未评估）。
5. **挂点**：按 8.2 生成，**打包时就放进预制体**（`GetTransformByName` 连 null 都缓存，运行时补不生效）。挂点的父是作者骨，但**局部旋转要算成"作者在 110 姿势下时挂点的世界朝向 = 110 对应节点的世界朝向"**：
   武器保持 TPP 预制体里的局部变换（5.2），枪的朝向完全由挂点的轴决定，不能随作者骨轴走。挂点是空节点，不蒙皮；`Prop1 / Prop2` 在原版 clip 里有握持位移曲线，转换时改写到挂点的新路径上，其余挂点不出曲线（跟父骨走）。
6. **其余预制体结构**照现有 `GFModHeroBodyBuild`：根组件（`Animator`、`AnimCtrl` 且 `Center` 必填、`MaterialCtrl` 且 `renderList` 显式列全、`Rigidbody`、`CapsuleCollider` 高度按作者身高）、层 13 / tag "Third person"、`TeamIcon`、5 种预制体的站位（`ROLE_SPECS`，脚点 / 朝向按作者骨算）。
7. **核对**：`herocheck_body` 由"必须有这几根 Biped 骨"改为"8.2 的必需挂点齐全、父骨是映射的那根、朝向与 110 一致；作者骨不与挂点重名；骨上没有 CapsuleCollider；`AnimCtrl.Center` 非空；clip 路径都在作者骨架里"；
   预览联系表照旧，另画一张"第三人称拿枪"（把 1202 / 1002 的 `_TPP` 挂到 Prop1 上）看握持。

加载器：第三人称**不需要新的运行时代码**——5.3 已确认没有代码在运行时按骨名写骨骼、没有 `GetBoneTransform`，clip 与预制体都是构建期产物。


---

## 9. 工具链与声明草案

### 9.1 `model.json` 草案

```json
{
  "format": 1, "kind": "hero",
  "skeleton": {
    "source": "body/hero.fbx",
    "preset": "auto",
    "map": {"r_little1": "RightHandPinky1", "l_upper_arm_twist": null},
    "extra_bones": {"*": "static", "J_Sec_Hair*": "spring", "Cape*": "anim"}
  },
  "fpp": {
    "mode": "retarget",
    "scale": "auto",
    "ik": {"stretch": 0.03},
    "little": "ring",
    "hand_fit": "none",
    "offsets": {"R": {"pos": [0, 0, 0], "rot": [0, 0, 0]}, "L": {"pos": [0, 0, 0], "rot": [0, 0, 0]}},
    "retarget_states": ["Throw", "SKill", "52009_charge", "52009_shoot"]
  },
  "tpp": {"mode": "retarget", "template": "110", "sockets": "auto", "feet": "plant"},
  "bundles": ["…"], "hand": {"states": ["…"]}, "icons": {"…": "…"}
}
```

- `skeleton.preset`：`auto` / `mixamo` / `ue4` / `ue5` / `rigify` / `vrm` / `biped` / `unity_humanoid`；`map` 按**标准角色名**覆盖或补充（`null` = 不映射）。
- 标准角色名（与 Unity `HumanBodyBones` 一一对应，便于 VRM / Unity Humanoid 直接取）：`hips spine chest upper_chest neck head`，`{l,r}_shoulder / _upper_arm / _lower_arm / _hand / _upper_arm_twist / _lower_arm_twist`，
  `{l,r}_thumb1-3 / _index1-3 / _middle1-3 / _ring1-3 / _little1-3`，`{l,r}_upper_leg / _lower_leg / _foot / _toes`。
- `fpp.mode`：`template`（现状：68 骨）/ `rebind`（第 1 阶段：构建期自动改绑到模板骨架）/ `retarget`（第 3 阶段：运行时重定向）。`tpp.mode`：`template` / `retarget`。
- 不写 `skeleton` 时一切照旧（向后兼容）。

### 9.2 预设与自动猜名

| 预设 | 特征 | 手臂（右侧举例） | 手指 | 备注 |
|---|---|---|---|---|
| Mixamo | 前缀 `mixamorig:`（也有 `mixamorig1:` 等） | `RightShoulder` `RightArm` `RightForeArm` `RightHand` | `RightHandThumb1-3` `Index` `Middle` `Ring` `Pinky`（4 是末端） | `bl_ybot_rebind.py` 已有对应表 |
| UE4 Mannequin | 小写 + `_l/_r` | `clavicle_r` `upperarm_r` `lowerarm_r` `hand_r`，扭转 `upperarm_twist_01_r` `lowerarm_twist_01_r` | `thumb_01-03_r` `index_01-03_r` … `pinky_01-03_r` | 忽略 `ik_*`、`root` |
| UE5 Manny | 同上，另有 `*_metacarpal_r`、`spine_04/05`、`neck_02` | 同上 | 掌骨不映射 | |
| Rigify | 变形骨 `DEF-`，`.L/.R`，分段 `.001` | `DEF-shoulder.R` `DEF-upper_arm.R`(+`.001` 扭转) `DEF-forearm.R`(+`.001`) `DEF-hand.R` | `DEF-thumb.01-03.R` `DEF-f_index.01-03.R` … `DEF-f_pinky…`，`DEF-palm.0x` 不映射 | 只认 `DEF-`，忽略 `ORG-/MCH-/WGT-` |
| VRM / VRoid | 文件里自带人形映射（`humanBones`），节点常见 `J_Bip_R_UpperArm` | `J_Bip_R_Shoulder` `J_Bip_R_UpperArm` `J_Bip_R_LowerArm` `J_Bip_R_Hand` | `J_Bip_R_Thumb1-3` `Index` `Middle` `Ring` `Little` | 直接读 `humanBones`；`J_Sec_*` 是二级骨（头发 / 衣服），缺省按 `extra_bones` |
| 3ds Max Biped | `Bip001 ` / `Bip01 ` 前缀 | `Bip001 R Clavicle` `R UpperArm` `R Forearm` `R Hand`，扭转 `RUpArmTwist` `R ForeTwist` | `R Finger0x`（拇指）… `R Finger4x`（小指） | 与模板同名时直接映射 |
| Unity Humanoid（FBX 带 Avatar） | 任意名 | Avatar 的人形映射 | 同 | Unity 构建入口导出映射 |

自动猜（`preset: auto`）：先认文件自带映射（VRM `humanBones`、Unity Avatar），再试上面的命名规则，最后按通用规则——
名字归一化（小写、去前缀 `mixamorig*:` / `DEF-` / `J_Bip_` / `Bip0*`、拆分隔符）→ 识别左右（`l/left/.l/_l/ l `，与静止姿态 x 坐标的正负交叉核对）→ 关键词定角色（`clav|shoulder`、`upper.?arm|arm`、`fore|lower.?arm`、`hand|wrist`、`thumb`、`index`、`middle`、`ring`、`pinky|little`）→
用层级校验（锁骨 → 上臂 → 前臂 → 手 必须是祖先链；手下有 3–5 条手指链，按指根在手掌上的排列与拇指方向排序）。每个角色给出置信度与理由，构建时打印对应表，低置信度的要求作者在 `map` 里确认。

### 9.3 构建期检查（`gfmod build` / `herocheck`，失败即构建失败）

- 映射：第一人称必需 `l/r_upper_arm, l/r_lower_arm, l/r_hand` 与每侧至少拇指、食指、中指三节；第三人称必需全部躯干、四肢主链（`hips … toes`）。链条关系、左右与坐标一致、骨长不为 0。
- 静止姿态：算静止偏移 O 时骨向对齐的最大残差（大了说明映射错或姿态奇怪）；缩放倍数 k 在 0.3–5 之间（超出多半是单位错：厘米 / 米）。
- 网格：`hero_fpp_<C>_A_L/R` 仍是技能手根的直接子节点（`HeroHandSkinCtrl.Init` 按名字找直接子节点）；左手网格只蒙左侧（及躯干）骨、右手只蒙右侧（双持时游戏只关左手节点）；每顶点 ≤ 4 根骨；蒙的骨都在骨架子树里。
- 包围盒（6.2 限制）：用离线预览的抽帧，算作者手臂网格超出"模板手臂渲染器包围盒"的最大距离，超过阈值给警告并建议退路 (a)。
- 重定向后的动作：循环首末帧、相邻帧转角、手在画面内、近裁面——沿用 `arms_check.py` 的通用检查。

### 9.4 离线预览（不进游戏看"作者骨架套武器动作"）

- 输入：作者的 `fpp_rig` + 手臂网格（从构建出的包里读，与运行时同源）、武器（本地资源缓存里的 `Home/Bip001` 与 clip，`research_shell/arm_test/weapon_check.py` 已能读 1202 / 1002 并做 FK 与蒙皮）。
- 用**与加载器同一公式**的 Python 解算器（6.3）逐帧驱动作者骨架，蒙皮后用 `arms_render.py`（第一人称机位、FOV 45、近裁面 0.1）渲染；原版 101 手臂用半透明另一种颜色叠在同一画面里对照。
- 每把样本武器的站姿 / 开火 / 换弹 / 拔出 / 收起各抽几帧拼联系表；数值报告：手腕误差、够不着的帧、肘翻转、手指尖与模板指尖的距离、穿近裁面的三角形、包围盒超出量。
- 命令草案：`gfmod preview fpp <mod 目录> --weapons 1202,1002,1601 [--states Pose,Fire,Reload]`；离线不依赖测试机。

---

## 10. 分阶段计划

| 阶段 | 交付 | 成本（人日，估） | 风险 | 实机验证点 |
|---|---|---|---|---|
| **0 骨骼映射与基础库** | `gfassets.skelmap`：标准角色、预设、自动猜、静止偏移 O 的计算、等比缩放 k；`model.json` 的 `skeleton` 段解析与核对；Python 解算器（6.3 的公式）与测试向量 | 4–6 | 自动猜名的误判（靠置信度 + 打印 + 作者确认兜住） | 无（纯离线） |
| **1 构建期自动改绑（`fpp.mode = rebind`、第三人称沿用 110 骨架）** | 作者给任意骨架的模型与动作，工具自动：改绑到模板骨架（第一人称 68 骨 / 第三人称 61 节点）、网格按模板骨长变形、额外骨的权重并到最近的映射骨、作者的技能手动作重定向到模板骨（只留旋转）；产出现有格式的包，**加载器不改** | 5–8 | 第一人称比例被压成模板的（手臂粗细、手掌大小会走样）；额外骨丢失 | 与现有手臂包相同的判据（`GFDIAG hand … leftSmr=True`、拿各种枪手不错位）；作者模型的外观失真程度 |
| **2 第三人称完全自定义骨架** | `herobody retarget`：110 的 29 个 clip 键重定向到作者骨架（旋转 + 骨盆高度比 + 可选踩地修正）；按第 8 节生成 Biped 同名挂点空节点；额外骨静止；`herocheck_body` 改为按挂点核对；可选 `DynamicBone` 桩（只做调研，不承诺） | 6–10 | 重定向质量（脚滑、穿模）；挂点朝向（第三人称枪的握持） | 队友视角下的跑 / 站 / 倒地 / 救人；第三人称武器在手上的位置；选人 / 结算 / 主界面站位；`GFDIAG` 无挂点缺失 |
| **3 第一人称运行时重定向（`fpp.mode = retarget`）** | 加载器：`ChangeHandSkin` 前缀、`fpp_rig` 克隆、驱动表、LateUpdate 解算（6.2–6.3）、诊断；构建期：`fpp_rig` 预制体、映射 / 偏移写进 `client.json`、离线预览（9.4）；技能手可选补 101 的 `Throw / SKill / 52009_*` 重定向状态 | 10–15 | 一帧不同步（执行顺序）；包围盒剔除；双持 / 赛季手 / 装置手等少见路径；性能 | 见第 11 节第一人称各项 |
| **4 打磨（按需）** | 包围盒退路 (a) / (b)；`hand_fit`；额外骨弹簧；每武器偏移 | 3–6 | — | 极端比例模型 |

阶段 1 与阶段 2/3 不冲突：同一个映射库，`mode` 选哪条。阶段 1 让作者立刻摆脱"手工对齐 68 根骨"，阶段 3 才真正保留作者比例与额外骨。

---

## 11. 需要实机确认

1. `ChangeHandSkin` 前缀在三个调用方（武器 / 装置 / 赛季）都被拦到（`GFDIAG hand-rig bind where=…`），双持时两把武器各一副克隆。
2. 手与枪是否同步：开火后坐、换弹、冲刺、快速转身、开镜时手不滞后一帧（6.3 时机）；若滞后，记录是哪类动作，再查有没有 LateUpdate 脚本改模板手臂骨。
3. 包围盒：手臂网格大于原版时，转头让手腕出画面而袖子还在画面里，袖子是否被剔除；退路 (b)（rootBone 缩放撑大包围盒）在 2018.4 是否成立。
4. 双持关左手、覆盖材质（冰冻 / 燃烧等状态在武器手上的效果）、隐身 / 透明（`MaterialCtrl` 材质列表）在作者手上照常。
5. `WeaponSkillHand` 武器（手形部件换英雄手贴图）的显示。
6. 赛季手（S8 技能）、装置手（`OCDeviceBase.TryToFly` 一类机关）上的作者手。
7. `SeasonHand` / `InstallationHand` 跨局、换英雄后是否还在（决定 6.5 的清理做法）。
8. 性能：开 / 关自定义骨架对帧时间的差（预计 < 0.2 ms）。
9. 第三人称：挂点（8.2）齐全时各处查找无空引用（名牌、队友标记、观战）；主武器 / 双持副武器在手上的位置与朝向；近战挥砍特效（队友端）的位置；死亡 / 复活 / buff 特效位置；死后身体碰撞是否正常。
10. 顺带：平台俯视镜头（`Camera.onPreCull`）在 LWRP 下是否触发（6.4）。

---

## 12. 不确定 / 没查清

- **蒙皮时机**：本文按"Unity 2018 的 `PostLateUpdate.UpdateAllSkinnedMeshes` 在渲染之前"推断，所以解算只能放 LateUpdate；没有从引擎二进制核实（[推断]）。
- **LateUpdate 里改模板手臂骨的脚本**：只查了名字带 LateUpdate 的第一人称相关类（`WeaponMotionCtrl`、`WeaponFollowCamera`、`WeaponFollowHero`、`WeaponFovFollowCtrl`、`WeaponPartRotation`、`FPSCamMotionCtrl`），它们改的是武器根 / 相机 / 武器部件；缓存里的 13 把武器预制体上没有 FinalIK / DynamicBone 一类会改手臂骨的组件（`_Right / _Left` 只有 `WeaponNormalCtrl`、`WeaponMotionCtrl`、`Animator`、`AnimCtrl`，根上 `MaterialCtrl`、`CameraSettingByGun`，1002 另有 `M1WeaponAnimations`、`MagicBullet`），缓存外的武器没查。
- `M1WeaponAnimations`（1002 根上）只有 `FixedUpdate / Start / OnDisable`（0x1806e2b90 起），在动画求值之前，不影响 6.3；`AnimCtrl.OptimizeUpdate`（0x181468d10，由优化管理器调）只在 `NeedIK` 时设 AimIK 的目标位置与开关、不直接写骨骼；武器上的 `AnimCtrl` 是否带 `aimIK` 引用、`NeedIK` 是否为真没查（序列化在 Odin 数据里）[推断：武器上不开]。
- 目标类型 4（技能手）上的原版通用动作与特效：只确认了 `Throw`（`CAction1409/1410/1412/1414/12031`）与 S8 赛季 `52009_*`，没有穷举所有设 Trigger / 按骨名挂特效到技能手的 Bolt 行为；mod 英雄自己的 `@skill` 不走它们。
- `SkillBolt` 里大量按 Biped 名找骨的 Cartoon / CAction 绝大多数属于原版英雄专属技能或怪物（mod 英雄不会执行），没有逐个分类；通用的（遗物 / 铭刻类 Bolt 行为 32009 / 32013 / 32014 / 32016 / 32423 往武器手的 `Bip001 L/R Finger0` 挂特效）落在模板骨上，作者手钉在模板手上，位置大致对，手指比例不同时差几厘米。
- 包围盒退路 (b) 的引擎行为。
- `ChangeHeroHand` 在 `herohandleftsmr` 或 `herohandrightsmr` 为空时整个跳过（武器上留着原版 101 的网格）：作者模型必须提供两块 `hero_fpp_<C>_A_L/R`。
- 第三人称未确认：触发 copy man（`SetCopyManLayer`，缺 Prop1 / Prop2 会空引用）的场景；外形 1704 是哪把武器；哪些武器的 `_TPP` 带第二个子节点（挂头上）；Bolt 行为 50548（`SetAllRootActive`，`Find("All_Root")` 不判空）作用于谁；武器 `_TPP` 是否自带 Animator、玩家 clip 是否驱动武器子节点。
- 重定向质量（脚滑、穿模、手臂与身体的自穿插）只能靠离线联系表与实机看，没有定量标准。

### 顺带发现（现有文档要改的）

- `hero_from_scratch.md` 第 9 节"第三人称武器握持表 `ThirdPlayerWeaponConfig` 按 `"{武器}_{英雄}"` 查"不准确：主武器按 `HeroWeaponConfig[武器 SID]` 列表匹配 `heroID == 英雄 SID`（`ThirdPlayerWeaponMananger.SetThirdWeaponTran` 0x180f71c20），只有双持用 `"{武器}_{英雄}_{left|right}"`（0x180f71650）。
- `AnimCtrl.Center` 是硬性要求（`OC3rdMove.FaceUpdate` → `AnimCtrl.CallThirdPersonIKPos` 每帧解引用），文档只写了取值没写缺了会崩；`herocheck_body` 现在只在它有值时核对指向，没值不报错——建议改成缺了就报错。
- 平台俯视镜头用的 `Camera.onPreCull` 在 LWRP 下可能不触发（6.4）。

---

## 13. 当前测试机二进制的只读复核（2026-11-30）

### 13.1 来源与适用范围

| 来源 | PE 时间戳（UTC，非发行版本号） | SHA256 |
|---|---|---|
| 初版 IDA 输入 `reverse_bin/GameAssembly.dll` | 2026-09-16 13:23:33 | `0ef391262ef16e0fb6c6f543a260aca28c14eac327e6da603da1de8968da9c91` |
| 测试机当前 `GameAssembly.dll` | 2026-11-04 08:54:52 | `641cbf802b553859d376654d37ed2935ffcd7957ffa4fa24a60db2cf3c323478` |

当前文件是只读复制 / 计算哈希，没有改动游戏文件。`modkit/dev/build/stubs/work/GameAssembly.dll` 与测试机当前文件逐字节哈希一致，所以其 `dump/dump.cs` / `script.json` 可用作当前地址来源；开发机与测试机的 `BepInEx/interop/Assembly-CSharp.dll` 也哈希一致（`fb1dc9428eaa3fb33fe380567027bfd7ddf18fa7da606d88a953afb66d3103b6`）。初版旧 VA 仍只对应旧 IDA 输入，不改写它们冒充当前地址。

### 13.2 挂手入口地址与等价检查

当前方法签名来自 `dump.cs:933042–933088`；下面均为 VA，映像基址 `0x180000000`。

| 方法 | 旧 IDA VA | 当前 VA |
|---|---|---|
| StartHero | `0x1817c7f10` | `0x1811a5190` |
| ClearHero | `0x1817c6de0` | `0x1811a40e0` |
| Init（无参数） | `0x1817c76e0` | `0x1811a4960` |
| InitInstallationHand | `0x1817c7140` | `0x1811a4440` |
| InitSeasonHand | `0x1817c7430` | `0x1811a46e0` |
| ChangeHeroHand | `0x1817c6960` | `0x1811a3c60` |
| ChangeWeaponHand | `0x1817c6b00` | `0x1811a3e00` |
| ChangeHandSkin | `0x1817c6710` | `0x1811a3a10` |
| GetHandSkinned | `0x1817c6e80` | `0x1811a4180` |

复用 `dev/client_calls.py` 的方法表 / PE 读取 / Capstone 反汇编逻辑，在独立解释器里给当前输入和缓存显式换路径；没有改原工具、旧缓存或 IDB。对完整函数机器码只归零 RIP 相对地址及函数外 call / jmp 的重定位字段，保留字段偏移、常数、寄存器和函数内分支。上表除两个 Init*Hand 入口外的 **7 个函数**，归一化机器码、解析出的调用序列、符号引用序列全部相同。

两个 Init*Hand 不能称逐字节等价：当前装置手函数 672 字节、赛季手 640 字节，差异中包含删除旧 ParaTest 调试日志。当前调用链仍为创建持久预制体、挂相机父级、取 Transform 数组、左右各调用一次 ChangeHandSkin；未见新增 MaterialCtrl 调用。未据此宣称所有分支或跨局生命周期已实机验证。

### 13.3 当前 bones 写入口

当前 `SkinnedMeshRenderer.set_bones` 为 `0x183451860`。扫描当前 PE 的 `.text` / `il2cpp` 节所有 direct call 候选，并从所属函数首重新反汇编确认指令边界，只有三个调用者：

- `HeroHandSkinCtrl.ChangeHandSkin`，调用点 `0x1811a3bd1`；
- `UnityMeshSimplifier.LODGenerator.CreateSkinnedLevelRenderer`，入口 `0x18277e890`；
- `BrainFailProductions.PolyFewRuntime.UtilityServicesRuntime.CreateSkinnedLevelRenderer`，入口 `0x184579300`。

这复核了当前版本中已知玩法挂手仍走 ChangeHandSkin；direct call 扫描不等于排除所有间接调用。当前 ChangeHandSkin 仍直接设置 bones、sharedMaterials、sharedMesh。运行时补丁按类型和参数签名定位，没有把上述旧 / 新 VA 硬编码进挂手实现。

本地可复核数字证据在 `dev/build/model_integration/` 的 `startup_binary_consistency.json`、`startup_pe_comparison.json`、`current_hand_code_comparison.json`、`current_hand_calls.log`、`current_bones_writers.json`，只供开发机核查，不分发原始二进制。此复核不是启动崩溃的归因，也不替代第 11 节实机项目。

## 附：地址与依据索引

| 名字 | 地址 / 位置 |
|---|---|
| `HeroHandSkinCtrl.Init / StartHero / ClearHero` | 0x1817c76e0 / 0x1817c7f10 / 0x1817c6de0 |
| `HeroHandSkinCtrl.ChangeHandSkin / GetHandSkinned` | 0x1817c6710 / 0x1817c6e80 |
| `HeroHandSkinCtrl.ChangeHeroHand / ChangeWeaponHand` | 0x1817c6960 / 0x1817c6b00 |
| `HeroHandSkinCtrl.InitInstallationHand / TryInitInstallationHand / InitSeasonHand` | 0x1817c7140 / 0x1817c8070 / 0x1817c7430 |
| `OC1stPlayer.PropDescChange / BornView / PropCurWeaponChange / GetHeroHandTran` | 0x180e261a0 / 0x180e236a0 / 0x180e24af0 / 0x180e24160 |
| `OC1stPlayer.RefreshWeaponHandOverrideMaterial / RefreshWeaponOverrideMaterial` | 0x180e276a0（单个）、0x180e27810（遍历）/ 0x180e27c70、0x180e27a40 |
| `Weapon.SetWeaponAniTrans / AddHandEffect / ShowAllHandEffect` | 0x180c29050 / 0x180c28500 / 0x180c29170 |
| `WeaponSkillHand.ChangeSkillHand` | 0x18140bf50 |
| `MaterialCtrl.AddRenderedByOne` | 0x1807d86a0 |
| `HeroMotion.CurDoubleHold.HideLeftHand / ShowLeftHand` | 0x1817b3510 / 0x1817b3fe0 |
| `HeroMotionCtrl.SetCurWeapon / SwitchCurWeapon / HideWeaponImmedia` | 0x1817caca0 / 0x1817ca210 / 0x1817ca140 |
| `SkillBolt.SkillFunction.GetSkillTar` | 0x1816ef000 |
| `BoltBehavior.CBehaviorAction.AddWeaponHandEffect` | 0x1810324e0 |
| `Game.GOUtility.GetTransformByName` | 0x181729bf0 |
| `WeaponMotionCtrl / WeaponFollowCamera / WeaponFollowHero / WeaponFovFollowCtrl / WeaponPartRotation .LateUpdate` | 0x181403a90 / 0x1813fb810 / 0x1813fc0f0 / 0x1813fceb0 / 0x181409050 |
| `LightweightRenderPipeline.Render` | 0x1834d6180 |
| `AnimCtrl.OptimizeUpdate` | 0x181468d10 |
| 保留方法清单 | `modkit/dev/build/stubs/work/dump/dump.cs`：`SkinnedMeshRenderer` 374228、`Animator` 414579、`Transform` 387518、`Camera` 369017、`Application` 368168、`UnityEngine.Object` 380532、`HeroHandSkinCtrl` 933042 行 |
| 模板骨长 | `modkit/dev/build/pugilist_arms/ref_hand101/skeleton.json`（`gfmod export hand 101`） |
| 实机日志（挂手补丁命中） | `modkit/dev/build/pugilist_arms/rework/game_logs/LogOutput_latest.log` 第 299–319 行 |
