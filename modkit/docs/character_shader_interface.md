# 游戏角色 shader 的接口清单

英雄模型材质的 shader 有两类（`hero_from_scratch.md` 第 7 节「材质与 shader」）。本文给出 mod 自带 shader 要对上的接口，包括三部分：

- 游戏角色特效会写哪些参数、开关哪些关键字；
- 游戏的渲染管线画哪些 pass；
- 游戏角色 shader 本身的属性表。

数据文件：

- `modkit/sdk/gfmod_sdk/data/game_shaders.json`：游戏 shader 表。每个 shader 记着所在的包和包里的资源路径；角色类 shader 另带完整的属性 / 关键字 / pass。
  用 `python3 -m gfassets.shaderinfo table -o <它>` 从本地游戏资源包生成（需要先跑 `gfassets.py index`）。
- `modkit/sdk/gfmod_sdk/data/character_shader_interface.json`：特效接口，即下面第 3 节的表。`gfmod build` 的匹配检查按它比对，见 `gfmod_sdk/shaders.py`。

工具：

- `python3 -m gfassets.shaderinfo dump <包>`：读任意资源包里 shader 的接口（mod 包也行）；
- `python3 -m gfassets.shaderinfo placeholder <名字> -o <文件>`：生成作者工程里的替身 shader，属性表照抄游戏的。

## 1. 游戏的角色 shader

全部在游戏资源包 `data468` 里（`assets/arts/testasset/...`），Unity 2018.4.36f1，Direct3D 11。

| shader | 包里的路径 | 属性 | 编进包里的关键字 | pass（LightMode） |
|---|---|---|---|---|
| `Lightweight Render Pipeline/M1/Character` | `assets/arts/testasset/m1character/m1character.shader` | 85 | `ENABLE_DIR_CHANGE` `ENABLE_DIR_DISSOLVE` `ENABLE_DISSOLVE` `ENABLE_FRESNEL_ANIMATION` `ENABLE_HIDE_OUTLINE` `ENABLE_SMOOTH_FRESNEL` `ENABLE_UV_ANIMATION` `FOG_LINEAR` `_ADDITIONAL_LIGHTS` `_EMISSION` `_GLOSSYREFLECTIONS_OFF` `_MAIN_LIGHT_SHADOWS` `_MAIN_LIGHT_SHADOWS_CASCADE` `_METALLICSPECGLOSSMAP` `_OCCLUSIONMAP` `_RECEIVE_SHADOWS_OFF` `_SPECULARHIGHLIGHTS_OFF` `_SPECULAR_SETUP` | `LightweightForward` / `SHADOWCASTER` / `OutLine` / `HideOutLine` / `DepthOnly` |
| `Lightweight Render Pipeline/M1/TempCharacter` | `assets/arts/testasset/m1tempcharacter/m1tempcharacter.shader` | 69 | `ENABLE_SMOOTH_FRESNEL` `ENABLE_UV_ANIMATION` `FOG_LINEAR` `_ADDITIONAL_LIGHTS` `_EMISSION` `_MAIN_LIGHT_SHADOWS` `_MAIN_LIGHT_SHADOWS_CASCADE` `_METALLICSPECGLOSSMAP` `_NORMALMAP` `_OCCLUSIONMAP` `_RECEIVE_SHADOWS_OFF` | `LightweightForward` / `SHADOWCASTER` / `OutLine` / `DepthOnly` |
| `Lightweight Render Pipeline/M1/Scene` | `assets/arts/testasset/m1scene/m1scene.shader` | 58 | `ENABLE_SMOOTH_FRESNEL` `ENABLE_UV_ANIMATION` `FOG_LINEAR` `LIGHTMAP_ON` `_ADDITIONAL_LIGHTS` `_ALPHATEST_ON` `_EMISSION` `_MAIN_LIGHT_SHADOWS` `_MAIN_LIGHT_SHADOWS_CASCADE` `_METALLICSPECGLOSSMAP` `_NORMALMAP` `_OCCLUSIONMAP` `_RECEIVE_SHADOWS_OFF` `_SMOOTHNESS_TEXTURE_ALBEDO_CHANNEL_A` | `LightweightForward` / `SHADOWCASTER` / `DepthOnly` |
| `Lightweight Render Pipeline/M1/CharacterOverlayContour` | `assets/arts/testasset/m1character/m1characteroverlaycontour.shader` | 8 | `ENABLE_CONTOUR` | `OutLine` |
| `Shader Graphs/M1FresnelShield` | `assets/arts/game/m1resources/shader/m1shader/shadergraph/m1fresnelshield.shadergraph` | 8 | `FOG_LINEAR` `LIGHTMAP_ON` | `LightweightForward` / `SHADOWCASTER` / `DepthOnly` |

`MaterialCtrl` 只收用白名单里这些 shader 的材质（见第 3 节）。白名单外的材质不吃受击 / 状态 / 溶解等角色特效。

## 2. 渲染管线协议（匹配检查的"管线"部分）

