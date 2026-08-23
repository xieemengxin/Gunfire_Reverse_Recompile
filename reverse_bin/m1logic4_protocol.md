# m1logic4 通信协议与封包格式

分析对象：`m1logic4_dump.dll`（IDA imagebase `0x7ffbf3de0000`，本文一律用 RVA）
方法：静态反编译 + PyMethodDef/PyModuleDef 表提取
日期：2026-08-22

> ⚠️ 分析时 IDA `auto_analysis_ready` 仍为 `false`，个别函数边界可能不准。
> 涉及的结论均已用反汇编交叉验证，但重跑完整分析后建议复核。

---

## 0. 总览

`m1logic4.dll` 内嵌一个 opcode 重映射的 CPython 3.6，游戏逻辑以 Python 脚本运行。
它对外暴露 **7 个内建模块、307 个可调用入口**（详见 `m1logic4_builtin_modules.md`）。

模块内部存在**两条完全独立的通信通道**，协议、传输、混淆方式都不同：

| 通道 | 用途 | 入口 | 混淆 |
|---|---|---|---|
| **逻辑通道** | 游戏状态同步（帧同步） | `C_logic.Packet*` / `Unpack*` / `*Send` | 无 |
| **反作弊通道** | 规则下发与扫描结果回传 | `C_logic.Game*`（5 个函数） | payload XOR `0x9A` |

反作弊并不止于 m1logic4。完整链路横跨四层，本文覆盖其中前三层加服务端接口：

| 层 | 载体 | 职责 | 本文章节 |
|---|---|---|---|
| 判定 | `EPStableUnity3D64.dll` | 规则匹配（标题/模块/签名/哈希）| §2.3（仅协议面）|
| 传输 | `m1logic4.dll` | 打包转发、Python 绑定 | §2 |
| 策略 | Python 逻辑脚本 | 规则内容、心跳、数值与异常取证 | §4、§6 |
| 处置 | `GameAssembly.dll` C# | 阶梯封禁、上报、队伍推送 | §5 |

整体关系见 §7。

---

## 1. 逻辑通道

### 1.1 逻辑上下文

所有收发状态集中在一个全局上下文对象 `qword_7FFBF4C84AB8`（RVA `0xEA4AB8`）：

| 偏移 | 类型 | 含义 |
|---|---|---|
| `+80` | ptr | 写入器对象基址（其 `+24` 即写游标，等价于 `+104`）|
| `+88` | u8 | 发送包命令号；`0` 表示尚未 `PacketPrepare` |
| `+96` | ptr | 发送缓冲基址 |
| `+104` | ptr | 发送写游标 |
| `+112` | — | 接收越界处理上下文 |
| `+120` | u8 | 接收包命令号（收包时从首字节峰值取出）|
| `+128` | ptr | 接收缓冲基址 |
| `+136` | i32 | 接收读游标 |
| `+140` | i32 | 接收缓冲总长 |
| `+152` | ptr | `std::map<int, Connection*>` 对端表 |

### 1.2 线格式

**1 字节命令号 + 定宽字段序列。没有长度前缀，没有类型标签，没有对齐填充。**

```
偏移 0        1                    1+w1              1+w1+w2
+------------+--------------------+-----------------+-----
| cmd (u8)   | field1 (w1 字节)    | field2 (w2 字节) | ...
+------------+--------------------+-----------------+-----
```

每个字段的宽度 `w` 由**发送方脚本在调用时显式指定**，接收方脚本必须用相同的宽度读回。
协议的全部语义都在 Python 脚本里，二进制层面没有任何自描述信息。

### 1.3 发送侧 API

