# 反外挂 bypass 补丁清单

**游戏每次更新后 data1/data3 都会被覆盖，这份补丁要重打。**
本文档记录改了什么、为什么改、怎么重打。

分析性内容（检测链路、协议、地址）在 [anticheat.md](anticheat.md)，这里只讲补丁本身。

最后验证：2026-08-23

---

## 一、为什么需要两侧同时打

反外挂有**两条完全独立的链**：

| | IL2CPP 侧 | Python 侧 |
|---|---|---|
| 入口 | `Game.SecurityManager` / `DYPublic.Supportmgr.EPStableManager` | `scriptclient/steamlogin/defender.py` |
| 拉起方式 | `GameWorkNew.Init` | LS 通过 RPC 调 `net.R_LSOpenDefender` |
| 调 SDK | C# 封装类 | `C_logic.*`（m1logic4.dll 直连 native SDK） |
| 上报 | `s2cnetwar.C2GSImmortalFunc` 等 | 协议 177 子命令 11/12 → `duonet.netfunc.LocalSend()` |
| 怎么拦 | HarmonyX prefix | 改 pyc 重打 fls |

**Harmony 拦不到 Python 侧。** 曾经的实测证据（`m1logic4_dump.dll` 运行时堆残留，off `0xEA4EB1`）：

```
[21:40:49:247] FILE[eplogic]: addrule:ruleName:lm;ruleType:title;titles:懒喵修改器; result:4
```

`EPStableManager.AddScanRule` 的 Harmony prefix 从未拦到它——规则是 Python 侧
`C_logic.GameAddRule` 直接注册进 SDK 的。

打上 Python 侧补丁后，同一位置变成：

```
FILE[os]: [defender bypass] AddRule 空转，未注册任何规则（原本 11 条）
```

---

## 二、改了哪些 pyc

源文件都在 `modified_scripts/`，目录结构就是包内路径。

| 包 | entry | 包内路径 | 原始 pyc md5 | 补丁后 pyc md5 |
|---|---|---|---|---|
| data1 | `file_0005` | `clientlogic/clinterface/clclient/clc_pyextend.pyc` | `94afda451a4168884eedfe616dec04f3` | `329731fafea1ed680034116ffabab43e` |
| data1 | `file_0008` | `clientlogic/clinterface/clclient/clc_version.pyc` | `e5253842f75cf85fe6a07a80d8b3d180` | `36b916dc4c75e37b75da52015008f93f` |
| data3 | `file_0702` | `scriptclient/steamlogin/defender.pyc` | `cc52367255ec0e773a86141e06aec1a9` | `9e68df73b851d1e913d7ea094fcba6b9` |

整包：

| 包 | 原始 | 补丁后 | 条目数 |
|---|---|---|---|
| data1.fls | `fce477a69f7544ca5ffc06369ce8c64b` | `b1131dd27f20a00a675ede88225fdf53` | 23941（变 2） |
| data3.fls | `fa0eeccd25ae2fa38a2bbfb1e88efd85` | `06a61ce7186d535b5250f09bc86f7d1b` | 778（变 1） |

> `file_NNNN` 编号只是解包时的顺序名，**重打包不依赖它**——`fls_repack_v1.py`
> 按源文件头部的 `# RelativePath:` 注释匹配条目。所以更新后编号变了也无所谓，
> 但那两行注释头**必须保留**。

---

## 三、每个文件改了什么

### 1. `defender.py`（data3）—— 主力

Python 侧反外挂客户端本体。文件顶部有个 `_CFG` 开关字典：