游戏用的是改过的 LWRP 4.x（Unity 2018.4），工程里没有这个包。mod shader 的写法：

- 不 include 任何渲染管线包；
- 只用游戏管线每帧设的全局量，并自己声明：
  - `_MainLightPosition`（方向光的方向）、`_MainLightColor`；
  - `unity_SHAr/g/b`、`unity_SHBr/g/b`、`unity_SHC`（环境光）；
  - `unity_FogColor` / `unity_FogParams`（线性雾，`FOG_LINEAR`）；
  - `_Time`、`_WorldSpaceCameraPos`、`unity_ObjectToWorld`、`unity_MatrixVP`。
  - 另有 `_GlobalMainLightRatioOnCharacter`、`_AdditionalLights*`、`BulletLight*`（子弹光）等，角色 shader 用到，可选。

`M1/Character` 的五个 pass 与它们绑到属性上的渲染状态：

| LightMode | 作用 | 渲染状态 |
|---|---|---|
| `LightweightForward` | 画角色本身（必需） | `Blend [_SrcBlend] [_DstBlend]`、`ZWrite [_ZWrite]`、`ZTest [_ZTest]`、`Cull [_Cull]`；`Stencil { Ref [_OutLineRef] ReadMask [_OutLineReadMask] WriteMask [_OutLineWriteMask] Comp Always Pass Replace ZFail [_StencilZfail] }` |
| `OutLine` | 黑色外轮廓：沿法线外扩，`Cull Front`，只画在模板值不是 `_OutLineRef` 的地方 | `Stencil { Ref [_OutLineRef] … Comp NotEqual Pass Replace }` |
| `HideOutLine` | 被遮挡时的轮廓（`ENABLE_HIDE_OUTLINE`） | `ZTest Greater`、`Cull Back`、`Stencil { Ref [_HideOutLineRef] Comp [_HideOutLineComp] … }` |
| `SHADOWCASTER` | 投影 | `Cull [_Cull]` |
| `DepthOnly` | 深度预渲染 | `Cull [_Cull]` |

**描边宽度是世界空间的米数**（`OutLine` pass 的顶点程序，从 `data468` 的 D3D11 字节码反汇编，常量表里只有 `_OutlineWidth`、`_InfluenceByViewDis`、
`_WorldSpaceCameraPos`、`unity_ObjectToWorld`、`unity_WorldToObject`、`unity_MatrixVP`）：

```
n_w   = normalize(mul(normal, (float3x3)unity_WorldToObject))       // 世界法线，归一化
pos_w = mul(unity_ObjectToWorld, vertex).xyz
k     = 1 + 0.005 * _InfluenceByViewDis * length(pos_w - _WorldSpaceCameraPos)
clip  = mul(unity_MatrixVP, pos_w);  clip.xy += mul((float3x3)unity_MatrixVP, n_w).xy * k * _OutlineWidth
```

即顶点沿世界法线外扩 `_OutlineWidth` 米（不除 w，屏幕上的宽度随距离变细）；法线在世界空间归一化，**与模型 / 骨骼缩放无关**。
原版材质的取值：第一人称手臂 `101_fpp` / `110_fpp` 0.004，第三人称身体 `101_Body` / `101_Teammate` / `110_teammate_1_Alpha` 0.015（= shader 缺省），
展示 `101_Forshow` 0.02，帽子等配件 0.011；`_InfluenceByViewDis` 全是 0。离相机 0.1–1 米的第一人称手臂用 0.015 会比原版粗近 4 倍，
所以加载器给技能手的材质缺省设 0.004（`HeroModelSpec.FirstPersonOutlineWidth`，`model.json` 包条目 `outline_width` 可改）。
网格法线不连续（硬边、拆开的 UV 缝）时外扩的面会裂开，描边出现缺口，这与宽度无关。

**前向 pass 的颜色**（`LightweightForward` 的片元程序，同样从 `data468` 反汇编；编进去的变体里与材质有关的关键字组合只有：无、`_EMISSION`、
`_METALLICSPECGLOSSMAP + _OCCLUSIONMAP`（两者总是一起）、再加 `_EMISSION` / `_RECEIVE_SHADOWS_OFF` / `_SPECULAR_SETUP`）：

