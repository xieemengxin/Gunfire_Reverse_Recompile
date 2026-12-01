# 调研：mod 自带声音（技能音效、怪物技能音效、英雄 / 怪物本体音效）

日期 2026-12-01。只读调研，**没进游戏、没用测试机、没改代码**。材料：

- IDA：`reverse_bin/GameAssembly.dll.i64`（IDA MCP，只查询）。**这是旧版二进制**（PE 时间戳 2026-09-16，见 `custom_skeleton.md` 13.1），文中"IDA 0x…"只对应这个库。
- `modkit/dev/build/stubs/work/dump/dump.cs`（Il2CppDumper，**与测试机当前 `GameAssembly.dll` 同一版**，`custom_skeleton.md` 13.1）：文中 `dump:行号` 是方法 / 字段是否被保留的依据；给出的"当前 RVA"取自 dump 的注释（VA = 0x180000000 + RVA）。
- 游戏目录（SMB 挂载 `/Volumes/192.168.100.249/SteamLibrary/steamapps/common/Gunfire Reborn/`）：只读了 `globalgamemanagers`、`level0–2`、`sharedassets*.assets`、`resources.assets`、`StreamingAssets/wwise/*`、`Plugins/AkSoundEngine.dll`、少量 `StreamingAssets/assetbundles/data*`；没有写任何东西。
- 资源索引 `modkit/dev/build/assets/index.json`（gfassets 生成）、UnityPy 离线读（游戏资源包去掉 50 字节前缀，`gfassets/bundle.py`）。
- 一次性分析脚本放在会话临时目录，没有入库。

标注：**[IDA]** 旧库反编译；**[dump]** dump.cs；**[资源]** 离线读游戏资源 / 设置；**[文件头]** 直接读文件字节；**[代码]** 本仓库源码；**[推断]** 没有直接证据的推理；**[待实机]** 必须进游戏确认（第 10 节给验证办法）。

---

## 0. 结论

**能带自己的声音。** 游戏同时跑着两套音频，两套都能用：

1. **Wwise 2021.1.12（build 7973）**：原版绝大部分音效（12 个 `.pck` 里 34 个 bank、2262 个事件）。
2. **Unity 自带音频**：没有被禁用（`AudioManager.m_DisableAudio = False`），而且在正式内容里用着——游戏打包了第三方插件 DarkTonic Master Audio，
   较新的英雄（218–221）、一部分武器 / 怪物 / 赛季的音效是 `AudioClip`（游戏资源包里 1466 个），经 Unity 的 `AudioMixer`（`MasterBUS`）出声；Steam 语音也是运行时 `AudioClip.Create + SetData` 再用 `AudioSource` 播。
   游戏的音量设置**同时**驱动两套：Wwise 的 RTPC 和这个 `AudioMixer` 的公开参数。

**推荐路线 A（Unity 音频）**：作者交声音文件，加载器自己建 `AudioSource` 播，输出接到游戏 `MasterBUS` 混音器的对应分组（`Hero_skill` / `Monster` / `SFX` …）。
这样**音量设置、暂停、切出窗口静音都自动跟游戏一致**，因为游戏改的就是这个混音器（第 1.4 节）。需要的引擎方法都在（第 2.1 节），游戏自己也这么用（Steam 语音、Master Audio）。

**作者交什么**：

- 第 1 阶段：**WAV 文件**放在 mod 目录（PCM 16 / 24 位整数或 32 位浮点，单声道 / 立体声，22.05–48 kHz），写 `path="mod:sounds/xxx.wav"`。不用装 Unity，也不用装 Wwise。
- 第 2 阶段：**资源包里的 `AudioClip`**（Unity 2018.4.36f1 打包，与现有 mod 资源包同一条工具链；游戏自己的设置是 Vorbis 压缩 + Decompress On Load + 44.1 kHz），写 `path="mod:fx.bundle#xxx"`，适合量大 / 时长长的声音。

**路线 B（作者自带 Wwise bank）可行但不推荐先做**：需要作者装 **Wwise 2021.1.12.7973** 授权工具、按约定命名、自己把音量绑到游戏的 `SoundVolume` 参数上；游戏内部 41 条总线的名字拿不到（只知道 `Master Audio Bus`），作者没法直接挂到游戏的音效总线上。好处是能进所有"按预制体路径放声音"的游戏入口（本体音效），留作后期选项（第 3 节）。

**路线 C（Wwise 外部源）不成立**：游戏现有 6939 个声音对象里没有一个是外部源（第 4 节）。

**绕不过的游戏本身限制**（路线 A）：

- `AudioSource` 的 3D 衰减参数 setter 全被裁掉：`minDistance` / `maxDistance` / `rolloffMode` / `SetCustomCurve` / `dopplerLevel` / `spread` 都只能用预制体里序列化好的值，运行时新建的 `AudioSource` 只能用 Unity 缺省（对数衰减，1 m 起衰，500 m 截止，多普勒 1）。
- `PlayOneShot`、`PlayClipAtPoint` 被裁：每个声音一个 `AudioSource`。
- 游戏没打包 `UnityWebRequestAudioModule`：不能运行时解码 ogg / mp3（`UnityWebRequestMultimedia.GetAudioClip`、`DownloadHandlerAudioClip`、`WWW.GetAudioClip` 都不存在）。运行时只能自己解 WAV，压缩格式走资源包。
- Unity 的真实发声数 32（`m_RealVoiceCount`），与游戏自己的 Master Audio 声音共用。

**我们工具链现在加的限制（都能改）**：`sound` 步骤只认别名和 `Res/` 路径（SDK `skillspec.py:520`、`:800–806`）；SDK 只把 `effect` 步骤里的 `mod:` 资源包收进产物（`build.py:331`）；加载器没引用 `UnityEngine.AudioModule.dll`（`GFMod.Loader.csproj:21–35`）；资源包缓存只在 `FireVisuals` 里（`ModFire.cs:571`）。

**最大的不确定点**：Unity 音频的实际听感链路（英雄身上的 `AudioListener` 位置 / 3D 定位是否正确、运行时 `AudioClip.Create` 在本版本是否正常出声、混音器分组能否按名字拿到）全是静态证据，要第 0 阶段的实机探针确认（第 10 节）。

---

## 1. 游戏的音频架构（问题 1）

### 1.1 Wwise（主力）