| 函数 | RVA | 签名 | 行为 |
|---|---|---|---|
| `PacketPrepare` | `0x94BB0` | `(i)` | `cursor = buf`；`buf[0] = (u8)cmd`；`cursor += 1` |
| `PacketAddI` | `0x94C90` | `(i, i)` | 第二参为宽度 `n`，`n<=4`，小端截断写 `n` 字节；`n>4` 抛 `len err` |
| `PacketAddLong` | `0x94D30` | `(L, i)` | 同上，64 位源 |
| `PacketAddS` | `0x94DD0` | `(et#\|i)` | utf-8 编码后按宽度截断/零填充 |
| `PacketAddSL` | `0x94E90` | — | 同上变体 |
| `PacketAddBinaryS` | `0x94C10` | `(y#, i)` | bytes 源，按宽度截断/零填充 |
| `SetPacketData` | `0x94F80` | `(y#)` | 直接灌入整包 |
| `GetPacketData` | `0x95020` | `()` | 返回 `bytes(buf[0 : cursor-buf])`；`cmd==0` 时抛 `packet not exist` |

字符串/二进制的共用写入器 `sub_942D0`：

```c
写入(cursor, data, 实际长度, 字段宽度):
    if 实际长度 >= 字段宽度:
        memcpy(cursor, data, 字段宽度)                       // 超长截断
    else:
        memcpy(cursor, data, 实际长度)
        memset(cursor + 实际长度, 0, 字段宽度 - 实际长度)      // 不足零填充
    cursor += 字段宽度
```

### 1.4 接收侧 API

| 函数 | RVA | 签名 | 行为 |
|---|---|---|---|
| `SetPacketDataForUnpack` | `0x95060` | `(y#)` | `rbuf=data; rpos=0; rlen=len; cmd=data[0]`（**峰值命令号，游标不前进**）|
| `UnpackInt` | `0x95260` | `(i)` | 宽度 `n<=4`，零扩展小端读；越界走 `+112` 处理；`n>4` 抛 `len err` |
| `UnpackLong` | `0x95330` | `(i)` | 同上，64 位 |
| `UnpackString` | `0x951C0` | `(i)` | `n==0` 表示读到末尾；实读 `min(n, rlen-rpos)` |
| `UnpackBinaryString` | `0x95130` | `(i)` | 同上，返回 bytes |
| `GetCPacketData` | `0x950E0` | `()` | 取当前接收缓冲 |

注意 `UnpackInt` 是**零扩展**读取，宽度小于 4 时按无符号语义。

### 1.5 发送路径

```c
PacketSend(peerId):                                   // RVA 0x95F60, 签名 "i|i"
    node = std::map查找(ctx+152, key = peerId)         // 红黑树遍历，_Isnil / key@+8
    if node 存在:
        conn = node->value                            // 节点 +5*8
        if (conn->flags & 3) == 3:                    // 已连接且就绪
            transport = conn->[+40]
            transport->vtable[0x30](transport, { ctx.buf, cursor - ctx.buf })
```

多播变体：

| 函数 | RVA | 签名 |
|---|---|---|
| `SendToPlayers` | `0x96060` | `(O\|ii)` — 接收 id 列表 |
| `WorldBroadcast` | `0x96310` | `(\|ii)` |
| `LocalSend` | `0x948C0` | `(\|i)` |
| `DoCommand` | `0x95950` | `(is\|O)` |

**逻辑通道不做任何混淆**，`{buf, len}` 原样交给传输层。

---

## 2. 反作弊通道

与逻辑通道**完全分离**：不同的传输对象、不同的包结构、payload 带 XOR 混淆。
日志统一走 `eplogic` 通道，最终经回调转到 Unity Debug，所以 BepInEx 能看到：

```
[Warning:GunfireReborn] ----DebugDY: [22:02:09:469] FILE[eplogic]: addrule:...
```

### 2.1 包结构

```c
struct AcPacket {          // 28 字节
    u32   cmd;             // +0x00  命令号
    u32   len;             // +0x04  已写入长度
    u32   rpos;            // +0x08  读游标
    u32   cap;             // +0x0C  缓冲容量（固定 256）
    u32   _pad;            // +0x10
    u8*   buf;             // +0x14
};
```

发送前对 `buf[0 .. len)` 逐字节 **XOR `0x9A`**。空 payload 时该循环自然为空操作。