```
base      = tex(_MainTex) * _Color                                   // 底色（sRGB 贴图，按线性空间算：游戏 m_ActiveColorSpace = Linear）
packed    = tex(_OcclusionMap)                                       // 打包贴图：R 金属度、G 遮蔽、B 自发光遮罩、A 光滑度
metallic  = _METALLICSPECGLOSSMAP ? packed.r                 : _Metallic
smooth    = _METALLICSPECGLOSSMAP ? packed.a * _GlossMapScale : _Glossiness
occlusion = _OCCLUSIONMAP ? lerp(1, packed.g, _OcclusionStrength) : 1
diffuse   = base * (0.96 - 0.96 * metallic)
specColor = lerp(0.04, base, metallic)
lit       = 主光（_MainLightColor × _MainLightIntensity × _GlobalMainLightRatioOnCharacter，半兰伯特 dot*0.5+0.5）×（diffuse + specColor × BRDF2 高光）
          + 球谐环境光 × occlusion × diffuse
          + 反射探针（unity_SpecCube0，按粗糙度取 mip）× _ReflectionRatio × occlusion × lerp(specColor, 掠射项, (1-NoV)^4) / (粗糙度² + 1)
          + 附加光 / 子弹光
emission  = _EMISSION ? base * packed.b * _EmissionColor.b : 0      // 自发光 = 底色 × B 遮罩 × _EmissionColor 的 b 分量
rim       = 1 + saturate(dot(边缘向量, 视线) * _EdgeRatio)
edge      = lerp(1, tex(_FresnelAniTex, uv2), _FresnelAniRatio) * _EdgeColor * rim
color     = lit + emission + edge * _EnableShield
```

要点（与 Unity Standard / URP Lit 不同的地方）：

- **`_MetallicGlossMap` 与 `_EmissionMap` 从不采样**（`M1/Scene` 才分开采样它们）。原版身体材质把同一张 `_s` 打包贴图同时接在 `_OcclusionMap` 和 `_MetallicGlossMap` 上
  （`hero_body_101_A_s`：DXT5、sRGB 导入），关键字 `_METALLICSPECGLOSSMAP` + `_OCCLUSIONMAP`。`M1/Character` 没有法线贴图槽（`_NORMALMAP` 没编进前向 pass），`TempCharacter` 有 `_BumpMap`。
- 没有打包贴图时开 `_EMISSION`，B 遮罩取缺省白贴图 = 整个模型按底色自发光。
- 原版身体打包贴图在网格 UV 处的平均（`101_Body`：R 0.162 存储值 ≈ 金属度 0.02、A 0.519；`103_body`：R 0–0.075、A 0.510–0.557）：
  身体基本非金属、光滑度 ≈ 0.5——和无关键字变体的缺省浮点（`_Metallic` 0、`_Glossiness` 0.5）几乎一样，所以"缺金属光泽贴图"不会让模型整体变亮。
- 光照档位：14 个原版英雄身体主材质里一半是 `_MainLightIntensity` 0.83 / `_ReflectionRatio` 1.3（101、104、112、113、116、117、118），另一半是 1 / 1；10 个开 `_RECEIVE_SHADOWS_OFF`。
- **着色法线（顶点程序）**：前向 pass 的光照法线不取 NORMAL。`M1/Character`：TANGENT.xyz 经 `unity_WorldToObject` 变换、归一化成光照法线（主光、球谐、反射），
  NORMAL 只用于边缘光那一项；`M1/TempCharacter`：COLOR.rgb × 2 − 1；描边（OutLine / HideOutLine）、投影、`M1/Scene` 用 NORMAL。原版英雄网格的切线是平滑过的法线
  （101 身体与法线的平均余弦 0.805，103 / 110 / 116 是 0.77–0.82），不是 Unity 意义的切线。Unity 导入的切线与法线垂直、没导入时是缺省值——整个模型光照方向错 / 一样，
  看起来是一层平的亮色。加载器按 `shading_normal` 规则给通道不像法线的网格写平滑法线（网格副本）。
- **渲染器的光照探针**：原版英雄（身体 / 展示 / 选人 / 队友 / 第一人称手）、武器、怪物的渲染器 `m_LightProbeUsage` 几乎全是 0（Off）；Unity 新建渲染器缺省是 BlendProbes。
  开着时球谐环境光取场景里烘焙的光照探针，不开取场景环境色。平台照原版关掉（实机核对：只关它不能解决"整体发白"，原因是上一条着色法线）。
  `Renderer.lightProbeUsage` 的 getter 在游戏里被裁剪（读不到），setter 在。

`_EnableShield` 不为 0 时整个模型叠加 `_EdgeColor`（缺省 (0, 1.2, 6) 的 HDR 蓝白），与光照无关，看起来是一层发亮的剪影；原版材质全是 0，护盾时由 `ShowShield` 打开。
游戏代码里没有写 `_OverlayColor` 的地方（IDA 字符串表里没有这个名字），原版材质全是 0。`gfmod build` 对 `_EnableShield ≠ 0`、HDR `_Color`、无贴图的自发光、
接了不被采样的 `_EmissionMap`、线性导入的底色贴图、按色板方式导入的大贴图（无 mip / Clamp / 点采样）、底色贴图在网格 UV 处几乎全白给提示（`gfassets.herocheck.material_value_notes`）。

**加载器怎么用这些结论**（`ModMaterials`，规则文件 `sdk/gfmod_sdk/data/material_rules.json`，细节见 `hero_from_scratch.md` 第 7 节）：