| 开关 | 默认 | 作用 | 风险 |
|---|---|---|---|
| `block_crash` | **1** | 把 `C_logic.Crash` 换成只记日志 | 无。关掉它其余各项都失去意义 |
| `empty_rule` | **1** | `AddRule` 空转，不注册那 11 条窗口标题规则 | 扫描结果恒空，服务器可能把"从不上报结果"当特征 |
| `block_report` | 0 | 拦 `EpCallback`/`EpScannerCallback` 上报 | 开了拿不到情报；默认放行是为了让服务器照常下发惩罚代码好抓 |
| `skip_sdk_login` | 0 | 不调 `C_logic.GameLogin`（传 944 字节加密 sConfig 那个） | 服务器收不到 SDK 握手，可能判客户端异常 |
| `skip_sdk_init` | 0 | 不调 `C_logic.GameInit`，SDK 完全不起 | 最高。可能直接被踢线/封号 |

核心是 crash guard：

```python
C_logic.Crash = _GuardedCrash      # 只打日志 + traceback.print_stack()
C_logic._g_RealCrash = oReal       # 留还原后门
C_logic._g_CrashGuarded = 1        # 幂等标记
```

惩罚代码走的是 `import C_logic; C_logic.Crash(sReason)`，那是一次普通的模块属性
查找，替换模块对象上的属性就拦得住。`traceback.print_stack()` 会直接打出**谁调的**
——这是识别惩罚代码最快的路子。

原文件被移动的只有两行（`C_logic.GameInit` 和 `C_logic.GameLogin` 进了 if/else
分支导致缩进变化），其余逐字未动。

### 2. `clc_version.py`（data1）—— 热更新落盘 + crash guard 备份

前三条代码下发通道的 dump 点，外加一份跟 defender 里相同的 crash guard
（这个模块加载更早，万一惩罚代码在 steamlogin 之前就下发，这里先接住；函数幂等，装两次不会二次包装）。

| 埋点 | 落盘 |
|---|---|
| `UpdateLogicScript` | `hotfix_dump/*.py` |
| `UpdateLogicEncryptScript` | `hotfix_dump/*.des`（DES 密文，用 `tools/decode_hotfix.py` 解） |
| `UpdateLogicScriptByteCode` | `hotfix_dump/*.pyc`（已补 12 字节 3.6 头） |

### 3. `clc_pyextend.py`（data1）—— 第四条通道

`ExcetLeafCode` 是唯一能 `exec(code, oModule.__dict__)` 的通道——按服务器给的
`sPath` 往**任意已加载模块的命名空间**里注入。往 `steamlogin.defender` 塞个
`Punish` 正好对得上 `FILE[os]: DefenderPunish`。

落盘到 `hotfix_dump/pyextend/`，其中 `index.log` 记录每次注入的**目标模块**——
这个比代码本身更能说明问题。

---

## 四、游戏更新后怎么重打

### 步骤

```bash
cd "/Users/caoguangpei/个人空间/04 Gunfire"
G="/Volumes/192.168.100.249/SteamLibrary/steamapps/common/Gunfire Reborn/Gunfire Reborn_Data/StreamingAssets/game"

# 0. 备份新版原包，并同步到 fls/
cp "$G/data1.fls" "$G/data1.fls.bak_$(date +%Y%m%d_%H%M%S)"
cp "$G/data3.fls" "$G/data3.fls.bak_$(date +%Y%m%d_%H%M%S)"
cp "$G/data1.fls" fls/  &&  cp "$G/data3.fls" fls/

# 1. 解包 + 还原 opcode + 反编译（三个包都要，后面 diff 用）
python3 tools/fls_unpacker_improved.py fls/data1.fls -o extracted/extracted_data1
python3 tools/fls_unpacker_improved.py fls/data3.fls -o extracted/extracted_data3
env PYENV_VERSION=3.6.15 pyenv exec python tools/gunfire_pyc_convert.py convert-dir \
    --in-dir extracted/extracted_data1 --out-dir converted/converted_data1 \
    --map-json tools/opcode_map.json
python3 tools/pycdc_decompile_dir.py --in-dir converted/converted_data1 \
    --out-dir decompiled_data1_full
#   data3 同理

# 2. 【关键】比对新版源码，确认三个目标文件有没有变
diff decompiled_data3_full/scriptclient/steamlogin/defender.py \
     modified_scripts/scriptclient/steamlogin/defender.py
#   只该看到我们加的东西。若原逻辑也变了，先把改动重新套到新版源码上再往下走。

# 3. 编译验证（先单独过一遍，比 repack 报错好定位）
env PYENV_VERSION=3.6.15 pyenv exec python -c "
import py_compile
for f in ['modified_scripts/scriptclient/steamlogin/defender.py',
          'modified_scripts/clientlogic/clinterface/clclient/clc_version.py',
          'modified_scripts/clientlogic/clinterface/clclient/clc_pyextend.py']:
    py_compile.compile(f, cfile='/tmp/t.pyc', doraise=True); print('OK', f)"

# 4. 打包（两个包分开，各自只吃自己那棵子树）
python3 tools/fls_repack_v1.py --fls fls/data1.fls \
    --src modified_scripts/clientlogic --out-fls out/data1.fls
python3 tools/fls_repack_v1.py --fls fls/data3.fls \
    --src modified_scripts/scriptclient --out-fls out/data3.fls

# 5. 安装
cp out/data1.fls "$G/data1.fls"
cp out/data3.fls "$G/data3.fls"
```