| 项 | 证据 |
|---|---|
| SDK 版本 **2021.1.12 build 7973** | [文件头] `Plugins/AkSoundEngine.dll` 导出 `CSharp_GetMajorMinorVersion` → 跳到 RVA 0x5B40：`B8 01 00 E5 07 C3` = `mov eax, 0x07E50001`（2021 << 16 \| 1）；`CSharp_GetSubminorBuildVersion` → RVA 0x5B50：`B8 25 1F 0C 00 C3` = 0x000C1F25（子版本 12，build 0x1F25 = 7973）。DLL 无版本资源，PE 时间戳 2023-02-09，内嵌源码路径 `d:\jenkins\ws\wwise_v2021.1\…` |
| bank 格式版本 **140** | [文件头] `StreamingAssets/wwise/Init.bnk` 开头 `42 4B 48 44 20 00 00 00 8C 00 00 00 23 3A C6 50`：`BKHD`、版本 0x8C = 140、bank ID 0x50C63A23 = FNV-1("init")。12 个 `.pck`（`AKPK` 头）里的 34 个 bank 全是 140 |
| 文件 | [资源] `StreamingAssets/wwise/`：`Init.bnk`、`Act_01–04 / Bgm / common / hero / Season / Survival_03 / UI / war / wpn .pck`、`DecodedBanks/English(US)/` |
| 内容规模 | [文件头] 34 个 bank：事件对象 2379 个（不重复 ID 2262 个）、声音对象 6939 个（6825 个 Vorbis `0x00040001`，114 个 Silence 源 `0x00650002`，**外部源 0 个**） |
| 初始化 | [IDA] `AkWwiseInitializationSettings.InitializeSoundEngine`（IDA 0x181461f60；当前 RVA 0xF30DB0，dump:1028922）：`SetBasePath(基路径)`，必要时 `AddBasePath(第二路径)`，`SetDecodedBankPath + AddBasePath(解码目录)`，`SetCurrentLanguage`，再 `LoadInitBank` |
| 载入 bank | [IDA] `AkBankManager.LoadInitBank`（IDA 0x180fe0830；RVA 0x44E1320，dump:1027787）：`LoadBank("Init.bnk")`，再对 `SoundBankMgr.pckLst` 每项 `LoadFilePackage`。普通 bank 由 `BankHandle.DoLoadBank` / `DecodableBankHandle.DoLoadBank` 按名字 `LoadBank`；另有 `AkMemBankLoader`（dump:1033010）走 `LoadBankMemoryView`（IDA 调用者 0x182db3040） |
| 编进 DLL 的插件 | [文件头] 源码路径里的效果器：compressor、expander、fdnreverb、flanger、gain、guitardistortion、harmonizer、meter、parametriceq、peaklimiter、pitchshifter、recorder、reflect、roomverb、stereodelay、timestretch、tremolo、delay；源：silence、sinetone、tonegenerator、audioinput；有 Opus 字串 |
| 总线 | [文件头] `Init.bnk` HIRC：29 条 Bus + 13 条 AuxBus。根是 0xE2B7BC37 = FNV-1("Master Audio Bus")。其余名字用全部字串常量 + 常见词组合做哈希碰撞只认出 `Wpn_Sidechain`（0x9962D207）、`CG`（0x6E772A53），**大部分总线名不可知** |
| 音量 RTPC | [文件头] 游戏参数 ID = 名字的 FNV-1：`MainVolume` 0x6DE28370、`MusicVolume` 0x8BDD39EC、`SoundVolume` 0xE6E60908、`VoiceVolume` 0x18B6FFAF、`AmbientVolume` 0xD363A141 都在 `Init.bnk` 里。挂载：`MainVolume` 在 `Master Audio Bus`；`SoundVolume` 在 7 条总线（0x7274B4C8 等，下面挂着大部分子总线）；`VoiceVolume` 在 0xD31006A4 / 0x349D2B69；`MusicVolume` 在 0xF33E5A26；`AmbientVolume` 在 0xBFFC6828。曲线按布局猜读为 x 0–100 → 音量 −1（静音端）到 0（不衰减）[推断：RTPC 记录的字段布局是按 v140 格式猜的] |

`ID = 名字的 FNV-1 哈希`对事件、bank、总线、游戏参数都成立（Init、Master Audio Bus、5 个 RTPC 名都对上了），这是路线 B 里"按名字对上游戏对象"的基础。

### 1.2 Unity 自带音频（没被禁用，且在用）

| 项 | 证据 |
|---|---|
| 项目设置没关音频 | [资源] `globalgamemanagers` 的 `AudioManager`：`m_DisableAudio: False`、`m_Volume: 1.0`、`Default Speaker Mode: 2`（立体声）、`m_DSPBufferSize: 1024`、`m_RealVoiceCount: 32`、`m_VirtualVoiceCount: 512`、`Doppler Factor: 1.0`。`BuildSettings.m_Version = 2018.4.36f1` |
| 音频模块在包里 | [dump] dump.cs:20 `Image 19: UnityEngine.AudioModule.dll`；`AudioSource`（dump:407165）、`AudioClip`（406932）、`AudioListener`（407069）、`AudioMixer`（407535）、`AudioMixerGroup`（407587）都在 |
| 第三方插件 Master Audio | [dump] `DarkTonic.MasterAudio.*`；游戏的封装 `MasterAudioMgr`（dump:1006352）、`MAUtility`（1006526）、`MAEvent` / `MAGameObj` / `MATriggerBase`（1142714 / 1142743 / 1142792） |
| 正式内容在用 | [资源] 资源索引里 `res/soundma/` 2111 条：`wav/` 1466 个 `AudioClip`、`audioprefab/` 518 个（武器 212、英雄 192、赛季 57、怪物 42…）、`dynamicsoundgroup/` 123 个、`maroot`、`mixer_bus/masterbus`、`json/masteraudiodata`。音频目录如 `heroskill/218_sheep`、`219_squirrel`、`220_lion_big_1p`、`221_deer_1p`、`hero_voc/*`、`wpn/2026`、`monster/2026` |
| 英雄装载时预载 | [IDA] `MasterAudioMgr.PreLoadHeroBank` 的调用者是 `s2cnetaddobject.MakeHeroAddPacket`（IDA 0x1806bbd10）；`MasterAudioMgr.Init`（IDA 0x1807d2af0；RVA 0x72E590）直接解引用 `MasterAudio.Instance`，不存在会空引用——说明正常流程里 Master Audio 一定已经建好 |
| Unity 监听器 | [IDA] `ListenerControl`（dump:1006294，枚举 `Default = 0`、`Hero = 1`）：`OnEnable`（IDA 0x180cb8ad0；RVA 0x446E400）里英雄的 `AudioListener` 启用时关掉缺省监听器，并 `MasterAudio.set_ListenerTrans(英雄监听器)`。`MasterAudio.get_ListenerTrans`（IDA 0x180863030）用 `FindObjectsOfType<AudioListener>` 找活着的监听器 |
| 运行时生成 AudioClip | [IDA] `VoicePlayer`（Steam 语音，dump:962760）：`get_AudioSourceCom`（IDA 0x18163b770）在 `UICamera` 上 `AddComponent<AudioSource>`、`AudioClip.Create("SteamVoice", 5×采样率, 1, 采样率, false)`；`PlayVoice`（IDA 0x18163b0b0）把 16 位 PCM 转浮点后 `SetData`；`Update`（IDA 0x18163b580）里 `Play()` |
| 其它 | [IDA] `DYPublic.UI.PubAudioSource.InitAudioSource`（IDA 0x1824b8cb0）：`AddComponent<AudioSource>` 后设 clip / `outputAudioMixerGroup` / volume / pitch / spatialBlend 等。[资源] `resources.assets` 里有一个带 `AudioListener` 的 Camera；`level1`（updater 场景）里有 7 个 `*_test` 的 `AudioSource`（测试残留） |

**判断**：Unity 音频不只是"没禁用"，而是游戏正式内容的第二条音频管线；如果它不出声，218–221 的技能音和语音、Steam 语音都会是哑的。实际出声仍记为 [待实机]（验证很便宜，第 10 节）。

### 1.3 两套怎么并存

- 音效预制体有统一抽象 `SoundGameObj`（dump:1032112），两个实现：`AkGameObj`（Wwise）与 `MAGameObj`（Master Audio）。游戏的取声入口按路径实例化预制体，再 `GetComponent<SoundGameObj>()` 触发（第 5.4 节）。
- 英雄语音分流：`SoundEffectManager.HeroVoicePlay`（IDA 0x18109dc70；RVA 0xD69250）先问 `HeroAudioData.IsMAHero(当前英雄号)`，是就从表 `heroaudiodata`（`HeroSid → AudioMap`）取路径走 Master Audio，否则走 Wwise 的特效号。
- 音乐另有 `SwitchToMasterAudio / SwitchToWwise`（只切背景音乐的归属）。