- 游戏 shader 按表取（`data468` 里的资源路径），不靠 `Shader.Find`；
- 接了贴图的槽开关键字，只开目标 shader 编进去了的；角色 shader 的金属光泽 / 遮蔽 / 自发光归打包贴图规则（`packed_map`）：
  有 `_OcclusionMap` 开 `_METALLICSPECGLOSSMAP + _OCCLUSIONMAP`；只有 `_MetallicGlossMap`（Unity Standard / URP 习惯：R 金属、A 光滑）就接到 `_OcclusionMap`、`_OcclusionStrength` 写 0；
  开着 `_EMISSION` 却没有打包贴图就关掉；没有打包贴图时金属度 / 光滑度按材质预设（`profiles`，`normalize.pbr_defaults`）；
- 英雄的光照档位取 101 那一档（`normalize.lighting`，缺省英雄 `vanilla`）；渲染器关光照探针（`normalize.light_probes`，缺省 `off`，地图不动）；
- 着色法线：渲染器的材质要的通道（Character 切线、TempCharacter 顶点色）没有或与法线平均余弦 < 0.5 时，复制网格写平滑法线（`normalize.shading_normals`，缺省 `auto`）；
- 关键字补齐到编进前向 pass 的组合（规则 `variant_rules`，组合表在 `shaders[].variants`）：`M1/Character` 的材质关键字组合只有无、`_EMISSION`、`_RECEIVE_SHADOWS_OFF`、
  `_METALLICSPECGLOSSMAP + _OCCLUSIONMAP`（± `_RECEIVE_SHADOWS_OFF`、± `_EMISSION`）等；`M1/TempCharacter` 只有无、`_EMISSION + _METALLICSPECGLOSSMAP`（± `_OCCLUSIONMAP`）、
  `_EMISSION + _METALLICSPECGLOSSMAP + _NORMALMAP + _OCCLUSIONMAP + _RECEIVE_SHADOWS_OFF` 四种；`_NORMALMAP` 在 `M1/Character` 的前向 pass 里没有编（原版 `101_Body` 开着它也不起作用）；
- 裁剪：`M1/Character` / `TempCharacter` 的关键字表里没有 `_ALPHATEST_ON`，前向 pass 也不读 `_Cutoff`，所以角色 shader 画不了硬裁剪，加载器退成写深度的半透明；
  `M1/Scene` 有 `_ALPHATEST_ON`，地图的裁剪材质用它；
- 半透明写原版队友材质（`101_Teammate`、`110_teammate_1_Alpha`）同样的值：`_Surface` 1、`_SrcBlend` 5、`_DstBlend` 10、`_ZWrite` 0、队列 3000；
- `_FresnelAniTex`：原版角色材质都接着 `Res/Effects/Res/materials_change/NoiseCaustic03`（101 / 110 / 2101 核对过），护盾和技能边缘光按它滚动；
  `ShowShield` / `SetMatListEdgeLight` 不一定写这张贴图，mod 材质空着时加载器补上这张（`effect_textures: "game"`）；
- `_EnableShield`：缺省由加载器写 0（`normalize.shield_off`）。

构建期（`gfassets.pbr`）把常见来源的 PBR 贴图转成这张打包贴图，离线预览（`gfassets.matpreview`）按上面的公式近似渲染，见 `skills/gfmod-hero/reference/replace_model.md`「材质」。

溶解关键字（`ENABLE_DISSOLVE / ENABLE_DIR_DISSOLVE / ENABLE_DIR_CHANGE`）在 `LightweightForward`、`OutLine`、`SHADOWCASTER`、`DepthOnly` 四个 pass 里都编了：溶掉的部分，描边、影子、深度一起没。

匹配检查对管线的要求：

- Unity 版本与游戏一致；
- 编了 Direct3D 11；
- 有编译出来的片元程序；
- SubShader 的 `RenderPipeline` tag 写了就必须是 `LightweightPipeline`；
- 有 `LightweightForward` pass。

另外四个 pass 缺了只给提示：没有描边 / 被遮挡轮廓 / 投影 / 深度。

## 3. 角色特效对材质做了什么

IDA 只读核对。地址是 `reverse_bin/GameAssembly.dll`（IDB）的 VA。它和 `dev/build/stubs/work/dump/dump.cs` 不是同一版：`MaterialCtrl` 的字段布局与方法集合相同，地址不同。

### 3.1 `MaterialCtrl` 怎么收材质（白名单）

`MaterialCtrl.Awake`（0x1807d8c30）的做法：

1. 遍历序列化字段 `renderList`（`List<GameObject>`），对每一项取 `GetComponent<Renderer>()`。
   - 不找子物体，不看 layer；
   - 取 `renderer.materials` 时会生成实例材质，之后所有效果都改在这些实例上。
2. 按 `shader.name` 精确相等（区分大小写）分到各列表：