### 2.2 传输对象 vtable

传输对象 `qword_7FFBF4C84AE0`（RVA `0xEA4AE0`）：

| 偏移 | 用途 |
|---|---|
| `+0x000` | 关闭（参数 1）|
| `+0x0D0` | 释放通道 |
| `+0x0E0` | **发包并取回响应包** |
| `+0x0F0` | 注册原始回调入口 |
| `+0x150` | 初始化/连接 |
| `+0x168` | 创建通道 |
| `+0x208` | 配置 |

通道对象 `qword_7FFBF4C84AC8`（RVA `0xEA4AC8`）：`+0x08` 设置登录信息，`+0x10` 释放。

### 2.3 命令号

**下行（客户端 → 扫描引擎）**

| cmd | 来源 | payload |
|---|---|---|
| 15 | `sub_90AE0`（登录）| 空；响应体首 4 字节为 sdk 状态码 |
| 25 / 32 / 53 / 73 | `GameInit` 各发一次 | 空；启用对应回调通道 |
| 42 | `GameLogin` | 1 个 i32（netmode）|
| **72** | **`GameAddRule`** | 规则字符串，XOR `0x9A` |

**上行（扫描引擎 → 客户端）**，分发器 `sub_904F0`：

| cmd | 日志格式 | 后续 |
|---|---|---|
| 25 | 原样输出 | — |
| 32 | `switchinfo: %s` | — |
| 53 | `code: %d, desc: %s` | `PyObject_CallFunction(cb@0xEA4AC0, "is", code, desc)` |
| 73 | `scanengine: %s` | `PyObject_CallFunction(cb@0xEA4AD8, "s", msg)` |

每次回调先记 `callback->%d`。

### 2.4 Python 侧 API

| 函数 | RVA | 签名 | 行为 |
|---|---|---|---|
| `GameInit` | `0x96E00` | `ssisOO` | 构造 968 字节引擎对象 → `vtable[240]` 注册回调入口 `sub_90390` → `vtable[336]` 连接 → 依次发 cmd 25/32/53/73 → `Py_INCREF` 并保存两个 Python 回调 |
| `GameLogin` | `0x96FB0` | `sssysi` | 转 `sub_90940`：`vtable[360]` 建通道 → `sub_90AE0` 登录 → `vtable[520]` 配置 → 发 cmd 42(netmode) |
| `GameRoleLogin` | `0x97040` | `sssy` | 转 `sub_90AE0` |
| **`GameAddRule`** | **`0x970B0`** | `s` | 见下 |
| `GameRelease` | `0x97220` | — | 释放通道与传输，`Py_DECREF` 两个回调 |

`sub_90AE0`（登录内层）：

```c
channel->vtable[8](channel, sdk, role, account, server_json)
resp = 发送空包(cmd=15)
sdk_status = resp ? read_i32(resp) : -1
log("eplogic", "login->sdk:%d role:%s account:%s server:%s json:%s", sdk_status, ...)
```

### 2.5 `GameAddRule` 完整逻辑

```c
GameAddRule(spec: str):                        // RVA 0x970B0
    PyArg_ParseTuple(args, "s", &spec)
    pkt = alloc(28)
    pkt.cmd = 72
    pkt.cap = 256; pkt.buf = alloc(256); memset(pkt.buf, 0, 256)
    写入 spec 到 pkt.buf，更新 pkt.len
    for i in range(pkt.len):
        pkt.buf[i] ^= 0x9A
    resp = transport->vtable[0xE0](transport, 0, pkt)
    result = read_i32(resp)
    log("eplogic", "addrule:%s result:%d", spec, result)
    return None
```

规则语法：

```
ruleName:<标识>;ruleType:<类型>;titles:<窗口标题>
```

`ruleType` 在字符串表中至少存在 **`title` / `module` / `signature` / `hash`** 四种。
实际观测到的调用全部是 `title`，即按窗口标题做黑名单匹配。