### 1.4 游戏音量设置存在哪、怎么生效

- 设置项：`Setting.SettingManager.GetMySettingVal(号)`，[IDA] `SoundEffectManager.InitSound`（IDA 0x18109dff0；RVA 0xD695D0）：400 主音量、401 音乐、402 音效、403 后台播放（值为 2 时 `Utility.AllowPlayAudioInBackGround = true`）、404 语音、405 环境、406 混响开关、407 空仓声开关。
  改设置时发事件 `Setting_Change_Base_<号>`（[IDA] `SoundEffectManager..ctor` IDA 0x1810a1b30）。**取值 0–100**（下面 `SetBusValue` 按整数 0–100 分段）。
- 每项同时改两套（[IDA] `ChangeMainVolume` 0x18109a230、`ChangeSoundVolume` 0x18109a660，RVA 0xD65810 / 0xD65C40）：
  - Wwise：`UnityHelper.AkSoundEngine_SetRTPCValue(名字, 值)`，名字是 `MainVolume / MusicVolume / SoundVolume / VoiceVolume / AmbientVolume`；
  - Unity：`MasterAudioMgr.SetBusValue(参数名, 值)`，参数名是 `MainVolume / MusicVolume / SFXVolume / VoiceVolume`（环境音只走 Wwise）。
- `MasterAudioMgr.SetBusValue`（IDA 0x1807d4140；RVA 0x72FBE0）：把 0–100 按分段曲线换成 dB（100→0、90→−0.5、80→−1.1、70→−1.9、60→−2.8、50→−4.1、40→−5.7、30→−7.9、20→−11.1、10→−16.8、5→−22.7、1→−36.5、0→−80），再 `AudioMixer.SetFloat(参数名, dB)`。
  混音器取自 `MasterAudio.GroupBuses[0].mixerChannel.audioMixer`（`get_AudioMixer` IDA 0x1807d59b0）。
- 混音器本体 [资源] `res/soundma/mixer_bus/masterbus`（`data2454`）：`AudioMixer "MasterBUS"`，分组树
  `Master → { Hero_voc, SFX, Music }`；`SFX → { Standby, UI(→ducking), Hero_skill(→season), AMB, Wpn_2D, Wpn_3D, Monster, Hero_skill_3D, FX(→reverb), Player_3P }`。
  公开参数 9 个，其中 4 个的 CRC32 对上：`MainVolume`→Master 音量、`VoiceVolume`→Hero_voc 音量、`SFXVolume`→SFX 音量、`MusicVolume`→Music 音量（其余 5 个是效果器参数，名字没对上）。
- 失焦：[IDA] `AkSoundEngineController.ActivateAudio`（IDA 0x183b895c0；RVA 0x3B980D0）在失去 / 恢复焦点时 Wwise `Suspend / WakeupFromSuspend`，同时 `AudioListener.volume = 0 / 1`。暂停：`MasterAudioMgr.GamePause / GameResume` 设 `AudioListener.pause`。

**所以**：一个 `AudioSource` 只要 `outputAudioMixerGroup` 指向 `MasterBUS` 的 `SFX` 或其子分组，就自动受"主音量 × 音效音量"控制；指向 `Hero_voc` 受"主音量 × 语音音量"控制；不接混音器则只受失焦 / 暂停影响，**不跟随音量滑条**。

---

## 2. 路线 A：运行时用 Unity 音频播 mod 的声音（问题 2）

### 2.1 需要的方法：在游戏里保留着（dump）

| 方法 | dump 行 | 游戏自己的用法 |
|---|---|---|
| `GameObject.AddComponent(Type)` | 371376 | `VoicePlayer`、`PubAudioSource` 加 `AudioSource` |
| `AudioSource.set_clip / set_volume / set_pitch / set_loop / set_priority` | 407242 / 407210 / 407218 / 407296 / 407386 | `PubAudioSource.InitAudioSource` |
| `AudioSource.set_outputAudioMixerGroup` | 407250 | `PubAudioSource.InitAudioSource` |
| `AudioSource.set_spatialBlend`（2D / 3D） | 407324 | 同上 |
| `AudioSource.Play()` / `Play(ulong)` / `Stop` / `get_isPlaying` | 407258 / 407254 / — / 407288 | `VoicePlayer.Update` |
| `AudioClip.Create(name, lengthSamples, channels, frequency, stream)` | 406988 | `VoicePlayer.get_AudioSourceCom` |
| `AudioClip.SetData(float[], int)` | 406985 | `VoicePlayer.PlayVoice` |
| `AudioClip.get_length / get_samples / get_frequency` | 406932 段 | `VoicePlayer.Update` |
| `AudioMixerGroup.get_audioMixer`、`AudioMixer.SetFloat / GetFloat` | 407587 段 / 407559 段 | `MasterAudioMgr` |
| `AudioListener.get_volume / set_volume / set_pause` | 407082 / 段内 / 407094 | `ActivateAudio`、`GamePause` |
| `Resources.FindObjectsOfTypeAll(Type)`、`Object.FindObjectsOfType(Type)` | 378745 / 380667 | 加载器已在用（`ModMaterials.cs:662`、`Looks.cs:342`） |
| `AssetBundle.LoadFromFile / LoadAsset(name, Type)` | — | 加载器已在用（`ModFire.cs:578/589`） |
| `MasterAudio.get_Instance / get_GroupBuses / GrabBusByName`、`GroupBus.mixerChannel` | 1140077 / 1140062 / 1139642 / 1137108（字段 0x40） | `MasterAudioMgr.get_AudioMixer` |

### 2.2 被裁掉的（调用会抛 `Method unstripping failed`，`StrippedCheck` 会拦）

| 方法 | 影响 |
|---|---|
| `AudioSource.PlayOneShot`、`AudioSource.PlayClipAtPoint` | 每个声音单独一个 `AudioSource` 对象 |
| `AudioSource.set_minDistance / set_maxDistance / set_rolloffMode / SetCustomCurve / set_dopplerLevel / set_spread`（只剩 `get_minDistance` 407398、`get_maxDistance` 407402、`get_rolloffMode` 407406、`GetCustomCurve`） | 运行时新建的 `AudioSource` 只有 Unity 缺省衰减（对数、1 m、500 m、多普勒 1）。要别的衰减只能用**序列化在预制体里的值**（作者资源包里的预制体，或平台自带的模板预制体） |
| `AudioClip.GetData / LoadAudioData / get_channels / get_loadState` | 只影响读回，不影响播放 |
| `AudioMixer.FindMatchingGroups` | 分组只能按对象名找（`FindObjectsOfTypeAll<AudioMixerGroup>` 或 Master Audio 的 `GroupBuses`） |
| 整个 `UnityWebRequestAudioModule` 不在包里（dump.cs:1–88 的程序集列表没有它）；`WWW`（dump:420816）只剩 bytes / text / texture | 不能运行时解码 ogg / mp3；interop 目录里虽然有 `UnityEngine.UnityWebRequestAudioModule.dll`（按完整 Unity 生成），调用必失败 |

### 2.3 声音从哪来