| shader | 收进 | 另外 |
|---|---|---|
| `M1/Character`、`M1/TempCharacter` | `matList` | 记 `outLines`（`_OutlineColor` 原值）和 `shieldColor`（`_EdgeColor`）。渲染队列：`_ENABLE_DISSOLVE` 开着且 < 3000 → 2005；否则 ≤ 2000 → -1 |
| `M1/Scene` | `matList` | 置 `isSceneMat`，之后跳过逐帧更新、描边、流光 |
| `M1/CharacterOverlayContour` | `contourMatList` | 受击轮廓闪光（下表"不需要接口"） |
| `Shader Graphs/M1FresnelShield` | `showMatList` | 技能行为改它的参数 |

其他两条收材质的路径：

- `AddRenderedByOne`（0x1807d86a0）把英雄手的 SMR 加进武器的 MaterialCtrl（`HeroHandSkinCtrl.ChangeWeaponHand`）；
- `AddRender`（0x1807d7fc0）。

这两条按静态名单 `matnamelst`（`.cctor` 0x1807e2270，只有 `M1/Character`、`M1/Scene`，**没有 TempCharacter**）收。

所以：

- 白名单外的材质（包括 mod 自带 shader）原版一律不收，下表的效果全不生效；
- 加载器的补丁 `modkit/loader/ModShaderWhitelist.cs` 在 Awake 之后，把注册的 mod shader 按角色 shader 那一支补进来，并把注册的名字补进 `matnamelst`（纯逻辑 `CharacterMaterials`，`loader.tests` 覆盖）。

### 3.2 会写到角色材质上的效果（匹配检查逐项要求）

全部是**改参数 / 关键字 / pass 开关**，没有一处按名字换 shader 再换回（`Shader.Find` 的调用方全是第三方包；`Material.set_shader` 只出现在残影类给残影副本换 shader）。
所以 mod shader 只要接口对上，这些效果就照常生效，也不会被换掉。

| 效果 | 来源 | 写的属性（类型） | 开关的关键字 | 绑在属性上的渲染状态 |
|---|---|---|---|---|
| 元素状态 / 死亡 / 救援的菲涅尔 | MaterialCtrl.EnableStateShaderEffect 0x1807db800、DisableStateShaderEffect 0x1807dad20、DisableFresnel 0x1807da730 | `_FresnelMap1`(Texture) `_FresnelScale1`(Float) `_FresnelMap2`(Texture) `_FresnelScale2`(Float) `_FresnelDissolveNoise`(Texture) `_Frozen`(Float) | `ENABLE_SMOOTH_FRESNEL` | — |
| 热成像 / 菲涅尔曲线 | MaterialCtrl.EnableHeatGunView 0x1807db540、UpdateModelFresnel 0x1807e1b00（FresnelEffectAnim 0x18072f400） | `_FresnelMap1`(Texture) `_FresnelMap2`(Texture) `_FresnelScale1`(Float) | `ENABLE_SMOOTH_FRESNEL` | — |
| 技能边缘光 | MaterialCtrl.SetMatListEdgeLight 0x1807df2c0、ResetMatListEdgeLight 0x1807dde50 | `_EnableShield`(Float) `_EdgeRatio`(Float) `_FresnelAniDir`(Vector) `_EdgeColor`(Color) `_FresnelAniTex`(Texture) | — | — |
| 护盾 | MaterialCtrl.ShowShield 0x1807e1050、HideShield 0x1807dc390（Awake 读 _EdgeColor 作护盾色） | `_EnableShield`(Float) `_FresnelAniRatio`(Float) `_EdgeColor`(Color) | — | — |
| 菲涅尔流光 | MaterialCtrl.EnableFresnelAni 0x1807db2e0、DisableFresnelAni 0x1807da590 | `_FresnelAnimationTex`(Texture) `_FresnelAnimationColor`(Color) `_FresnelAnimationDir`(Vector) | `ENABLE_FRESNEL_ANIMATION` | — |
| 描边色（选中 / 悬停 / 描边动画） | MaterialCtrl.Awake 读 _OutlineColor、OutLineShow* 0x1807dd150、OutLineRevert 0x1807dcd80、UpdateModelOutLine 0x1807e21b0（OutLineEffectAnim 0x1809a3200） | `_OutlineColor`(Color) `_InfluenceByViewDis`(Float) | — | OutLine: stencilRef→`_OutLineRef`, stencilReadMask→`_OutLineReadMask`, stencilWriteMask→`_OutLineWriteMask` |
| 被遮挡轮廓（透视） | MaterialCtrl.ShowTransParentOutLine 0x1807e1440、HideTransParentOutLine 0x1807dc610、TransparentOutLineShowByDis 0x1807e1600、SetTransparentOutlineSpecialProperty 0x1807e09e0、TransparentOutlineRevert 0x1807e1720 | `_HideOutlineColor`(Color) `_StencilZfail`(Float) `_OutLineRef`(Float) `_HideOutLineRef`(Float) `_OutLineReadMask`(Float) `_OutLineWriteMask`(Float) `_HideOutLineComp`(Float) `_ENABLE_HIDE_OUTLINE`(Float) `_ENABLE_OUTLINE`(Float) `_Surface`(Float) | `ENABLE_HIDE_OUTLINE` | LightweightForward: stencilRef→`_OutLineRef`, stencilReadMask→`_OutLineReadMask`, stencilWriteMask→`_OutLineWriteMask`, stencilOp.zFail→`_StencilZfail`；HideOutLine: stencilRef→`_HideOutLineRef`, stencilOp.comp→`_HideOutLineComp` |
| 半透明 / 隐身 / 渐隐渐现 | MaterialCtrl.SetTransparent 0x1807e0ad0、SetOpaque 0x1807dfb10、SetInvisible 0x1807deec0、BreakInvisible 0x1807d9320、UpdateModelHide(2) / Appear(2)、OnAppearAniEnd 0x1807dcab0、SetAlpha 0x1807de200（AlphaEffectAnim 0x1814653d0） | `_Color`(Color) `_Surface`(Float) `_SrcBlend`(Float) `_DstBlend`(Float) `_ZWrite`(Float) `_OutlineWidth`(Float) `_FresnelAniRatio`(Float) `_Glossiness`(Float) `_EnableShield`(Float) `_EdgeColor`(Color) `_EdgeRatio`(Float) | — | LightweightForward: rtBlend0.srcBlend→`_SrcBlend`, rtBlend0.destBlend→`_DstBlend`, zWrite→`_ZWrite` |
| 溶解 | MaterialCtrl.MaterialUpdate 0x1807dc890（dissolveAmount 字段）、SetAnimationCurve 0x1807de3a0（DissolveAmountAnim 0x18087e6b0）、OCMonster.startDissolve 0x180800dd0、OCRagdollSurvivor.StartDissolve 0x18190a770；Awake 读 _ENABLE_DISSOLVE 定渲染队列 | `_DissolveAmount`(Float) `_DissolveNoise`(Texture) `_DissolveEdgeTex`(Texture) `_DissolveStart`(Vector) `_DissolveEnd`(Vector) `_DissolveEdgeAlbedo`(Color) `_ENABLE_DISSOLVE`(Float) | `ENABLE_DISSOLVE` `ENABLE_DIR_DISSOLVE` | — |
| UV 动画层 | SetAnimationCurve 0x1807de3a0（AnimationRatioAnim 0x18096df70）、OCMonster.startDissolve 0x180800dd0、OCRagdollSurvivor.StartDissolve 0x18190a770 | `_AnimationMask`(Texture) `_AnimationTex`(Texture) `_AnimationDir`(Vector) `_AnimationColor`(Color) `_AnimationBlendFunc`(Float) `_AnimationRatio`(Float) | `ENABLE_UV_ANIMATION` | — |