**关键结论：规则内容不在任何模块的静态数据里**，全部由 Python 脚本在运行时下发。
native 侧只负责打包转发，看二进制永远看不到完整规则表。要拿全量规则，
必须定位调用 `GameAddRule` 的 Python 模块并用 opcode 映射还原 pyc。

---

## 3. Feature 开关

`C_core.SetFeature(id, value)`（RVA `0xA1600`，签名 `ii`）是全模块唯一的 `C_core` 函数。

反汇编确认写入语义是 `setnz`，即 **`feature[id] = (value != 0)`**（反编译器把
`PyArg_ParseTuple` 的可变参数输出丢失，伪代码里误显示为 `= 0`）。

非法 id 抛 `feature value error`。

| id | 开关字节 RVA | 消费点 | 实际控制 |
|---|---|---|---|
| 1 | — | — | **真空操作**，只返回 `None` |
| 2 | `0xEA4AD3` | `sub_9AD40` | 组件派发循环中的一条空指针宽容路径 |
| 3 | `0xEA4AD4` | `sub_9AD40` | 同循环；开启后跳过 `flags & 3` 的组件 |
| 4 | `0xEA4AD5` | `sub_9C720` | `[traceidx: %u]` 调试追踪（写入 0x1000 字节缓冲）|
| 5 | `0xEA505A` | `sub_358BC0`, `sub_35CED0` | **Detour crowd 调试日志**，输出到 `crowdtrace.txt`，含 `agent%d startpos (%f, %f, %f) %d` |
| 6 | `0xDFB78D` | `sub_34D740` | 导航网格路径处理选项 |
| 7 | `0xE77000` | `sub_75BEF0`, `sub_75D2A0` | PhysX/几何处理分支（按 24 字节元素遍历）|

`sub_9AD40`（feature 2/3 的消费者）是**组件 tick 派发器**：逐条遍历 40 字节表项，
按 `[entry+0x18]` 的位 `4` / `0x10` 分别调用 `vtable+8` / `vtable+0x10`。

**这 7 个 feature 没有一个与反作弊相关**，全是引擎侧的调试/行为开关。
开关字节地址与 `eplogic` 的几个全局（`0xEA4AB0` 日志器、`0xEA4AC0/AC8/AD8` 回调与通道）
相邻，纯属同一编译单元的数据布局巧合。

另有 `C_logic.SetLogicFeature`（RVA `0x94AD0`，签名 `ii`）也会写 feature 2 的同一字节，
错误串同样是 `feature value error`。

---

## 4. Python 侧接入（已定位）

调用方：`scriptclient/steamlogic/defender.py`
反编译产物：`decompiled_data3_full/scriptclient/steamlogin/defender.py`

### 4.1 完整规则表

`g_ScanRule` 共 11 条，全部是窗口标题黑名单：

| key | 窗口标题 |
|---|---|
| `yixiu` | 一修大师 |
| `wemod` | WeMod |
| `fengling` | Gunfire Reborn Early Access Plus |
| `xiugaiqi` | 枪火重生修改器 |
| `ce` | Cheat Engine |
| `gb` | GameBuff |
| `mw` | 喵玩 |
| `nc` | NeoCell |
| `fengling1.0` | Gunfire Reborn v1.0-v202 |
| `fengling1.0CN` | 《枪火重生》 v1.0-v202 |
| `lm` | 懒喵修改器 |

规则串的实际格式（注意**末尾有分号**，§2.5 的语法描述需按此更正）：

```python
f'ruleName:{k};ruleType:title;titles:{v};'
```

### 4.2 生命周期