1. **mod 目录里的 WAV，运行时解码**：加载器读文件、解析 RIFF（纯函数，可在 `loader.tests` 离线测）、转成交错浮点，`AudioClip.Create(名, 帧数, 声道, 采样率, false)` + `SetData`。与游戏 `VoicePlayer` 同一条路。
   代价是内存按未压缩浮点算（44.1 kHz 立体声 10 秒约 3.5 MB），所以要在构建期给时长 / 总量设上限（这是**我们工具链的限制**，可调）。
2. **资源包里的 `AudioClip`**：`AssetBundle.LoadAsset(名, AudioClip)`。游戏自己的 1466 个就是这样：[资源] `data2476` / `data2741` 抽样 22 个全是 `m_CompressionFormat = 1`（Vorbis）、`m_LoadType = 0`（Decompress On Load）、44100 Hz、预载。作者在 `modkit/unity` 工程里导入 wav / ogg 即可。
3. **作者资源包里带 `AudioSource` 的预制体**：衰减参数在 Unity 编辑器里设好、序列化进包，是绕开"衰减 setter 被裁"的唯一办法（第 2.5 节）。

运行时解 ogg / mp3：游戏本身做不到（2.2），要自带托管解码器——不建议，压缩格式走资源包。

### 2.4 音量联动

- 拿分组：`Resources.FindObjectsOfTypeAll(AudioMixerGroup)` 里按 `name` 取，并核对 `audioMixer.name == "MasterBUS"`（混音器随 Master Audio 根对象常驻；`GameReady` 之后取）。也可以 `MasterAudio.GrabBusByName(总线名).mixerChannel`，但 Master Audio 的总线名与混音器分组名是否相同没核对 [待实机]。
- `audioSource.outputAudioMixerGroup = 分组`，之后音量全由游戏维护（1.4 节），平台不需要读设置、不需要监听设置事件。
- 建议的分组约定：英雄技能 2D → `Hero_skill`、3D → `Hero_skill_3D`；武器 → `Wpn_2D` / `Wpn_3D`；怪物 → `Monster`；英雄语音 → `Hero_voc`；界面 → `UI`。
- 拿不到分组 = 平台前提不成立：记 `GFDIAG sound bus-missing …`、这次不播。**不要退到不接混音器直接播**——那样声音不跟音量滑条，玩家调到 0 还在响。

### 2.5 3D 定位

- 监听器在英雄身上（`ListenerControl` 的 Hero 类型，1.2 节）；`AudioSource` 放在技能步骤的位置（`at=end/hits/self`），`spatialBlend = 1`。施放者自己的 1P 音（`at=self`、`for=self`）用 2D（`spatialBlend = 0`），与游戏 `_1p` / `_3p` 分开的习惯一致。
- 衰减：运行时新建的只能用 Unity 缺省（对数衰减从 1 m 开始，10 m 处约 −20 dB）。游戏 Master Audio 的 `AudioSource` [资源 `data2429`]：45 个"对数 / min 10 / max 500"、8 个"自定义曲线 / 10 / 150"、4 个"自定义 / 5 / 100"。
  想要接近游戏的听感，要用预制体里序列化好的模板：可以是作者自己的预制体（2.3 第 3 条），或平台自带一个"衰减模板"资源包（`near / mid / far` 几个预设）。**加载器产物目前不带任何资源包**（`loader/out/plugins/GFMod.Loader/` 只有 dll、`bootstrap.b64`、`runtime/`），带模板包是新增的打包环节。
- 多普勒不能关（setter 被裁），但游戏自己的 Master Audio 音源也是多普勒 1.0（[资源] 同上），表现与原版一致。

### 2.6 发声数

Unity 真实发声 32 个（[资源] `m_RealVoiceCount`），与游戏的 Master Audio 声音共用；超过的按优先级变成虚拟发声。平台要限制同时存在的 mod 声音数（例如同一个技能的命中音最多 3 个，现有 `sound` 步骤已经这么做：`ModSkills.cs:1244`），并设 `priority`。

### 2.7 现状旁证

`effect` 步骤已经支持 `mod:<包>.bundle#<预制体>`（`ModFire.cs:475` `ModEffect` → `FireVisuals.FromBundle` → `Instantiate`）。作者如果在预制体上挂一个勾了 Play On Awake 的 `AudioSource`，**现在很可能就能出声** [推断，未实机]，只是没接混音器、不跟音量滑条，所以不能当正式写法。

---

## 3. 路线 B：作者自带 Wwise SoundBank（问题 3）

### 3.1 能做到什么

- 需要的接口都保留着 [dump]：`AkSoundEngine.LoadBankMemoryCopy(IntPtr, uint, out uint)`（1017778）、`LoadBankMemoryView(…)`（1017775）、`LoadBank(string, out uint)`（1017769）、`UnloadBank(uint, IntPtr)`（1017796）、`AddBasePath`（1018417）、`SetBasePath`（1018408）、`LoadFilePackage`（1018414）、`PostEvent(uint, GameObject)`（1018615）、`PostEvent(string, GameObject)`（1018627）、`RegisterGameObj(GameObject)`（1018567）、`SetObjectPosition(GameObject, Transform)`（1018579）、`SetRTPCValue(string, float)`（1017913）、`GetMajorMinorVersion`（1018495）、`get_AK_SOUNDBANK_VERSION`。
  `AkSoundEngine` 在 `Assembly-CSharp` 里（dump:1016991，interop 是 `Assembly-CSharp.dll`，没有单独的 `AK.Wwise.dll`），原生导出 `CSharp_LoadBankMemoryCopy__SWIG_0/1`、`CSharp_AddBasePath` 等都在 `AkSoundEngine.dll` 里 [文件头]。
- 载入方式：
  - **内存载入（推荐）**：加载器读 mod 目录里的 `.bnk`，`Marshal.AllocHGlobal` 拷进去，`LoadBankMemoryCopy`（引擎自己再拷一份，调用后可释放）。[IDA] 旧库里 `LoadBankMemoryCopy` 没有游戏调用者，`LoadBankMemoryView` 由游戏的 `AkMemBankLoader` 用。内存载入的 bank **不能有流式媒体**，作者要把媒体全部嵌进 bank。"Copy 版对输入缓冲没有对齐要求、调用后可释放"来自 Wwise SDK 文档的一般约定，本机没核对。
  - 路径载入：`AddBasePath(mod 目录)` + `LoadBank(名字)`。游戏自己就用 `AddBasePath`（[IDA] 0x181462264、0x1814622b6），所以多基路径可用；但加进去的目录对**所有**按名字找文件的载入都生效，mod 目录里一个同名文件（例如 `Init.bnk`、和游戏同名的 bank）就可能被游戏误用，搜索顺序也没核对 [待实机]。不建议。
- 发声：在发声物体上加 `AkGameObj`（游戏类，可以 `AddComponent`）或 `RegisterGameObj` + `SetObjectPosition`，再 `PostEvent(事件号, 物体)`。监听器用游戏的 `AkAudioListener`。
- **能进"按预制体路径放声音"的游戏入口**：mod 资源包里放一个挂 `AkGameObj + AkEvent` 的预制体（这两个类的桩已经在 `modkit/unity` 的 `GameStubs` 里，见 `unity/README.md` 与 `dev/build/stubs/out/`），由 `ModResources` 按 mod 自己的路径交出，就满足游戏对 `SoundGameObj` 的要求（5.4 节）。这是路线 B 相对路线 A 的主要优势。

### 3.2 作者要满足的约束