补充：

- 半透明还会做三件事：用 `SetShaderPassEnabled` 开关 `SHADOWCASTER` / `OutLine` / `HideOutLine` 这三个 pass；设 `RenderType` tag；设渲染队列（3000 / -1）。
- 几处恢复是写死的常量，不是原值：
  - `BreakInvisible`：`_OutlineWidth` = 0.004、`_Glossiness` = 1；
  - `OnAppearAniEnd`：`_OutlineWidth` = 0.02，不在护盾里时 `_EdgeColor` = 黑。
  作者在材质上设的这些值会被覆盖（原版角色同样如此）。
- 透视的 `_HideInfluenceByViewDis` 是 `HideOutLine` pass 里的 uniform，不是属性。游戏用 `SetFloat` 写它，mod shader 可以照样读；匹配检查不要求。
- `EnableFresnelAndEdge`（`ENABLE_EDGE_LIGHT`）没有调用方，游戏的角色 shader 也没编这个关键字，不要求。
- 溶解与 UV 动画层的已知调用方是怪物（`OCMonster.startDissolve`）和幸存者布娃娃。英雄这边没有 C# 调用方，但 `MaterialCtrl` 的 `dissolveAmount` 字段和 `SetAnimationCurve` 对任何角色都会写，所以也要求。

### 3.3 不需要接口的（整材质替换 / 另一个材质 / 渲染器级）

| 效果 | 做法 | 对 mod shader 的影响 |
|---|---|---|
| 受击轮廓闪光 | `GS2CWStatusHP` → `EffectManager.AddPlayerHittedContour` → `MaterialCtrl.SetOverlayContour`（0x1807dfd20）。只改 `contourMatList`（`M1/CharacterOverlayContour` 的材质）的 `ENABLE_CONTOUR` / `_ContourColor` / `_CustomTime`。护盾、护甲都为 0 时不闪 | 与主材质的 shader 无关。要有这个效果，得另带一个用 `CharacterOverlayContour` 的材质（示例拳师没有） |
| 技能手覆盖材质（`RefreshSkillHandOverrideMaterial` 0x180e27350；`CAction33040` 墨水 `Res/Effects/Res/materials/117_moshui`） | `SetOverrideMaterial`（0x1807e0110）整材质替换；第一次覆盖时存下 `renderer.materials`，结束 `ResetOverrideMaterial` 写回同一批实例 | 覆盖期间英雄自己的 shader 不起作用，结束后原样回来（mod shader 保留）。覆盖期间参数类效果改不到覆盖材质上 |
| Boss 护盾（`ShowBossShield` 0x1807e0e20） | 给只有一个材质的渲染器追加第二个材质，Hide 时截回一个 | 与 shader 无关 |
| 动态遮挡、石化 | `Renderer.allowOcclusionWhenDynamic` / `lightProbeUsage` | 与 shader 无关 |
| `SetShowMat*` | 只改 `M1FresnelShield` 的材质 | — |
| 状态贴图资源 `Res/Effects/Res/materials_change/*` | 全是 Texture2D（`data865`），当作 `_FresnelMap1` / `_FresnelAniTex` 用 | 就是上表的"元素状态""技能边缘光" |