### 每步必须看到的输出

- 第 4 步：`未对上 0 条` 且 `replaced=2` / `replaced=1`。
  出现 `added=` 非 0 说明条目名没匹配上，**别装**，去查 `# RelativePath` 头。
- 第 5 步：装完对一下 md5，游戏内和 `out/` 必须一致。

### 装完的回环校验（建议做）

解包新包，跟原包逐文件 md5 比对，确认**只有目标文件变了**：

```bash
python3 tools/fls_unpacker_improved.py out/data1.fls -o /tmp/v1
python3 - <<'EOF'
import os, hashlib
a, b = "extracted/extracted_data1", "/tmp/v1"   # b 按实际解包子目录调整
dg = lambda d: {n: hashlib.md5(open(os.path.join(d,n),'rb').read()).hexdigest()
                for n in os.listdir(d) if n.endswith(".pyc")}
A, B = dg(a), dg(b)
print("变更:", sorted(k for k in set(A)&set(B) if A[k]!=B[k]))
print("增/删:", len(set(B)-set(A)), len(set(A)-set(B)))
EOF
```

再把变更的 pyc 反编译回来，确认补丁代码在、原逻辑没被 pycdc 弄坏。

### 回滚

```bash
cp "$G/data1.fls.bak_20260823_114132" "$G/data1.fls"
cp "$G/data3.fls.bak_orig"            "$G/data3.fls"
```

---

## 五、跑起来该看到什么

启动日志里搜这三类前缀：

| 前缀 | 含义 |
|---|---|
| `[defender bypass] AddRule 空转…` | data3 补丁生效 |
| `[crash guard] C_logic.Crash 已接管` | crash guard 装上了 |
| `[hotfix dump] …` / `[pyextend dump] …` | 抓到服务器下发代码 |

日志经 `CLogging` 输出会带 `FILE[os]:` 前缀，形如：

```
FILE[os]: [defender bypass] AddRule 空转，未注册任何规则（原本 11 条）
```

### 还闪退怎么排查

看日志里还有没有 `FILE[safesdk]: [Warn]crash done`：

- **有** → 仍走 `C_logic.Crash`，但 guard 没装上。查启动日志有没有
  `[crash guard] … 已接管`；没有就是 `import C_logic` 在那个时机还不可用，得换埋点位置。
- **没有，进程直接消失** → EPStable SDK 自己 `TerminateProcess`，Python 侧拦不到。
  按顺序开 `skip_sdk_login = 1` → 仍不行再 `skip_sdk_init = 1`。

---

## 六、Harmony 侧（`reverse_bin/AntiCheat.cs`）

