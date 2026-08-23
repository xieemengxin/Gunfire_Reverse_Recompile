# 反外挂链路（BepInEx 检测 → 上报 → 处罚 → 杀进程）

逆向自 `reverse_bin/GameAssembly.dll`（IL2CPP，ImageBase `0x180000000`）
和 `decompiled_data1_full/`（Python 逻辑层）。

一句话：**扫描在本地，判定在服务器，杀进程是服务器下发的**。三段是解耦的。

> 这份是分析文档。实际打了哪些补丁、游戏更新后怎么重打，见 [anticheat_patch.md](anticheat_patch.md)。

---

## 一、总览

```
EPStableUnity3D64.dll  (原生扫描器)
   │  规则来自 AssetBundle 里的 JSON 表，不在代码里
   ├─ EPStableManager.CallProcess(72, rule)        ← AddRule
   │
   ▼  命中
SecurityManager.ScannerCB / EPStableCB
SFLoginManager.LSFunc          ← 判 "pc_waigua_bepinex_"
   │
   ├─ s2cnetwar.C2GSImmortalFunc(1,0)  → 游戏服 Python → oHero.m_Busted = 1
   ├─ ZMInfoPush.PushCheatInfo(...)    → 风控
   ├─ netlsconnect.UploadBigData(...)
   └─ SecurityManager.ClientRecord     → 本地 check.ini 记处罚
   │
   ▼  服务器判完，主动下推
netlsconnect.LS2CSystem(cmd=2, "KILLGAMECHECKWORD") → Application.Quit()
```

---

## 二、扫描器与规则表

| 角色 | 位置 |
|---|---|
| 原生扫描器 | `Plugins/EPStableUnity3D64.dll`（命名空间 `EPUnity64Lib`） |
| C# 封装 | `DYPublic.Supportmgr.EPStableManager` `0x181648E50`（`CallProcess(cmd, args)`，AddRule = **72**） |
| 上层 | `GameWorkDllNS.GameWorkNew.Init()` `0x184B9D140` |
| 灌规则 | `Game.SecurityManager.InitNew()` `0x184D32E10` |

```csharp
foreach (var rule in DataHelper.ScanruleData.GetAllScanrule())
    GameWorkNew.AddOneScanRule(rule.Name, String.Join(",", rule.Progress), rule.Punish, rule.Push, 1);
```

**规则是数据驱动的**——所以整个 `GameAssembly.dll` 里搜不到 `BepInEx` / `doorstop` /
`winhttp` 任何字符串，只有上报用的事件名：

| 地址 | 字符串 |
|---|---|
| `0x6BEDFD0` | `pc_waigua_qianghuogm_` |
| `0x6BEE038` | `pc_waigua_bepinex_` |

> 假线索排除：`mono.dll`（`0x6BB6D18`）出现在 `DuoyiQaLib.CoreUtil.get_MonoPath`，
> 是 QA 工具找 mono 路径用的，跟检测无关。

### 规则表在哪、什么格式

`scanruledata.cctor` `0x18077F750`：

```
path          = "Res/Configs/Json/scanruledata"
encryptedPath = "Res/Configs/EncryptedJson/scanruledata"
```

`GetData()` `0x18077F460` 走的是 **encryptedPath**：

```csharp
DataHelper.DataMgr.GetDepressString(encryptedPath)                 // 0x1808BD510
  -> DYResourceManager.Load(path, typeof(TextAsset))               // 0x18109F880
  -> new GZipStream(new MemoryStream(asset.bytes), Decompress)
  -> StreamReader.ReadToEnd()
  -> JsonConvert.DeserializeObject<Dictionary<int, scanruleclass>>
```

**"Encrypted" 只是 gzip，没有密钥、没有异或。**

`DetectAssetBundle` `0x18109DB10` 用 `Path.GetDirectoryName(path.ToLower())`
索引 bundle，所以 bundle key 是 `res/configs/encryptedjson`。

`scanruleclass`（来自 `reverse_bin/il2cpp.h`）：

```csharp
class scanruleclass {
    string       Name;      // 规则名，命中后作为事件名上报，如 pc_waigua_bepinex_
    int          Type;      // 规则类型（进程名/模块/文件/内存特征，由原生扫描器解释）
    List<string> Progress;  // 匹配项列表，AddOneScanRule 时用 "," 拼成一个串
    int          Punish;    // 处罚等级 → ScannerCB 的 punish 参数
    int          Push;      // 是否推风控 → ScannerCB 的 push 参数
}
```

### 怎么拿到明文