| 约束 | 依据 / 说明 |
|---|---|
| 授权工具 **Wwise 2021.1.12.7973**（Windows） | 1.1 节版本证据。bank 版本必须是 140，构建期读 `BKHD` 核对（不靠"作者说用了哪个版本"） |
| 不能带 / 不能重载 `Init.bnk` | 重载会换掉游戏的总线与 RTPC 配置。构建期拒绝名为 Init 或含 `INIT` / `STMG` 块、含总线对象（HIRC 类型 0x08 / 0x12）的 bank |
| 事件名、bank 名要唯一（建议 `<mod id>_` 前缀） | ID = 名字的 FNV-1。构建期与游戏的 2262 个事件号、34 个 bank 号（+ Init）比对；加载器再查 mod 之间的冲突。**不能用和原版同名的事件 / bank 覆盖原版**（违反"不顶替原版 ID"） |
| 输出总线只能用名字能对上的 | 只有 `Master Audio Bus` 确定存在（0xE2B7BC37）。挂在它下面只受**主音量**控制；要跟随**音效**滑条，作者得在顶层对象上把音量绑到游戏参数 `SoundVolume`（0–100，0 端静音、100 端 0 dB），构建期解析 HIRC 核对每个顶层对象都绑了 0xE6E60908——这条校验写起来不小 |
| 引用了 `Init.bnk` 里没有的总线 ID 会怎样 | 没查到，[待实机] |
| 只能用 DLL 里编进去的插件 | 1.1 节的效果器 / 源列表；编解码 Vorbis / PCM / ADPCM / Opus（PCM / ADPCM 内建是 [推断]）。构建期按插件 ID 核对 |
| 授权条款 | Audiokinetic 对非商业 / 小预算项目的免费授权是否覆盖"给商业游戏做 mod 并分发 bank"——**没有核实** |

### 3.3 评价

可行，但作者成本高（装特定版本的 Wwise、按约定建工程、手工绑音量参数），平台要写 bnk / HIRC 解析与一串校验；对"技能里放个音效"这种主需求，路线 A 更省事、更可控。路线 B 值得留到"作者需要 Wwise 的能力（随机容器、RTPC 驱动、混响发送）"或"必须进游戏的预制体音效入口"时再做。

---

## 4. 路线 C：Wwise 外部源（问题 4）

- [文件头] 34 个 bank 的 6939 个声音对象里，插件 ID 为外部源（`0x00C80002`）的是 **0 个**；全部是 Vorbis（6825）和 Silence 源（114）。**游戏没有可复用的外部源事件**，不能"拿现成事件塞自己的 wav"。
- 接口本身在：`AkExternalSourceInfo`（dump:1020429）、带外部源数组的 `PostEvent` 重载、原生 `CSharp_AkExternalSourceInfo_*`。但外部源只在作者自己的 bank 里有意义，而且外部源文件也要用 Wwise 工具转成 `.wem`——相对路线 B 没有好处。**不采用。**

---

## 5. 接入点（问题 5）

### 5.1 加载器现状

- `sound` 步骤：`ModSkills.cs:1238–1258`——`SkillMath.FxPath`（`SkillModel.cs:386`，别名 → 路径）后，对至多 3 个位置调 `CActionBase.SoundEffectNew(Skill, () => DYResourceManager.CreateObjectAsyncForSkill(sid, path), pos, …)`，再交给 `SoundWatch.Add`。
  枪口版 `MuzzleSound`：`ModFire.cs:459`。`SoundWatch`：`SkillPresent.cs:478–555`（之后几帧看 `AkEvent.playingId`，没 Post 就自己 `ExecTrigger()`；日志 `skill sound result …`）。
- `effect` 的 `mod:` 写法：`SkillMath.ModRef`（`SkillModel.cs:122`，`mod:<相对路径>.bundle#<资源名>`，拒绝 `..` 与绝对路径）→ `ModEffect`（`ModFire.cs:475`）→ `FireVisuals.FromBundle`（`ModFire.cs:571–611`，按完整路径缓存 `AssetBundle`、失败记 `fire bundle load-failed`、预制体材质经 `ModMaterials`）。
- 资源路径拦截：`ModResources.cs`（文件头注释列了全部入口：`Load / LoadAsync / CreateGameObject / CreateObjectAsync / IsAssetExists / CreateObjectAsyncRight / LoadAsyncObjectList`），目前服务英雄模型（`HeroAssets`）与 mod 地图（`MapAssets`）。
- 同一个资源包文件 Unity 只能载一次：`ModMaterials.cs:657` 的注释（"Unity 会拒绝同一个包载两次"）。现在 `FireVisuals`、`HeroAssets`、`Looks`、`MapAssets`、`CSharpPluginsGame` 各有自己的包缓存（`ModFire.cs:578`、`HeroAssets.cs:57`、`Looks.cs:291`、`MapAssets.cs:71`、`CSharpPluginsGame.cs:615`）。
- 工程引用：`GFMod.Loader.csproj:21–35` 没有 `UnityEngine.AudioModule.dll`，用 `AudioSource` 前要加（interop 目录里有）。

### 5.2 SDK 现状

- 规格（单一数据源）：`sdk/gfmod_sdk/skillspec.py:520`（`sound`：`path` 类型 `'str'`、`at`、`for`）、`:553–561`（音效别名）、`:800–806`（`'str'` 只认别名与 `Res/`；`'fx'` 才认 `mod:`）、`:1207 visual_ok`、`:1217 mod_bundle_of`、`:1640`（怪物技能的 `sound`）。运行时的 `_skillspec.py` 是逐字副本。
- 产物收集：`build.py:331 _collect_skill_bundles` 只看 `effect` 步骤与节点的 `visual / trail`。
- 版本门槛：`sdk/gfmod_sdk/data/loader_features.json`（当前 `loader_version` 0.6.0）。功能表按 client.json 的**键路径与枚举取值**算 `min_loader`，不认字符串前缀——`path` 的取值从 `Res/…` 变成 `mod:…` 时旧加载器拦不住。所以新写法要在产物里落成**新键**（见 8.3），才能被功能表登记、递增版本。

### 5.3 `sound` 加 `mod:` 应复用什么

- 写法与解析：复用 `mod:` 前缀与 `ModRef` / `mod_bundle_of`（资源包形式）；WAV 文件形式 `mod:<相对路径>.wav` 需要在两边各加一个同样规则的解析（不许 `..`、绝对路径，扩展名白名单），放进同一个权威规格。
- 资源包：**必须与 `FireVisuals` 共用同一个包缓存**——作者很可能把特效和声音打进同一个包，第二处 `LoadFromFile` 会失败。建议把 `FireVisuals.bundles / failed` 抽成一个独立的 mod 资源包持有者，特效与声音都从它取（与 `ModMaterials` "已载入的包按名字找"一致）。
- 产物收集：`_collect_skill_bundles` 加上 `sound` 步骤；WAV 文件同样经 `_inside` 校验后原样带进产物。
- 诊断：沿用 `SkillDiag.Log` 的限次日志，新关键字登记到 `gfmod-debug` 的诊断总表。

### 5.4 英雄 / 怪物本体音效来自哪里