```python
GameLogin(pid, sUserName, iAccountID, iServerID, sBuildID, iOverSea):
    net.GS2CGameInfo3()                       # 通知服务器开始
    sExtra = json.dumps({level, role_name, account_name, login_time}).encode('gbk')
    if not m_Inited:
        m_Inited = True
        GameInit(sBuildID, iOverSea)          # → C_logic.GameInit(...)
        C_logic.GameLogin(pid, accountID, serverID, sExtra, GetConfig(), m_NetMode)
    else:
        C_logic.GameRoleLogin(pid, accountID, serverID, sExtra)

GameInit(sBuildID, iOverSea):
    C_logic.GameInit(sSdkId, sBuildID, iOverSea,
                     json.dumps({}), EpCallback, EpScannerCallback)
    AddRule()
    Call_Out(Heartbeat, 60, 'Heartbeat')

Heartbeat():                                  # 每 60 秒
    Remove_Call_Out('Heartbeat')
    Call_Out(Heartbeat, 60, 'Heartbeat')
    AddRule()                                 # ← 全量重下发所有规则
```

`m_NetMode = 2`，与 §2.3 中 cmd 42 携带的 i32 对应。

**心跳每 60 秒重灌一遍全部规则**，这就是日志里规则列表成批重复出现的原因。

### 4.3 检测结果去向

```python
def EpCallback(iCode, sDesc):    net.GS2CGameInfo1(iCode, sDesc)   # ← cmd 53
def EpScannerCallback(sResult):  net.GS2CGameInfo2(sResult)        # ← cmd 73
```

`net.py` 侧：

```python
GS2CGameInfo1(iCode, sDesc) → archivenet.DN_GS2CGameInfo1({'Code': iCode, 'Desc': sDesc})
GS2CGameInfo2(sResult)      → archivenet.DN_GS2CGameInfo2({'Result': sResult})
GS2CGameInfo3()             → archivenet.DN_GS2CGameInfo3({})
```

**客户端本地不做任何处置**（不弹窗、不退出、不封锁），检测结果全部经游戏自身的逻辑通道
上报服务器，由服务端决定后续。这是典型的「客户端只观测、服务端才裁决」设计。

### 4.4 渠道 SDK ID

`GetGameSDKID(iOverSea)` 按渠道返回：

| 渠道 | SDK ID |
|---|---|
| `CHANNEL_ZHANMENG` | `566f78a483be4065a854e65d833b63f8` |
| `CHANNEL_WEGAME` | `74166f3c9c3842eca4575b3ce5584186` |
| `CHANNEL_STEAM`（海外）| `657c11d4fa2f49278c010eb3a848e1c1` |
| `CHANNEL_STEAM`（国内）| `75b0779405ff4d95a49c5871bdc71306` |

这 4 个值同时出现在 `GameAssembly.dll` 的 IL2CPP 字符串字面量表中，C# 侧与 Python 侧共用。

### 4.5 引擎配置 blob

`GetConfig()` 返回一段硬编码 base64（1260 字符），解码后 **944 字节**，作为 `C_logic.GameLogin`
的第 5 个参数（`sssysi` 中的第二个 `s`）传给扫描引擎。

- 熵 7.7616，长度是 16 的整数倍 → 分组加密
- 用 metadata 的 AES-128 主密钥 `2B7E...5F4C` 试解失败（可打印率仅 36%），说明是独立密钥
- 由 native 引擎自行解密，Python 侧只做透传

---

## 5. C#(IL2CPP) 处罚层

反作弊的**判定**在 native 扫描引擎，**上报**经 m1logic4 的 Python 回调，**处置**则完全在
`GameAssembly.dll` 的 C# 侧。核心类 `Game.SFLoginManager`。

### 5.1 类结构

```csharp
public class SFLoginManager                       // TypeDefIndex 36151
{
    private const string CHECK_FILE_NAME   = "check.ini";
    private const string FILE_SECTION_NAME = "Recoed-";     // 原文拼写如此
    private const string OPEN_TIME_NAME    = "OpenTime";
    private const string CHECK_TIME        = "CheckTime";
    private const string MATCH_TEAM_MSG    = "[自动处罚]";

    private int  ScannerNum, CurClearNum;
    private string ReportSource, LSCheckTag;
    private long m_StartTime;
    private int  m_punishtime;
    private bool IsPunish;
    private readonly List<int> levellist;                   // 封禁时长阶梯

    public int  RemainPunishTime  { get; }
    public long PunishAbortTime   { get; }
}
```