```bash
# 路线 A：先用 AssetStudio / AssetRipper / UnityPy 导出名为
#         Res/Configs/EncryptedJson/scanruledata 的 TextAsset 原始字节
python3 tools/dy_config_decode.py decode scanruledata.bytes -o scanruledata.json

# 路线 B：不拆 bundle，直接在二进制里扫 gzip 块（bundle 整体是 LZ4/LZMA 时无效）
python3 tools/dy_config_decode.py scan "<游戏目录>/Gunfire Reborn_Data" -o out/dyconfig
```

同一套解码对 `Res/Configs/EncryptedJson/` 下**所有**配置表都成立。

---

## 三、命中后的上报

`Game.SFLoginManager.LSFunc` `0x184D30BF0`：

```csharp
LSCheckTag = sData.ToJson();
if (LSCheckTag.Contains("pc_waigua_qianghuogm_") || LSCheckTag.Contains("pc_waigua_bepinex_")) {
    s2cnetwar.C2GSImmortalFunc(1, 0);
    ClientFuncRecord(...);
} else {
    ZMInfoPush.PushCheatInfo(...);
}
```

`SecurityManager.ScannerCB` `0x184D336E0` 同理，多一层 `punish` / `push` 分级。

**两条回调都被 `GameSceneManager.IsInWar()` 门控——只在战斗场景内上报**，
大厅里命中只写 `DebugDY.ColorLog`。

`C2GSImmortalFunc` 到 Python 侧：

```python
# clientlogic/cl_cnetwar.py:449
def C2GSCheckImmortal(oHero, iImmortal):
    if not iImmortal: return
    oHero.m_Game.m_WarMgr.GetComponent('CheckCheatElement').UsePlugin(oHero)
# -> CCheckCheatElement.Cheat(oHero, 'plug-in') -> oHero.Cheat() -> m_Busted = 1
```

---

## 四、处罚与杀进程

### 本地处罚记录

`SecurityManager.ClientRecord` `0x184D32280` → `RecordToFile` `0x184D33280`：

* 文件：`<Application.persistentDataPath>/check.ini`
* 字段：`OpenTime`（unix 秒）、`CheckTime`（小时，缺省 24）
* 阶梯（`.ctor` `0x184D340A0` 写死）：**24 / 72 / 120 / 240 / 720 小时**
  （1 / 3 / 5 / 10 / 30 天），每次命中往上跳一级
* 已在处罚窗口内则取 `Max(24, 当前档)`
* `IsImmortal()` `0x184D33030` / `InImmortalTime()` `0x184D32A20` 判断是否仍在窗口内

### 杀进程

`LSManagerNS.netlsconnect.LS2CSystem` `0x18123C640`，`cmd == 2`：

```csharp
string word = netobj.UnpackSL(1);
if (word == "KILLGAMECHECKWORD")
    Application.Quit();
```

这是全局唯一一处安全相关的 `Application.Quit`。**客户端本地不会自杀**，
是 LS（登录/安全服）判完之后主动推过来的——观察到的"延迟退出"就是这个往返。

分发链：

```
NetFunc.lsnetclient.OnServerCommand(cmd)     0x180EC2360
  case 161 -> LSManagerNS.netlsconnect.LS2CSystem()
```

`161` 对应 `clientlogic/cl_protocol.py:108` 的 `LS2C_SYSTEM = 161`。
**LS 协议整条都在 C# 里，没有任何 py 文件收发它**——`cl_protocol.py` 只是那张
全局协议号表（client / GS / LS 共用），data1/data3 里没有一处引用 `LS2C_SYSTEM`，
`cl_duonet/duonetdata.py` 的动态协议表也只有 `g_C2FS`（client→fight server），
不含 LS2C。发送方是服务端的 LS 服务，不在任何封包里。

---

## 五、Python 层另有一条独立取证（改 mod 会踩）

`clientlogic/clinterface/clclient/clc_pyerror.py` —— 跟 BepInEx 无关，
但**会被你自己改的 pyc 触发**：

```python
m_CheatList = ['cheatengine', 'flingtrainer']

# 任意未捕获异常 → ExtErrorInfo() → ColletEvidence()
os.popen('tasklist /fo csv')     # 枚举全部进程名，写进 EvidenceLog
CheckCheat(进程列表)              # 命中 m_CheatList → m_Busted = True
```

然后 `cl_warmgr/checkcheatelement.py:70`：

```python
if g_PyError.m_Busted:
    self.Cheat(oHero, 'pyerrEvidence', iValidNotify=1)
```

`checkcheatelement.py` 里的 `ColletProgress` 有第二份同样的 `tasklist` 逻辑。