| 声音 | 来源 | 播放入口 | 对预制体的要求 |
|---|---|---|---|
| 英雄语音 8 种：受击 BeHurt、冲刺 Dash、死亡 Die、濒死 Dying、击杀 KillEnemy、脱险 InSafe、危险 InDanger、拾取 PickUp（`GO_ENUM.HeroVoice`） | Master Audio 英雄：表 `heroaudiodata`（`heroaudiodataclass` dump:1490539：`HeroSid`、`AudioMap: Dictionary<string,string>`）经 `HeroAudioData.GetHeroVoice`；其它英雄：`SoundEffectManager.heroVoiceMap` 写死的特效号（..ctor：BeHurt 9086、Dash 9143、Die 9071、Dying 9138、KillEnemy 9074、InSafe 9075、InDanger 9070、PickUp 9079）→ `CreateVoiceSelfHero` | `HeroVoicePlay`（IDA 0x18109dc70）。受击语音由 `CreateHurtSound`（IDA 0x18109c5b0）每 3 秒最多一次触发；它还按护盾 / 护甲放 9102 / 9103 两个受击音 | Master Audio 路径经 `MAUtility.CreateAudio`（IDA 0x1806e4040）：实例化后**必须**有 `SoundGameObj`，否则空引用（调虚方法 `OnCustomTrigger("Restart")`） |
| 怪物死亡 | `modeldata.DisappearSound`（`modeldataclass` dump:1490379，偏移 0x50） | `OCMonsterSound.DeadView`（IDA 0x1818188f0）→ `EffectManager.AddBuildDestoryEff`（IDA 0x18199b030）→ `SoundEffectManager.CreateVoice3D(path, pos, 2)` → `CreateVoice`（IDA 0x18109cad0） | `CreateVoice` 对 `SoundGameObj` **可有可无**：有 `AkGameObj` 设英雄开关、有别的 `SoundGameObj` 触发 `Restart`，都没有也照样实例化、2 秒后回收 |
| 怪物移动 / 动作循环音 | `modeldata.MovementSound`（偏移 0x58） | `OCSoundBase.GetMusicPath`（IDA 0x18181d5e0）→ `CreateActionSound`（IDA 0x18181cea0）：池里实例化、`GetComponent<SoundGameObj>` 存起来、`AkGameObj` 设开关 | 后续怎么用这个 `SoundGameObj`（为空时是否判空）没追完 |
| 英雄跳跃 / 落地 | `modeldata.SoundEffectInfo[0]`（`SoundEffectInfoSub` dump:1491011：`HeroJumpUp / HeroJumpDown / HeroJumpHighDown`…）；英雄动作音前缀写死 `Res/Sound/model/HeroActionSoun…`（`OCHeroSound.GetMusicPath` IDA 0x1818180a0） | — | — |
| 武器开火 / 切枪 / 待机 | `SoundEffectInfoSub` 的 `WeaponFireSound / SniperSound / TeammateFireSound / SwitchWeapon / StandBySound`（`weapon_fire.md` 第 126 行） | — | — |
| 怪物受击 | **没追到**，推测来自命中特效 / 武器命中表而不是怪物本体 | — | — |

从零英雄的这些字段目前共用 1001 那一行（`hero_from_scratch.md` 第 69 行）；从零怪物沿用模板（`monster_tables.md` 第 128 行）。

**让本体音效指到 mod 的声音，有三种接法**（第 3 阶段再定，见 9 节）：

1. **挂钩子**（推荐先做）：只对 mod 自己的英雄号 / 怪物号生效。例如 `HeroVoicePlay` 前缀补丁——当前英雄是声明了语音的 mod 英雄时，用平台播放器播 `Hero_voc` 分组、跳过原版；怪物在 `OCMonsterSound.DeadView` 上按 mod 怪物号播死亡音（同时把它 modeldata 行的 `DisappearSound` 置空，免得模板的死亡音也响）。不碰原版英雄 / 怪物，与"新增与修改分开"一致。
2. **路径接法**：mod 的 modeldata / heroaudiodata 行（mod 自己的号）里写 mod 自己命名空间的路径，由 `ModResources` 交出预制体。只对容忍"没有 `SoundGameObj`"的入口（`CreateVoice`）能用不挂游戏脚本的 `AudioSource` 预制体；`MAUtility.CreateAudio` 必须有 `SoundGameObj`。
   对象池复用时，勾了 Play On Awake 的 `AudioSource` 重新启用会不会再响 [推断：会，未核实]；交出前要把预制体上的 `AudioSource` 接到混音器分组（类似 `ModMaterials` 换 shader）。
3. **用游戏的脚本类**：预制体挂 `AkGameObj + AkEvent`（路线 B，桩已有）或 `MAGameObj + MAEvent` + 自己注册的 Master Audio 动态分组（要再生成 `DynamicSoundGroupCreator / DynamicSoundGroup / SoundGroupVariation` 一批桩，并往静态字典 `MasterAudioMgr.GroupNamePrefabDict` 里加项——多方共享的静态状态，要有持有者）。成本最高。

替换**原版**英雄 / 怪物的声音属于"修改原版内容"，应另起 `@patch_*` 一类的声明，不在本方案里；任何做法都不能把 mod 内容写成原版号。

---

## 6. 联机（问题 6）

- 声音是各客户端本地的表现。现有 `for`（`self / all / others`，武器技能缺省 `all`、英雄技能缺省 `self`，怪物技能固定 `all`，`skillspec.py:502–505`、`:1640`）已经决定谁听得到；施放与节点事件本来就同步到各客户端，**不需要逻辑层再同步任何东西**。
- 所有客户端都有同样的声音文件：联机指纹包含 mod 的全部文件（`ModScanner.cs:1168–1180`，只有标了 `optional` 的英雄模型包例外）。如果以后想让声音文件不进指纹（像可选模型一样），要单独设计，本方案不做。
- 路线 B 的 bank 也是每个客户端各自载入（`GameReady` 时）。

---

## 7. 路线对比

| | A：Unity 音频（推荐） | B：自带 Wwise bank | C：外部源 |
|---|---|---|---|
| 可行性证据 | 音频模块没禁用；所需方法全保留（2.1）；游戏自己用 `AudioClip.Create + SetData`（Steam 语音）和资源包 `AudioClip`（Master Audio 1466 个）；音量经 `MasterBUS` 混音器生效（1.4） | 所需 API 保留（3.1）；版本、ID 规则、总线根名、音量参数名都已核实（1.1） | 游戏没有外部源事件（4） |
| 作者成本 | 低：放 WAV；或用现有的 Unity 2018.4 工程打 `AudioClip` | 高：装 Wwise 2021.1.12.7973、按约定命名、嵌媒体、手工绑 `SoundVolume` | — |
| 平台成本 | 中：WAV 解码、播放器与对象池、混音器分组查找、SDK 校验、包缓存共用 | 高：bnk / HIRC 解析与校验（版本、ID 冲突、总线、插件、音量绑定）、内存载入与卸载 | — |
| 音量 / 暂停 / 失焦 | 接混音器后与游戏完全一致 | 主音量自动；音效音量要作者绑参数 | — |
| 3D | 缺省衰减固定（setter 被裁），要模板预制体 | 与原版一致（Wwise 衰减） | — |
| 能进本体音效入口 | 钩子方式可以；路径方式只限部分入口 | 能（`AkGameObj + AkEvent` 预制体） | — |
| 主要风险 | 32 个真实发声共用；1P / 3P 监听位置 [待实机] | 未知总线 ID 的行为、授权条款、作者出错难排查 | — |

---

## 8. 推荐方案的声明草案（路线 A）

### 8.1 写法