Python 侧补丁不替代它——两条链都得堵。已覆盖：

`s2cnetwar.C2GSImmortalFunc` / `GS2CConfirmFunc`；
`SecurityManager` 的 `ClientRecord` / `LSCheat` / `InImmortalTime` / `RecordToFile`；
`SFLoginManager` 的 `ClientFunc` / `ClientFuncRecord` / `ClientRecordFunc` / `EPFuncCB` /
`FSFunc` / `RecordToFileFunc` / `ReportFunc` / `InFuncTime` / `IsFunc` / `LSFunc`；
`EPStableManager` 的 `Init` / `AddConfig` / `AddScanRule`；
`GameWorkNew` 的 `Init` / `Update` / `OnEPStableCB` / `OnScannerCB` / `UpdateRuleToDict` / `AddOneScanRule`；
`EPStableLib.SetCallback` / `SetEPCallback`；
`ZMInfoPush.PushCheatInfo` / `SetCheaterSign` / `Initinfo`；
`lsnetclient.OnServerCommand`(cmd 167)；
`netlsconnect.S2CSendAppointLogFileNew`；
`netlsconnect.LS2CSystem`(cmd 2/9，peek-then-rewind)；
`lsnetclient` 构造后置 `MainProtoNo = -1`；
`GameManager.Update` 每帧压 `startgame = false`（治卡顿）。

### 已知问题

1. **`GS2CConfirmFunc` 的 prefix `return true`** —— 其余截断点都是 `return false`，
   就这个是放行。日志会骗你说"已截断"。
2. **`EPStableManager.Init` 被 patch 了两次**（`EPStableManagerEscapeInit` 和
   `EPStableManagerInit`），功能重复。HarmonyX 不报错，但没必要。
3. **`EPStableManager.Init` 该不该拦存疑** —— C# 侧拦掉后，Python 侧
   `C_logic.GameInit` 仍会初始化同一个 native SDK，两边可能争同一实例。
   值得试一次把这两个 patch 注释掉，看闪退是否反而好转。

---

## 七、相关发现

### `cl_gamegm` 不在零售包里

`clientlogic/cl_gamegm.pyc` **不存在**，但四个文件在函数内延迟 import 它：

| 文件 | 用到的接口 |
|---|---|
| `clinterface/cl_interface.py` | `R_LogicCmdNew` / `judgegotolevel` |
| `cl_gamedebug.py` | `copyseed` |
| `cl_monster/mobject.py` | `SendMonsterDebugInfo` |
| `cl_betree/fsm/fsmstate.py` | `SendMonsterDebugInfo` / `SendServantDebugInfo` |

热更新代码还引用了 `cl_gamegm.g_LogicGMCode`。

所以 GM 命令通道在零售端是**物理阉割**的：

```python
def C_DebugGMCall(iPlayer, code):
    import cl_gamegm                                   # 零售端必 ImportError
    cl_gamegm.R_LogicCmdNew(None, oPlayer.m_ID, code)
```

这解释了官方热更新 `FixGM2v1.py` 为什么把 `C_DebugGMCall` 换成空函数——
原版调用不只是没用，抛出的 ImportError 还会触发 `ColletEvidence()` 取证上报
（见 anticheat.md 第五节）。置空同时堵掉了这个。

要启用 GM 通道得自己实现 `cl_gamegm` 并用 `--allow-add` 加进包里。**未验证。**

### `CreateProcess Failed,Error Code:2`

```
FILE[eplogic]: callback->25
FILE[eplogic]: [12872] CreateProcess Failed,Error Code:2
```

EPStable SDK 想拉起一个外部进程，失败（Code 2 = `ERROR_FILE_NOT_FOUND`）。
格式串不在任何 dll 的明文里（`Failed,Error` 全库零命中），应该在加壳的
SDK 内部。这个外部组件是什么、缺失有何后果，**尚未查清**。