**结论：改 Python 逻辑时把异常吞干净比什么都重要**——一次未捕获异常就会触发
一轮全进程枚举并上报。

---

## 六、地址速查

| 符号 | 地址 |
|---|---|
| `Game.SecurityManager.InitNew` | `0x184D32E10` |
| `Game.SecurityManager.ScannerCB` | `0x184D336E0` |
| `Game.SecurityManager.EPStableCB` | `0x184D326C0` |
| `Game.SecurityManager.ClientRecord` | `0x184D32280` |
| `Game.SecurityManager.RecordToFile` | `0x184D33280` |
| `Game.SecurityManager.InImmortalTime` | `0x184D32A20` |
| `Game.SecurityManager..ctor`（处罚阶梯） | `0x184D340A0` |
| `Game.SFLoginManager.LSFunc` | `0x184D30BF0` |
| `GameWorkDllNS.GameWorkNew.Init` | `0x184B9D140` |
| `DYPublic.Supportmgr.EPStableManager.AddScanRule` | `0x181648150` |
| `DataHelper.DataMgr.GetDepressString` | `0x1808BD510` |
| `scanruledata.GetData` / `.cctor` | `0x18077F460` / `0x18077F750` |
| `DYResourceManager.Load` / `DetectAssetBundle` | `0x18109F880` / `0x18109DB10` |
| `NetFunc.lsnetclient.OnServerCommand` | `0x180EC2360` |
| `LSManagerNS.netlsconnect.LS2CSystem` | `0x18123C640` |

---

## 七、Python 侧的反外挂客户端：`steamlogic/defender.py`

前六节讲的是 IL2CPP 侧（`Game.SecurityManager` 那条链）。Python 侧还有一份**独立的**
反外挂客户端，走 `C_logic` 这个 native 模块直连 SDK，跟 IL2CPP 那条链并行。

文件：`decompiled_data3_full/scriptclient/steamlogin/defender.py`

### 明文扫描规则（11 条，全是窗口标题匹配）

```python
g_ScanRule = {
    'yixiu': '一修大师',          'wemod': 'WeMod',
    'ce':    'Cheat Engine',      'gb':    'GameBuff',
    'mw':    '喵玩',              'nc':    'NeoCell',
    'xiugaiqi': '枪火重生修改器',  'lm':    '懒喵修改器',
    'fengling':      'Gunfire Reborn Early Access Plus',
    'fengling1.0':   'Gunfire Reborn v1.0-v202',
    'fengling1.0CN': '《枪火重生》 v1.0-v202' }
```

`CDefender.Heartbeat` 每 **60 秒**重新 `AddRule` 一次，规则格式：

```
ruleName:{k};ruleType:title;titles:{v};
```

**这 11 条里没有 bepinex。** 第二节那条 `pc_waigua_bepinex_` 走的是 IL2CPP 侧的
`scanruledata`，两套规则表互相独立。

实测证据（在 `m1logic4_dump.dll` 的运行时堆残留里挖到的日志，off `0xEA4EB1`）：

```
[21:40:49:247] FILE[eplogic]: addrule:ruleName:lm;ruleType:title;titles:懒喵修改器; result:4
```

### C_logic 的 SDK 接口

| 调用 | 说明 |
|---|---|
| `C_logic.GameInit(sSdkId, sBuildID, iOverSea, json, EpCallback, EpScannerCallback)` | 初始化，注册两个回调 |
| `C_logic.GameAddRule(sRule)` | 加一条扫描规则 |
| `C_logic.GameLogin(pid, accID, srvID, sExtra, sConfig, netMode)` | 登录上报，`sConfig` 见下 |
| `C_logic.GameRoleLogin(...)` | 换角色时的轻量重登 |
| `C_logic.GameRelease()` | 释放 |
| **`C_logic.Crash(sReason)`** | **主动崩溃，`sReason` 是原因字符串** |

回调直接把结果发回服务器：

```python
def EpCallback(iCode, sDesc):     net.GS2CGameInfo1(iCode, sDesc)
def EpScannerCallback(sResult):   net.GS2CGameInfo2(sResult)
```

### SDK ID（按渠道）

| 渠道 | SDK ID |
|---|---|
| 战盟 | `566f78a483be4065a854e65d833b63f8` |
| WeGame | `74166f3c9c3842eca4575b3ce5584186` |
| Steam 海外 | `657c11d4fa2f49278c010eb3a848e1c1` |
| Steam 国内 | `75b0779405ff4d95a49c5871bdc71306` |

### `GetConfig()` —— 未解开