```python
@skill(sid=9301, ...)
class Slam:
    show = {
        "start": [
            {"do": "sound", "path": "mod:sounds/slam_whoosh.wav"},                    # 施放者自己听（英雄技能缺省 for=self，at=self → 2D）
        ],
    }
    class Node1(...):
        show = {
            "hit": [
                {"do": "sound", "path": "mod:sounds/slam_boom.wav", "at": "end", "for": "all",
                 "volume": 0.8, "pitch": [0.95, 1.05]},                                 # 每个客户端在落点听到 3D 声
                {"do": "sound", "path": "mod:fx.bundle#slam_tail"},                     # 第 2 阶段：资源包里的 AudioClip（或带 AudioSource 的预制体）
            ],
        }
```

| 参数 | 取值 | 缺省 |
|---|---|---|
| `path` | 现有：别名 / `Res/Sound/…`（照旧走游戏的 Wwise 预制体）；新增：`mod:<相对路径>.wav`、`mod:<相对路径>.bundle#<资源名>` | `sound_explosion` |
| `at` / `for` | 同现在 | 同现在 |
| `volume` | 0–1，乘在分组音量上 | 1 |
| `pitch` | 数或 `[最小, 最大]`（每次随机） | 1 |
| `bus` | `skill` / `weapon` / `monster` / `voice` / `ui` | 英雄技能 `skill`、武器技能 `weapon`、怪物技能 `monster` |
| `space` | `2d` / `3d` | `at=self` 且只有施放者自己听 → `2d`，其它 → `3d` |

`bus` + `space` 落到分组：`skill` → `Hero_skill` / `Hero_skill_3D`，`weapon` → `Wpn_2D` / `Wpn_3D`，`monster` → `Monster`，`voice` → `Hero_voc`，`ui` → `UI`。分组名表只在权威规格里写一份（`skillspec.py`，经 `spec_export` 进 `Spec.g.cs`）。

### 8.2 文件放哪

- WAV：mod 目录下任意子目录（建议 `sounds/`），构建原样拷进产物；随 mod 分发，进联机指纹。
- 资源包：同现有 `effect` 的资源包，放 mod 目录。用户提供的素材照 `AGENTS.md` 的规定不入库（示例 mod 用程序生成的测试音或可公开的素材）。

### 8.3 产物里的样子（为了让功能表能拦旧加载器）

SDK 把 `path="mod:…"` 规范化成新键，例如 `{"do": "sound", "clip": "sounds/slam_boom.wav", "bus": "skill", "space": "3d", "volume": 0.8, "pitch": [0.95, 1.05], "at": "end", "for": "all"}`，
`clip` 资源包形式写 `"fx.bundle#slam_tail"`。新键 `clip / bus / space / volume / pitch` 与 `bus / space` 的取值登记进 `loader_features.json`（`since` = 新版本），递增 `loader_version` 并加 `SNAPSHOTS`；`VersionTests` 核对加载器的步骤参数。

### 8.4 构建期校验（SDK）

- 路径：在 mod 目录内（复用 `_inside`）、文件存在、扩展名 `.wav` 或 `.bundle#名`。
- WAV（纯函数，离线测）：RIFF / WAVE；`fmt` 为 PCM（8 / 16 / 24 / 32 位整数）或 IEEE 浮点 32 位（含 `WAVE_FORMAT_EXTENSIBLE` 的这两种子格式）；1–2 声道；8–48 kHz；时长 > 0 且不超过上限（例如 30 秒）；整个 mod 的解码后总量上限。上限是工具链的选择，写进文档并可调。
- 资源包：文件存在；如果有 `build_bundle.sh` 产出的清单（`<包名>.json`），核对资源名存在且类型是 `AudioClip` 或含 `AudioSource` 的预制体。
- 参数范围、`bus` / `space` 枚举，怪物技能同一套（`MONSTER_STEPS` 的 `sound` 同步加参数）。
- 运行时 `_skillspec.py` 同一份校验（逐字副本）。

### 8.5 加载器（新文件，职责单一）

- `ModAudio.cs`：
  - 声音缓存：键 = mod 目录 + `clip`。WAV 首次使用时（主线程、`GameReady` 之后，不在插件加载期）解码并 `AudioClip.Create + SetData`；资源包形式从共用的包持有者 `LoadAsset`。可选在 `GameReady` 预热本局用到的声音，避免首次卡顿。
  - 分组：`GameReady` 后按名字找 `MasterBUS` 的分组，找不到记 `GFDIAG sound bus-missing` 且不播（2.4）。
  - 播放：`AudioSource` 对象池（每个声音一个对象），设 clip / 分组 / 音量 / 音高 / `spatialBlend` / 优先级，`Play()`，按 `clip.length / pitch` 到点回收；同时存在的 mod 声音设上限。
  - 资源包里的预制体形式：实例化后把其中每个 `AudioSource` 接到声明的分组（衰减等参数用预制体自己的）。
- `WavDecode`（纯函数）：RIFF 解析 → (声道, 采样率, 交错浮点)；`loader.tests` 用 SDK 测试同一组样本文件（两层同一份测试数据）。
- `ModSkills.cs` 的 `sound` 分支：有 `clip` 时交给 `ModAudio`，否则保持现有 `SoundEffectNew` 路径（`SoundWatch` 只管游戏预制体）。`MuzzleSound` 同理（挂在枪口 Transform 下）。
- 加 `UnityEngine.AudioModule.dll` 引用；`StrippedCheck` 会核对新引用的方法（2.2 那些被裁的不能用）。
- 日志：`GFDIAG sound mod sid=… clip=… bus=… space=… result=played|clip-error|bus-missing|limit`。

---

## 9. 分阶段方案

| 阶段 | 交付 | 成本 | 风险 | 实机验证点 |
|---|---|---|---|---|
| 0：实机探针 | 一个只在开发机用的测试 C# 插件 mod（或临时诊断）：列监听器、混音器分组，播一个运行时生成的测试音（第 10 节） | 小（半天） | 无（只读 + 播一声） | 听到测试音；拖音效滑条时测试音跟着变；切出窗口静音；日志里分组名与 1.4 节一致 |
| 1：`sound` 支持 `mod:<文件>.wav` | SDK 规格 / 校验 / 产物收集；加载器 `ModAudio` + `WavDecode` + 分组路由 + 2D / 缺省 3D；英雄技能、武器技能、怪物技能、枪口；示例 mod 一个；`gfmod-skill` / `gfmod-monster` / `gfmod-debug` / `skill_from_scratch.md` 同批更新；版本递增 | 中（2–3 天） | 3D 用 Unity 缺省衰减，远处偏小；首次解码卡顿 | 自己 / 队友 / 怪物技能各听一次；`for` 三种取值在联机下各自谁听到；音效滑条 0 时完全无声；连续施放不超过上限；切图 / 退局后对象被回收 |
| 2：资源包声音与衰减 | `mod:<包>.bundle#<AudioClip 或预制体>`；特效与声音共用的 mod 资源包持有者（重构 `FireVisuals` 的包缓存）；可选：平台衰减模板包（`near / mid / far`，要新增"加载器带资源包"的打包环节） | 中 | 包缓存重构碰到现有特效 / 弹体代码；模板包是新打包环节 | 同一个包里既有特效又有声音时两者都正常；预制体上设的衰减生效（站远站近对比） |
| 3：本体音效 | 从零英雄 `voices={...}`（8 种 `HeroVoice`），加载器对 mod 英雄号挂 `HeroVoicePlay` 前缀补丁；从零怪物 `sounds={"die": …, "move": …}`，挂 `OCMonsterSound.DeadView` 等并清掉模板的路径字段；先补查"怪物受击音"的来源 | 中–大（取决于 5.4 的接法） | 补丁目标的初始化期安全（`InitSafetyTests`）；只对 mod 号生效的判定；`MovementSound` 的循环 / 停止时机 | 受击 3 秒节流与原版一致；死亡音在死亡点；原版英雄 / 怪物的声音不受影响 |
| 4（可选）：Wwise bank | `wwise:<bank>/<事件>` 写法；构建期 bnk 校验（版本 140、非 Init、无总线、ID 冲突、插件、`SoundVolume` 绑定）；`LoadBankMemoryCopy` 载入与卸载；`AkGameObj + AkEvent` 预制体经 `ModResources` 交给游戏入口 | 大 | 未知总线 ID 的行为；授权；作者排错难 | 测试 bank 载入返回 `Success`；事件 `playingId != 0`；主音量、音效音量都起作用；与其它 mod / 原版事件无冲突 |