### 5.2 三个检测入口

| 方法 | VA | 对应 Python | 来源 |
|---|---|---|---|
| `EPFuncCB(int code, string msg)` | `0x184D302E0` | `EpCallback(iCode, sDesc)` | 反作弊通道 cmd 53 |
| `ScanFuncCB(string msg, int punish, int push)` | `0x184D314F0` | `EpScannerCallback(sResult)` | 反作弊通道 cmd 73 |
| `LSFunc(object sData)` | `0x184D30BF0` | — | LS 网络通道（`NetFunc.lsnetclient`）|

三者**都只在 `GameSceneManager.IsInWar()` 为真时生效**，不在战斗中仅记日志。

**`EPFuncCB`** — 严重度编码在 code 里：

```csharp
string s = Format(code, msg);
int sev = int.Parse(s.Substring(1, 2));          // 取字符串第 1~2 位
bool punishable = (sev == 2 || sev == 3);        // 仅这两档触发处罚
DebugDY.ColorLog(4051, $"EPStableCB:{code}->{msg}");
if (ReportSource 为空)  ZMInfoPush.PushCheatInfo(CurTeamInfo() + "," + 日志);
else if (punishable) { C2GSImmortalFunc(1,0); ClientFuncRecord(ReportSource + 日志); }
```

**`ScanFuncCB`** — `punish` / `push` 由引擎侧给定：

```csharp
DebugDY.ColorLog(4051, $"ScannerCB:{msg} punish:{punish} push:{push}");
if (ReportSource 为空) {
    if (punish == 2 && LobbyDataManager.IsMatchChannelForTeam())
        { C2GSImmortalFunc(1,0); ClientFuncRecord(...); }
    if (push == 1) ZMInfoPush.PushCheatInfo(CurTeamInfo() + "," + msg);
} else {
    if (punish > 0) { C2GSImmortalFunc(1,0); ClientFuncRecord(ReportSource + msg); }
    ZMInfoPush.PushCheatInfo(...); ClearReportFunc();
}
if (punish) C2GSImmortalFunc(1, 0);
```

**`LSFunc`** — 唯一硬编码具体工具标签的地方：

```csharp
LSCheckTag = GameObjectExpand.ToJson(sData);          // LS 服务器下发
DebugDY.ColorLog(4051, "LSCheat=>" + LSCheckTag);
info = LobbyDataManager.CurTeamInfo() + "," + LSCheckTag;

if (LSCheckTag.Contains("pc_waigua_qianghuogm_")) goto PUNISH;
if (LSCheckTag.Contains("pc_waigua_bepinex_"))    goto PUNISH;
if (!IsNullOrEmpty(ReportSource))                 goto REPORT;
ZMInfoPush.PushCheatInfo(info);  return;

PUNISH:  ReportSource = "代码注入直接处罚:";
REPORT:  C2GSImmortalFunc(1, 0);  ClientFuncRecord(ReportSource + info);
```

两个标签常量：

| 字面量槽 RVA | 值 | 含义 |
|---|---|---|
| `0x6BEDFD0` | `pc_waigua_qianghuogm_` | 枪火GM |
| `0x6BEE038` | `pc_waigua_bepinex_` | BepInEx 类注入 |

`pc_waigua_bepinex_` 还出现在 `NetFunc.lsnetclient..ctor`（`0x180EC2720`）中，与
`'LSNet'`、`NetClient.SetClientKey` 同现。

### 5.3 处罚模型

`ClientFuncRecord(log)`（`0x184D2FDD0`）：

```csharp
ini     = IniFileUtility.GetIniFile("check.ini");
section = GetSectionName();
if (InFuncTime(ini, section))                       // 仍在上次处罚期内 → 累犯
    m_punishtime = Mathf.Max(24, m_punishtime);     // 至少 24 小时
else {                                              // 否则沿 levellist 升一级
    for (i = 0; i < levellist.Count; i++)
        if (m_punishtime < levellist[i]) break;
    m_punishtime = levellist[i];
}
m_StartTime = Utility.NowTimeSeconds();
RecordToFileFunc(ini, section);                     // 写 check.ini
```