已知调用链：

- 元素状态：灼烧 1、腐蚀 2、雷 7（只有本机英雄的雷电作用于技能手）、8；死亡 5 / 救援 6 走 Bolt 的 `CAction1005` / `1006`；护盾 0 改走 `ShowShield`。
- 第一人称隐身：`OC1stPlayer.SetTransparent`（0x180e286b0）对技能手、每把武器、TPSModel 三处调 `SetInvisible` / `BreakInvisible`。
- 第三人称半透明：`OC3rdPlayer.SetTransparent`（0x180e32800）`UpdateModelHide2` / `Appear2`。
  另外它按 SMR 名是否以 `_Alpha` 结尾分组，透明时整组禁用不带 `_Alpha` 的 SMR，所以没有 `_Alpha` 网格的身体透明时会整个消失。这与 shader 无关，是已知限制。


## 4. `M1/Character` 的属性表

`TempCharacter` 的属性与它大体相同：多 `_BumpMap` / `_BumpScale`（法线贴图，关键字 `_NORMALMAP`），少 `_DitherClip` / `_DitherScale`、`_DirChange*` 等。完整的看 `game_shaders.json`。

| 属性 | 类型 | 缺省 | 特性 |
|---|---|---|---|
| `_WorkflowMode` | Float | 1 | `[HideInInspector]` |
| `_RenderQueueOffset` | Float | 0 |  |
| `_Color` | Color | (1, 1, 1, 1) |  |
| `_MainTex` | Texture | "white"（2D） |  |
| `_OverlayColor` | Color | (0, 0, 0, 0) |  |
| `_Cutoff` | Range | 0.5（0–1） |  |
| `_DitherClip` | Float | 0 | `[Toggle]` |
| `_DitherScale` | Range | 0（0–1） |  |
| `_Glossiness` | Range | 0.5（0–1） |  |
| `_GlossMapScale` | Range | 1（0–1） |  |
| `_SmoothnessTextureChannel` | Float | 0 |  |
| `_Metallic` | Range | 0（0–1） | `[Gamma]` |
| `_MetallicGlossMap` | Texture | "white"（2D） |  |
| `_SpecColor` | Color | (0.2, 0.2, 0.2, 1) |  |
| `_SpecGlossMap` | Texture | "white"（2D） |  |
| `_SpecularHighlights` | Float | 1 | `[ToggleOff]` |
| `_GlossyReflections` | Float | 1 | `[ToggleOff]` |
| `_ReflectionRatio` | Float | 1 |  |
| `_MainLightIntensity` | Float | 1 |  |
| `_AdditionLightIntensity` | Float | 1 |  |
| `_OcclusionStrength` | Range | 1（0–1） |  |
| `_OcclusionMap` | Texture | "white"（2D） |  |
| `_EmissionColor` | Color | (0, 0, 0, 1) |  |
| `_EmissionMap` | Texture | "white"（2D） |  |
| `_FogFactor` | Range | 1（0–1） |  |
| `_Surface` | Float | 0 | `[HideInInspector]` |
| `_Blend` | Float | 0 | `[HideInInspector]` |
| `_AlphaClip` | Float | 0 | `[HideInInspector]` |
| `_SrcBlend` | Float | 1 | `[HideInInspector]` |
| `_DstBlend` | Float | 0 | `[HideInInspector]` |
| `_ZWrite` | Float | 1 | `[HideInInspector]` |
| `_Cull` | Float | 2 | `[HideInInspector]` |
| `_StencilZfail` | Float | 0 | `[HideInInspector]` |
| `_ReceiveShadows` | Float | 1 |  |
| `_ENABLE_OUTLINE` | Float | 1 | `[Toggle(ENABLE_OUTLINE)]` |
| `_OutlineColor` | Color | (0, 0, 0, 1) | `[HDR]` |
| `_OutlineWidth` | Range | 0.015（0–1） |  |
| `_OutLineRef` | Float | 65 |  |
| `_HideOutLineRef` | Float | 65 |  |
| `_OutLineReadMask` | Float | 127 |  |
| `_OutLineWriteMask` | Float | 127 |  |
| `_HideOutLineComp` | Float | 6 |  |
| `_InfluenceByViewDis` | Float | 0 |  |
| `_ENABLE_HIDE_OUTLINE` | Float | 0 | `[Toggle(ENABLE_HIDE_OUTLINE)]` |
| `_HideOutlineColor` | Color | (1, 0, 0, 1) | `[HDR]` |
| `_ENABLE_DISSOLVE` | Float | 0 | `[Toggle(ENABLE_DISSOLVE)]` |
| `_EnableDirectionalDissolve` | Float | 0 | `[Toggle(ENABLE_DIR_DISSOLVE)]` |
| `_DissolveNoise` | Texture | "white"（2D） |  |
| `_DissolveEdgeAlbedo` | Color | (1, 1, 1, 1) | `[HDR]` |
| `_DissolveEdgeWidth` | Range | 0.1（0–0.5） |  |
| `_DissolveEdgeTex` | Texture | "black"（2D） | `[NoScaleOffset]` |
| `_DissolveAmount` | Range | 0.3（0–1） |  |
| `_DissolveStart` | Vector | (1, 0, 0, 1) |  |
| `_DissolveEnd` | Vector | (0, 0, 0, 1) |  |
| `_DissolveBand` | Float | 0.3 |  |
| `_DirChange` | Float | 0 | `[Toggle(ENABLE_DIR_CHANGE)]` |
| `_DirChangeTex` | Texture | "white"（2D） | `[NoScaleOffset]` |
| `_DirChangeColor` | Color | (1, 1, 1, 1) |  |
| `_EnableShield` | Float | 0 | `[ToggleOff]` |
| `_EdgeColor` | Color | (0, 1.2, 6, 0) | `[HDR]` |
| `_EdgeRatio` | Float | 2 |  |
| `_FresnelAniDir` | Vector | (0, 0.2, 0, 1) |  |
| `_FresnelAniTex` | Texture | "white"（2D） |  |
| `_FresnelAniRatio` | Range | 1（0–1） |  |
| `_EnableSmoothFresnel` | Float | 0 | `[Toggle(ENABLE_SMOOTH_FRESNEL)]` |
| `_FresnelMap1` | Texture | "black"（2D） |  |
| `_FresnelScale1` | Float | 1 |  |
| `_FresnelMap2` | Texture | "black"（2D） |  |
| `_FresnelScale2` | Float | 1 |  |
| `_FresnelDissolveNoise` | Texture | "white"（2D） |  |
| `_Frozen` | Float | 0 |  |
| `_EnableFresnelAnimation` | Float | 0 | `[Toggle(ENABLE_FRESNEL_ANIMATION)]` |
| `_FresnelAnimationTex` | Texture | "white"（2D） |  |
| `_FresnelAnimationDir` | Vector | (0, 0, 0, 0) |  |
| `_FresnelAnimationColor` | Color | (1, 1, 1, 1) |  |
| `_ENABLE_UV_ANIMATION` | Float | 0 | `[Toggle(ENABLE_UV_ANIMATION)]` |
| `_AnimationDir` | Vector | (0, 0, 0, 0) |  |
| `_AnimationMask` | Texture | "black"（2D） |  |
| `_AnimationTex` | Texture | "white"（2D） |  |
| `_AnimationTex2` | Texture | "white"（2D） |  |
| `_AnimationRatio` | Float | 1 |  |
| `_AnimationColor` | Color | (1, 1, 1, 1) |  |
| `_Use2UV` | Float | 0 | `[ToggleOff]` |
| `_AnimationBlendFunc` | Float | 0 | `[Enum(Addtive, 0, AlphaBlend, 1)]` |
| `_ZTest` | Float | 4 | `[Enum(On,4, Off,8)]` |