---

## 10. 待实机确认事项

开发控制台（`gfmod run`）跑的是逻辑层 Python，碰不到 Unity 对象；客户端检查要用 mod 的 C# 插件（`gfmod-csharp`，开发期可 `gfmod csharp-reload`）。探针思路（只用 2.1 节保留的方法，`GameReady` 之后在主线程执行）：

```csharp
// 1. 监听器
var ls = UnityEngine.Object.FindObjectsOfType(Il2CppType.Of<AudioListener>());
// 记下每个的 gameObject.name、enabled、所在层级；判据：战斗中恰好 1 个启用，且在英雄 / 相机上

// 2. 混音器分组
var gs = Resources.FindObjectsOfTypeAll(Il2CppType.Of<AudioMixerGroup>());
// 记下 name 与 audioMixer.name；判据：有 MasterBUS 的 Master / SFX / Hero_skill / Hero_skill_3D / Monster / Hero_voc …
// 对 MasterBUS 调 GetFloat("SFXVolume", out v)，与设置里的音效值按 1.4 节曲线比对；再列 MasterAudio.GroupBuses 的 busName 与 mixerChannel.name

// 3. 运行时生成的测试音
var clip = AudioClip.Create("gfmod_probe", 22050, 1, 44100, false);
var buf = new Il2CppStructArray<float>(22050);      // 0.5 秒 440 Hz、幅度 0.3 的正弦
clip.SetData(buf, 0);
var go = new GameObject("gfmod_probe");
var src = go.AddComponent<AudioSource>();
src.clip = clip; src.outputAudioMixerGroup = sfx; src.spatialBlend = 0f; src.Play();
// 判据：听到；src.isPlaying 为 true；拖"音效"滑条音量跟着变；滑到 0 无声；切出窗口无声

// 4. 3D：把 spatialBlend 设 1、放在英雄前方 2 m / 20 m 各播一次，听左右与远近
// 5. Wwise：记下 AkSoundEngine.GetMajorMinorVersion()、GetSubminorBuildVersion()、AK_SOUNDBANK_VERSION（应为 0x07E50001、0x000C1F25、140）
```

需要确认的事：

1. Unity 音频确实出声、混音器分组能按名字拿到、音量滑条经混音器生效（上面 1–3）。顺带用英雄 218–221 放技能 / 被打，确认游戏自己的 Master Audio 声音在响。
2. 战斗中 Unity 监听器的位置与朝向（1P 下左右声道是否正确）、大厅 / 局内切换时缺省监听器与英雄监听器的交替（`ListenerControl`）。
3. Unity 缺省衰减（1 m 起衰）在游戏尺度下的听感，决定第 2 阶段是否必须做衰减模板。
4. 32 个真实发声在激战里是否被游戏自己的 Master Audio 声音占满（被挤掉的声音会变成虚拟发声，听不到）。
5. 第 2.7 节的旁证：带 Play On Awake `AudioSource` 的预制体经 `effect` 步骤实例化是否出声。
6. 对象池复用时 Play On Awake 是否重新出声（5.4 路径接法的前提）。
7. 路线 B：`LoadBankMemoryCopy` 返回值；引用不存在的总线 ID 时的行为；`AddBasePath` 的搜索顺序。

---

## 11. 不确定 / 没查清的地方

- **IDA 地址来自旧版二进制**。方法与类在当前版本都存在（dump 行号已给），反编译出的逻辑按"同名方法逻辑未变"使用 [推断]；关键几个的当前 RVA 已从 dump 列出。
- Master Audio 的总线名（`GroupBus.busName`）与混音器分组名是否一一对应没核对；第 1 阶段建议直接按混音器分组名找。
- `Init.bnk` 的 RTPC 曲线字段布局是按 v140 格式猜读的，"0–100 → 静音到 0 dB"只是推断；Unity 那一侧的曲线（1.4 节）是反编译直接读出的。
- Wwise 41 条非根总线的名字拿不到；只用字串常量和常见词碰撞了一轮。
- 怪物受击音的来源没追；`CreateActionSound` 拿到空 `SoundGameObj` 之后的使用处没追完。
- 普通（非 Master Audio）英雄的语音特效号 9086 等指向的预制体如何区分英雄（推测靠 Wwise 开关 `SetHeroSwitch`），从零英雄现在实际播的是哪一个没查。
- `heroaudiodata` 行能否由加载器补（客户端表补行机制本身成熟，但这张表没看过 `GetData` 的调用时机）。
- 用 Il2CppInterop 注入一个继承游戏抽象类 `SoundGameObj` 的类并覆盖其抽象方法是否可行——没验证；本方案不依赖它。
- Audiokinetic 授权条款对 mod 作者是否适用——没核实。
- Wwise `LoadBankMemoryCopy` 的对齐 / 释放约定引自 SDK 的一般文档，未在本机验证。

---

## 12. 实现进度（2026-12-01）

- 第 1 阶段已实现（加载器 0.8.0），**只离线通过、未实机**；写法、上限、日志见 `docs/skill_from_scratch.md`「mod 自带的声音」，实机步骤见 `docs/handoff.md`。
- 与第 8 节草案的偏离：产物里的新键叫 `wav`（不是 `clip`：`weapon_anim` 已有 `clip` 参数，`skills[].show.*[].clip` 早已在功能表里，按路径登记的功能表分不出两者，旧加载器拦不住）；
  `space` 缺省把 `at="muzzle"` 与 `at="self"` 同样看作"在自己身上"（`for` 解析为 `self` 时 2D）；WAV 另外接受 8 / 32 位整数 PCM；资源包形式（`mod:<包>.bundle#…`）构建期报"暂不支持"。
- 第 0 阶段的探针落成了加载器里的开发期开关（标记文件 `BepInEx/gfmod/sound_probe`，`loader/ModAudioProbe.cs`），没有另做 C# 插件 mod。
- 代码核对（dump.cs）与本文一致：用到的 `AudioClip.Create(5 参数) / SetData / get_length`、`AudioSource` 的 `clip / outputAudioMixerGroup / volume / pitch / spatialBlend / playOnAwake / loop / Play() / Stop / isPlaying`、
  `AudioMixerGroup.get_audioMixer`、`AudioMixer.GetFloat`、`AudioListener.volume / pause` 都在；`loader.tests` 的 `StrippedCheck` 对新引用的 `UnityEngine.AudioModule` 方法全部通过，没有登记例外。