`defender.GetConfig()` 返回一段 base64，解码后 **944 字节**，熵很高（247/256 唯一字节）。
zlib / gzip / raw-deflate / DES-CBC(`QIANGHUO`) 全部失败——key 在 SDK 的 native 侧。
真正的检测规则（含 bepinex）很可能在这里面，值得继续逆。

### 日志格式串

`FILE[%s]: ` 的实现在 **m1logic4.dll**（Python 解释器那个 DLL），`%s` 是调用方传的 tag。
所以 `FILE[eplogic]` / `FILE[safesdk]` / `FILE[os]` 都只是 tag 参数，不是模块名。
同一块字符串区（off `0xC7A238`）还有：

```
switchinfo: %s        code: %d, desc: %s      scanengine: %s
netmode:%d            addrule:%s result:%d
login->sdk:%d role:%s account:%s server:%s json:%s
```

---

## 八、运行时代码下发：四条通道

服务器能在运行时把 Python 代码推进进程直接 `exec`。共四条通道：

| 通道 | 位置 | 形式 | 作用域 |
|---|---|---|---|
| `UpdateLogicScript` | `clclient/clc_version.py` | 明文源码 | `exec(sCode)` |
| `UpdateLogicEncryptScript` | 同上 | base64 → DES-CBC/PKCS5 | 转交上一条 |
| `UpdateLogicScriptByteCode` | 同上 | base64 → `marshal.loads` | `exec(sCode)` |
| **`ExcetLeafCode`** | `clclient/clc_pyextend.py` | base64 → `marshal.loads` | **`exec(sCode, oModule.__dict__)`** |

DES 参数：`md5("QIANGHUO")` → key = 前 8 位，IV = 后 8 位，PKCS5 填充。
解密工具 `tools/decode_hotfix.py`。

**第四条最危险也最有用。** 前三条都在 `clc_version` 自己的作用域里 exec，第四条能
按服务器给的 `sPath` 动态建包、然后往**任意已加载模块的命名空间**里注入：

```python
oModule = sys.modules.get(sScrRootPath.replace('/', '.'), None)
exec(marshal.loads(base64.b64decode(sCode)), oModule.__dict__)
```

往 `steamlogin.defender` 里塞一个 `Punish` 函数，正好能解释 `FILE[os]: DefenderPunish`。

### 抓取补丁

`modified_scripts/clientlogic/clinterface/clclient/` 下有两个打好点的文件，
用 `tools/fls_repack_v1.py --src modified_scripts` 打进 data1.fls 即可：

- `clc_version.py` → `hotfix_dump/*.pyc` / `*.py` / `*.des`（前三条通道）
- `clc_pyextend.py` → `hotfix_dump/pyextend/`（第四条，含 `index.log` 记录目标模块）

### 已抓到的样本（2026-08-23，登录时全员通推）

日志里 `GS2CClientCodeUpdate: 接收到在线更新代码 NNN` 的 **NNN 是 payload 字节数，
不是代码编号**。三段实测：

| 字节数 | co_filename | 内容 |
|---|---|---|
| 444 | `FixGM2v1.py` | 把 `cl_interface.C_DebugGMCall` 替换成空函数——在线关掉 GM 后门 |
| 466 | `TraceGMv1.py` | `AddBenediction/AddRelic/AddTalent` 换成各自的 `*2` 版本，然后 `del` 掉 v2 名字（幂等） |
| 501 | `SetAuthorityRunChangeFuncv1.py` | 往 `cllib.lib_only` 注入 `R_SetRelicGuide`，写 `lib_flag.g_IsAuthorityRun` |

**三段都跟反作弊无关。** 早先"crash 由热更新代码触发"的推论就此证伪。

### `DefenderPunish` / `safesdk crash done` 的来源

这两个字符串**在整个客户端里都不存在**：

- Python 侧：25533 个 pyc + 三份完整反编译源码，零命中
- Native 侧：全部 dll/exe，ASCII 和 UTF-16LE 两种编码，零命中

只可能是**服务器条件下发**。这也解释了"为什么有的人触发有的人不触发"——
不是热更新有没有推，而是**惩罚代码只推给被标记的账号**。

崩溃本身是主动调用 `C_logic.Crash(sReason)`。客户端里唯一一处引用在
`scriptclient/shop/__init__.py`：

```python
def OnRecvDlcAndShareExecute(oPlayer, tAction):
    def DelayCrash(sReason):
        import C_logic
        C_logic.Crash(sReason)
    if tAction[0] == 'crash':
        openui.GS2CControlAppShare(oPlayer, 1)
```

注意 `DelayCrash` 定义了却没被调用——多半是 pycdc 丢了一处 `TimerCall`，需要核字节码。
