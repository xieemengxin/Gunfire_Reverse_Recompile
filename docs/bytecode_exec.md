# 自组装 code object，走 exec 执行任意 Python

绕开被阉割的 `compile()`：主机侧编译，游戏侧只负责 `marshal.loads` + `exec`。

目标是替掉 GM 工具里那套逐个 C API 拼 Python 对象的 lua bridge —— 想跑什么直接写
Python，编译成 payload 打进去。

---

## 一、为什么可行

游戏阉割的是 `compile()`，不是执行链。`clc_version.UpdateLogicScriptByteCode`
本身就在干这件事：

```python
def UpdateLogicScriptByteCode(sCode):
    sCode = base64.b64decode(sCode)
    sCode = marshal.loads(sCode)     # 自定义 marshal，还在
    exec(sCode)                      # exec，还在
```

服务器每次登录都通过它推三段热更新代码进来。既然官方能这么用，我们也能 ——
缺的只是"生成游戏认的 code object"这一步，而 recompiler 正好补上。

```
Python 源码
   │  m1logic_python3.6_macos（打乱的 opcode + M1LOGIC_CUSTOM_MARSHAL=1）
   ▼
 .pyc ──去掉 12 字节头──▶ marshal 流 ──base64──▶ payload
                                                    │
游戏侧：marshal.loads ──▶ code object ──▶ exec  ◀───┘
```

---

## 二、证据：与官方产物字节级等价

不是推测。拿服务器真实下发的三段热更新当基准，反编译成源码后用我们的
recompiler 编回去，逐个 code object 比对：

```
$ python3 tools/payload_equivalence_check.py

样本 114348_001.pyc   co_filename=FixGM2v1.py                      2 个 code object
  <module>                  一致   co_code 100 字节 逐字节相同
  <module>/C_DebugGMCall    一致   co_code   4 字节 逐字节相同
  行号表（firstlineno/lnotab）: 一致（不参与判定）
  custom 字节流（marshal 整体）: 与服务器逐字节相同（不参与判定）
样本 114348_002.pyc ...（同上，三项全部一致）
样本 114348_003.pyc ...（同上，三项全部一致）

汇总: 3/3 等价
```

判定口径是执行语义：`co_code` / `co_stacksize` / `co_flags` / `co_names` / `co_varnames` /
`co_freevars` / `co_cellvars` / `co_consts` / `co_argcount` 等字段在**标准化之后**一致。

另外两行是更严的附加信息：行号表（2026-11-27 起 pycdc 会把语句放回原来的行）和 custom
格式的整段 marshal 字节流。现在三段样本连这两项都和服务器下发的**逐字节相同**，即我们的
recompiler 产物与官方编译器产物无法区分。custom 格式和官方编译器的细节见
`docs/custom_pyc_format.md`。（2026-11-27 之前这里写的「字节级等价」只是转成标准字节码
之后的比较：recompiler 当时没按官方的 op 流 / 参数流约定编码，custom 字节其实全都不同。）

这个检查应该在每次动 recompiler 或 opcode_map 之后重跑，防止悄悄退化。

---

## 三、生成 payload

```bash
# 最简单
python3 tools/make_exec_payload.py -c "print('hello from payload')"

# 从文件，并指定 co_filename（服务器下发的长 FixGM2v1.py 这样，异常栈里会显示）
python3 tools/make_exec_payload.py --src gm/spawn.py --dfile GMSpawnv1.py

# 顺带走 pycdc 还原核对一遍，确认编出来的东西结构合法
python3 tools/make_exec_payload.py -c "..." --verify

# 要原始 marshal 而不是 base64
python3 tools/make_exec_payload.py --src x.py --raw --out payload.bin
```

`M1LOGIC_CUSTOM_MARSHAL=1` 是关键，工具内部已经设好。少了它编出来的是标准
marshal，游戏那份改过的 `marshal.loads` 认不出。

---

## 四、GM 侧怎么接

### 好消息：不需要新增 offset

`offsets.cpp` 里现有的就够，一个都不用加：

```cpp
// cl_interface.UpdateLogicScriptByteCode(base64_payload)
PyObject* name = PyUnicode_FromString("cl_interface");
PyObject* mod  = PyImport_Import(name);
PyObject* fn   = PyObject_GetAttrString(mod, "UpdateLogicScriptByteCode");
PyObject* arg  = PyUnicode_FromString(base64_payload);
PyObject* args = PyTuple_New(1);
PyTuple_SetItem(args, 0, arg);          // 偷引用，之后别再 DECREF arg
PyObject* ret  = PyObject_Call(fn, args, nullptr);
```

`cl_interface.UpdateLogicScriptByteCode` 是薄包装，转发给
`clclient.clc_version.UpdateLogicScriptByteCode`。全程记得持 GIL
（`PyGILState_Ensure` / `PyGILState_Release`，表里也有）。

### 坑：exec 的作用域

`UpdateLogicScriptByteCode` 里是**裸的** `exec(sCode)`，在函数体内执行，
没传 globals/locals。所以 payload 里定义的名字落在那个函数的局部命名空间里，
函数一返回就没了。

服务器下发的代码是靠**改模块属性**来持久化的：

```python
def C_DebugGMCall(iPlayer, code):
    pass

import cl_interface
cl_interface.C_DebugGMCall = C_DebugGMCall     # ← 这一步才让它活下来
```

payload 照这个写法来。想留下什么就显式挂到目标模块上。

### 另一条路：定向注入模块命名空间

`clc_pyextend.ExcetLeafCode` 用的是 `exec(sCode, oModule.__dict__)` ——
直接在目标模块的命名空间里执行，不用手动挂属性：

```python
oModule = sys.modules.get(sScrRootPath.replace('/', '.'), None)
exec(marshal.loads(base64.b64decode(sCode)), oModule.__dict__)
```

入口是 `clclient.clc_pyextend.AcceptExtendData(sPath, sCode, iFinish)`，
但要先按 `sPath` 走一遍动态建包，比前一条麻烦。需要往已有模块里塞一整套东西时再考虑。

细节见 [anticheat_patch.md](anticheat_patch.md) 第八节（四条下发通道）。

---

## 五、相比 lua bridge 的好处

lua bridge 那套是逐个 C API 拼对象：取模块、取属性、建 tuple、调用、拆返回值，
一个稍复杂的操作就是几十行 lua。payload 这条路直接写 Python：

```python
# 想干什么写什么，一次 exec 全跑完
import cl_interface, clclient.clc_lplayer as lp
oPlayer = lp.GetPlayer(iPlayer)
for i in range(10):
    oPlayer.AddItem(2063, 1)
```

代价是每次改都要重新编译 payload，不像 lua 能热改。两者可以共存：
lua 负责交互和试探，定型的复杂逻辑走 payload。

---

## 六、已知限制

- **异常看不到回溯。** `UpdateLogicScriptByteCode` 的 except 只调 `PythonError()`。
  payload 里自己包 try/except 并打印，否则出错只有一行日志。
- **没有 import 沙箱。** payload 跑在游戏进程里，`import` 到什么全看
  `sys.modules` 和 `sys.path` 当时的状态。早期注入时目标模块可能还没加载。
- **co_filename 只影响回溯显示**，不影响查找，随便起。但起个有辨识度的名字，
  出错时好认。
- **行号对不上不影响执行**，但异常回溯里的行号会指向你本地源码的行号。