即**阶梯式、按小时计的本地封禁**，记录在 `check.ini` 的 `Recoed-<section>` 段，
带 `OpenTime` / `CheckTime`。累犯下限 24 小时。

相关文案（IL2CPP 字面量）：

```
作弊时间:{0}  封禁:{1}小时  处罚来源:{2}  队伍情况:{3}
刷新封禁时间:{0}小时,处罚来源:{1}
上次作弊时间:{0}({1}),上次封禁{2}小时,剩余封禁时间:{3}
[自动处罚]              ,命中非处罚检测-        ,命中非处罚规则-
玩家擅自删除扫描引擎库,逃避作弊检测
通知其他队友,本端作弊被踢出战场及大厅
{0}是作弊玩家,无法使用服务器战场
{0}为作弊玩家,无法强行加入大厅
```

`,命中非处罚检测-` / `,命中非处罚规则-` 说明部分规则只记录不处罚。

### 5.4 上报与扩散

| 调用 | 作用 |
|---|---|
| `s2cnetwar.C2GSImmortalFunc(1, 0)` | 向游戏服务器打作弊标记（字面量 `C2GSImmortalFunc 玩家作弊标记:`）|
| `DYPublic.ZMPush.ZMInfoPush.PushCheatInfo(info)` | 推送作弊信息，含 `LobbyDataManager.CurTeamInfo()` |
| `ShowTeamManager` | 队伍界面展示 |
| `C2LSCheat` / `LS2CBlockChat` | LS 通道上报与禁言下发 |

**客户端不做本地封杀**：检测结果一律上报，处置由服务端与本地 `check.ini` 时限共同决定。

---

## 6. Python 侧的其它检测

除 §4 的窗口标题规则外，逻辑脚本层还有两处独立检测。

### 6.1 进程名黑名单 —— `clc_pyerror.py`

```python
class CPyError:
    m_CheatList = ['cheatengine', 'flingtrainer']

    def CheckCheat(self, sTasks):                 # sTasks 为 tasklist 输出行
        for sLine in sTasks:
            for sCheat in self.m_CheatList:
                if sCheat in sLine.lower():
                    self.m_Busted = True
                    return
```

触发时机是 **Python 抛出未捕获异常**：`ExtExceptionCallBack` → `ExtErrorInfo` →
`ColletEvidence()` 执行 `os.popen('tasklist /fo csv')` → `CheckCheat()`。
进程名列表随后分批 100 条写入 `EvidenceLog`。

`m_Busted` 由 `cl_warmgr/checkcheatelement.py` 的 `CheckPyErrorBusted()` 读取，
命中即调 `Cheat(oHero, 'pyerrEvidence', iValidNotify=1)`。

### 6.2 数值完整性 —— `cl_warmgr/checkcheatelement.py`

监听货币增减消息（`MSG_WAR_ADDGSCASH` / `MSG_WAR_CONSUMEGSCASH`），
记录值以**随机偏移**方式保存以对抗内存扫描：

```python
def GetRandomValue(self, iVal):
    iRandom = 10 + self.m_Game.Random(999)
    return (iVal + iRandom, iRandom)              # 存 (值+随机, 随机)

def RestoreRandomValue(self, iHero, sType):
    (iValue, iRandom) = tRecord
    return iValue - iRandom
```

判定分两类：

- `CheckCashChange` — 若 `实际总额 > 本次增量 + 记录值`，判作弊
- `CheckCheatByThreshold` — 单次增量超过 `GetWarData().GetThreshold(...)` 配置阈值，判作弊
- `CheckLevelCash` — 关卡结算时比对 `WarGSCash`

命中后 `Cheat(oHero, sReason, iValidNotify)`：