## 5. 匹配检查（`gfmod build`，`gfmod_sdk/shaders.py` 的 `match`）

对每个注册的 mod shader，读它所在的包（UnityPy，`gfassets.shaderinfo.read_shaders`），逐项比对：

1. Unity 版本 = `2018.4.36f1`；编译平台含 Direct3D 11（4）；有片元程序（编译没失败）。
2. 第 2 节的管线要求。
3. 第 3 节每个特效会写的属性：要声明，且类型一致。
   - Float 与 Range 同类，Color 与 Vector 同类；
   - 贴图要 2D。
4. 第 3 节每个特效会开关的关键字：要编进包里。
   - 用 `multi_compile`，不要用 `shader_feature`：打包时，`shader_feature` 的变体若没有材质用到就会被剥掉，游戏运行时再开这个关键字也没有变体可用。
   - 工程的雾剥离改成了手动、全保留，所以 `FOG_LINEAR` 的变体也在包里。

缺任何一项，构建失败。错误信息列出缺什么、影响哪个效果（例：`影响「受击边缘光」（MaterialCtrl.SetMatListEdgeLight 0x…）：缺 属性 _EdgeColor（Color）`）。

匹配检查只核对接口，不核对效果。也就是说，它不检查 shader 拿这些参数画出来的东西对不对：示例 `GauntletPulse` 按第 3 节的意思实现了，作者自己的 shader 要自己保证。