```python
CheatLog.Warn('%d %d cheat %s' % (gameID, pid, sReason))
oHero.Cheat()                                     # 置 m_Busted = 1
if 单机客户端 and not 权威端:
    ColletProgress(oHero)                         # 采集并上报完整进程列表
    if pid == 房主 and iValidNotify and not 单人局:
        cl_snetwar.GS2CConfirmCheat(pid, 1)       # 上报服务器
```

`ColletProgress` 同样走 `tasklist /fo csv`，正则提取进程名去重排序后分批写 `CheatLog`。

---

## 7. 整体架构

```
┌─ EPStableUnity3D64.dll  (native 扫描引擎，15MB)
│    判定层：窗口标题 / 模块 / 签名 / 哈希 规则匹配
│      ▲ cmd 15/25/32/42/53/72/73        ▼ XOR 0x9A
├─ m1logic4.dll  (内嵌 CPython 3.6，opcode 重映射)
│    C_logic.Game*  ←→  transport vtable[0xE0]
│      ▲ 规则下发                         ▼ 结果回调
├─ Python 逻辑脚本  scriptclient/steamlogin/defender.py
│    g_ScanRule 11 条窗口标题 · 60 秒心跳重下发
│    EpCallback / EpScannerCallback  →  net.GS2CGameInfo1/2
│    另有 clc_pyerror 进程名黑名单、checkcheatelement 数值完整性
│      ▼
├─ C# (GameAssembly.dll)  Game.SFLoginManager
│    EPFuncCB / ScanFuncCB / LSFunc
│    pc_waigua_bepinex_ · pc_waigua_qianghuogm_
│    阶梯封禁 → check.ini    队伍推送 → ZMInfoPush
│      ▼
└─ 游戏服务器   C2GSImmortalFunc · GS2CConfirmCheat · C2LSCheat
```

三层判定彼此独立：native 引擎负责环境扫描，Python 层负责游戏数值与异常取证，
C# 层只负责处置与上报。任一层命中都汇聚到 `SFLoginManager` 的同一条处罚路径。

---

## 8. 待办

按价值排序。

**判定层（完全未展开）**

- `EPStableUnity3D64.dll`（15MB）本身尚未逆向。目前只从协议面推断出它接收
  cmd 72 规则、回传 cmd 53/73 结果，具体的窗口枚举、模块枚举、签名与哈希比对实现均未分析。
- `ruleType` 的另外三种（`module` / `signature` / `hash`）在 Python 脚本中未被使用，
  需确认引擎侧是否已实现、以及各自的 spec 语法。
- §4.5 的 944 字节引擎配置 blob 未解密。密钥不在 metadata 那把 AES 主密钥上，
  应在 `EPStableUnity3D64.dll` 或引擎对象构造函数 `sub_7FFBF3ED2180`（RVA `0xF2180`）附近。

**处置层**

- `levellist` 的实际阶梯值未读出（`SFLoginManager` 实例字段 `+0x38`，运行时填充）。
- `GetSectionName()` 的构成未展开，决定了 `check.ini` 的分段键。
- `EPFuncCB` 中 `code` 的完整编码规则未知，只确认了 `Substring(1,2)` 解析出 2/3 为可处罚档。
- `ShowScanEngineRemoveConfirm()` 与字面量 `玩家擅自删除扫描引擎库,逃避作弊检测`
  的触发条件未追。

**逻辑通道**

- `DoCommand` / `SendToPlayers` / `WorldBroadcast` 的多播选路逻辑未展开。
- `PacketAddS` 使用 `et#|i` 格式，第三参可选；缺省宽度语义未确认。

**工程**

- IDA 完整分析跑完后复核 `m1logic4_dump.dll` 的函数边界，补齐
  `m1logic4_builtin_modules.md` 中标 `?` 的参数格式。
- feature 6（`sub_34D740`）与 feature 7（`sub_75BEF0`）只定位到所在子系统
  （导航路径处理 / PhysX 几何），具体语义未定性。
