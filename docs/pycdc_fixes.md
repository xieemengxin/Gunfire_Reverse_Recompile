# pycdc 反编译修复记录（往返可编译 / 可运行）

目标：`converted/*.pyc → pycdc → .py → m1logic 回编译 → 回包`，产出的 `.py` 不但要能编译，
还要**编回去还是同一份逻辑**。

验证手段是一条闭环回归：`tools/pycdc_roundtrip_check.py`。它把原始 pyc 和「反编译再编译」
出来的 pyc 逐条指令比对，再用 `tools/pyc_semantic_diff.py` 滤掉编译器的等价编码差异，
最后把两遍反编译的源码互相 diff。指标见下面「结果」。

---

## 一、结果

以 `data1` 为基准（第一轮：2026-05 旧版 23940 个 pyc；第二轮：2026-11-27 新版 24930 个 pyc）：

| 指标 | 修复前 | 第一轮后 | 第二轮后（2026-11） |
|---|---|---|---|
| 语法错误（无法编译） | 0 | 0 | 0 |
| 回编译失败 | 1 (`wm3020.py`) | **0** | **0** |
| 反编译告警（可疑文件） | 无检测 | 5 | **0** |
| 字节码不一致文件数 | 5632 | 892 | 826（几乎全是等价编码差异） |
| **语义不一致文件数**（第二轮引入） | — | 743 | **1**（见第四节） |
| 源码往返不稳定文件数 | 1915 | 344 | **38** |

字节码不可能完全归零：游戏发行包的编译器与本仓库 recompiler 的 peephole 输出存在等价差异
（`JUMP_FORWARD`/`JUMP_ABSOLUTE` 编码、`JUMP_IF_*_OR_POP` 折叠、函数尾部不可达的
`return None`、模块级 `STORE_GLOBAL` vs `STORE_NAME`、元组解包拆成多条赋值等）。这些不改变
运行语义，由 `pyc_semantic_diff.py` 归一化掉（第五点六节）；剩下的「语义不一致」才是
反编译真还原错了的地方。第一轮的「892 个字节码差异」里其实混着 700 多个真 bug，
第二轮（第七节）就是按语义比对的结果逐类修掉的。

---

## 二、修复的语义 bug（会改变游戏行为的）

### 1. 浮点常量被 `%g` 截断（`pycdc/bytecode.cpp`）

`print_const` 用 `formatted_print(pyc_output, "%g", value)` 输出 `double`，有两个后果：

* **精度丢失**：只保留 6 位有效数字。语料里 72 处常量被改值，例如
  `6.774193548387097 → 6.77419`、`0.30000000000000004 → 0.3`、`-1.530224 → -1.53022`。
* **类型退化**：整数值的浮点变成整数字面量。语料里 29444 处，例如
  `0.0 → 0`、`(1.0, 1.0, 1.0) → (1, 1, 1)`。引擎侧的 C 函数按 float 取参时类型就变了。

改成 CPython `repr()` 的算法：找能精确往返的最短有效位数，再按 `exp < -4 || exp >= 16`
决定是否用指数形式，最后保证字面量里一定带 `.` / `e`，输出与 `repr()` 完全一致。
`TYPE_FLOAT`（旧 marshal 的字符串浮点）和复数同样处理。

### 2. 字典字面量顺序被反转（`BUILD_MAP`）

`BUILD_MAP_A` 从栈上弹出键值对后直接 `map->add(...)`，而栈序是源码序的**逆序**。
Python 3.6 的 dict 保序，游戏代码会遍历 `m_AIConfig` 这类表，顺序错了行为就错了。

```python
# 原始
m_AIConfig = {(0, 1): ..., (0, 2): ..., (1, 0): ..., (0, 3): ...}
# 修复前反编译成
m_AIConfig = {(0, 3): ..., (1, 0): ..., (0, 2): ..., (0, 1): ...}
```

收集完再反向插入即可。（`BUILD_CONST_KEY_MAP` 原本就处理对了。）

### 3. 字典推导式的键值互换（`MAP_ADD`）

Python 3.8 才把 `MAP_ADD` 的操作数顺序改成「值在上、键在下」；3.6 是**键在栈顶**。
pycdc 按 3.8 的约定读，于是 3.6 的字典推导式键值全反：

```python
{name: id(name) for name in lst}   →   {id(name): name for name in lst}
```

按 `mod->verCompare(3, 8)` 分支处理。

### 4. `not (a or b)` 丢括号

`if` / `elif` / `while` / 三元表达式打印否定条件时直接输出 `" not "` 再打印条件，没有加括号。
`not` 比 `and`/`or` 结合更紧，于是 `not (A or B)` 变成 `not A or B` —— 条件整个反了。
新增 `print_negated_condition()`，对 `and`/`or` 和三元表达式补括号。

### 5. 两个条件跳转被错误合并成 `and`/`or`

只有三种形态才是短路布尔：两跳同目标（`and`）、第一跳落在第二跳指令上
（`JUMP_IF_*_OR_POP` 的值链）、第一跳落在第二跳之后（`or`）。原来的判断只看
`curblock->end() <= offs`，把**嵌套 if** 也吞掉了：

```python
# 原始
if a:
    if b:
        return 1
elif c:
    return 2
# 修复前
if a or b:      # 逻辑完全错了
    return 1
if c:
    return 2
```

加了形态门槛 `end() == offs || end() <= pos`，不符合的落回嵌套 if。

### 6. 合并布尔条件时丢掉极性

即便形态对，原来的代码也只按「两跳都是 jump-if-true」这一种情况处理否定，混合极性时
把第一个操作数的否定弄丢了：

```python
# 原始：A and B and not C
# 修复前：not (A and B and C)      ← A 为假时结果相反
```

按「跳转极性 → 进入函数体的条件」重新推导，需要时用 `negate_condition()` 给操作数套 `not`
（并折叠双重否定），已验证 `A and not B` / `not A or not B` / `not A and B` / `A or not B`
四种混合形态都能精确往返。

### 7. `else` 挂到了错误的 `if` 上

一条 `JUMP_FORWARD` 可能同时是若干层 if 的终点：内层 if 落在跳转目标上（自然结束），
而这条跳转引入的 `else` 属于**在此处结束的外层 if**。原来一律挂给最内层：

```python
# 原始
if oAttack:
    ...
    if oAttack.HasAttr('Scale'):
        ...
else:
    vPos = oSkill.m_Base['vStart']
fAngle = cl_math.CalAngle2D(...)

# 修复前：else 挂到了最内层 if，而且求值栈错位导致 cl_math 变成 None
        if fRatio != 1:
            ...
        else:
            vPos = oSkill.m_Base['vStart']
fAngle = None.CalAngle2D(...)
```

新增 `block_ends_at_jump()`：先把落在跳转目标上的 if/elif、以及正好在此结束的 else
逐层收掉，确认外层是「end == 当前位置」的 if/elif 之后再建 else。

### 8. 循环体末尾的 `break` 被吞掉

`POP_BLOCK` 处有一段「块尾是关键字就删掉」的逻辑，本意是去掉 pycdc 自己合成的冗余
`continue`，结果把真实的 `break` 也删了（语料里 67 处）：

```python
for iPerform in lstPerfrom:
    ...
    oPerform.ModifyColdTime(oTarget, -iFrame)
    break          # ← 被删，循环从「只处理一个」变成「处理全部」
```

只在关键字不是 `KW_BREAK` 时才删。

### 9. 二元运算符优先级/结合性

`cmp_prec` 用 `binChild->op() - binParent->op()`（枚举序差）判断是否加括号。枚举序不等于
优先级（`%` 排在 `//` 后面、`@` 排在最末），而且**同级右操作数**一律不加括号：

```python
# 原始： fVal * ((10000 + x) * 0.0001)
# 修复前：fVal * (10000 + x) * 0.0001      ← 浮点结合律不成立，结果不同
```

改成真正的优先级表 `bin_prec()`：优先级不同按高低判断；同级时左结合运算符的右操作数必须加
括号，`**` 反过来。

### 10. 负数字面量作 `**` 的底数

`**` 比一元负号结合更紧，`-1 ** i` 会被解析成 `-(1 ** i)`：

```python
# 原始： (i1 + 1) // 2 * (-1) ** i1 * 15
# 修复前：(i1 + 1) // 2 * -1 ** i1 * 15
```

`print_ordered` 里对「`**` 的左操作数是负数字面量」补括号。

### 11. 关键字默认参数顺序反了

`ASTConstMap` 的值按栈序（逆序）保存，而 `MAKE_FUNCTION` 取 kwdefaults 时正序遍历：

```python
# 原始： def SendMsg(..., *args, iSub = -1, oGame = None)
# 修复前：def SendMsg(..., *args, iSub = None, oGame = -1)
```

### 12. `from ... import *` 丢了相对层级

`IMPORT_STAR` 的打印分支没有输出层级点号：

```python
# 原始： from ...branch import *
# 修复前：from branch import *      ← 导入到了完全不同的模块
```

### 13. `return` 之后的 `JUMP_FORWARD` 被当成死代码，丢掉 `elif` / `else`

`JUMP_FORWARD` 分支开头有一条 `if (prev_terminal_flow) break;`，用来跳过 `return` 后面的死跳转。
但当 if 分支正好以 `return` 结尾时，这条跳转恰恰是「跳过 else」的那一跳：

```python
# 原始
if a:
    if b:
        return 1
elif c:
    return 2
return 3
# 修复前（a 为真、b 为假时行为不同）
if a:
    if b:
        return 1
if c:
    return 2
return 3
```

改成先判断这条跳转是否会给「正好在此结束的 if/elif」引入 else，是则不按死代码处理。

### 14. 循环里 `A or B` 被拆成嵌套 if（条件整个反掉）

短路 `or` 的形态是「第一跳 jump-if-true 落到函数体、第二跳落到 else」。但当这段代码在
循环体里、else 分支是 `continue` 时，第二跳是**向后**跳（跳回循环开头），于是
`offs < curblock->end()`，被合并分支的前置条件 `curblock->end() <= offs` 挡掉，退化成嵌套 if：

```python
# 原始
for k, d in items():
    if d['Wait'] or d['Live']:
        ...
# 修复前（等价于 not Wait and Live，条件反了）
for k, d in items():
    if not d['Wait']:
        if d['Live']:
            ...
```

而且它和「真的写成嵌套 if」的源码解出来一模一样，两种截然不同的逻辑被解成同一份代码。

把前置条件改成精确列举四种合法形态（`end()==offs` / `end()==curpos` / `end()==pos` /
旧的反向守卫），其中 `end()==pos`（`or` 形态）不再要求第二跳的方向。语料里 **58 个文件、
849 行**因此被修正，包括 `cl_math.py` 的包围盒判定（`if A<lo or A>hi: return False`
被解成 `if not A<lo: if A>hi: return False`）。

---

## 三、可读性 / 保真度改进

### 15. 装饰器还原成 `@decorator`

`rewrite_named_function_args()` 会把内联的具名函数提出来变成 `name = <function>`，装饰器于是
被写成 `cm = classmethod(cm)`。语料里 49663 行、8197 个 code object 受影响。这种写法对
`classmethod` 恰好等价，但对引用函数自身名字的装饰器是**错的**：

```python
@p.setter
def p(self, v): ...
# 被写成（def 先把 p 重新绑定成函数，p.setter 随即 AttributeError）
def p(self, v): ...
p = p.setter(p)
```

新增 `merge_decorated_function_store()`：在 STORE 处识别「调用链最内层就是刚提出来的同名函数」
的形态，撤销提取，再由 `extract_decorated_function()` / `print_function_decorators()` 打印成
`@deco` 行。支持叠加装饰器和带参装饰器。

### 16. `not (a.b)` 去掉多余括号

属性访问结合最紧，`not` 后面永远不需要括号。

### 17. 栈跟踪失败会报警告

以前求值栈错位时 pycdc 静默输出 `None`（`None.CalAngle2D(...)` 这种运行必崩的代码）。现在
属性访问和调用缺少目标时会往 stderr 打警告，回归脚本据此把可疑文件列出来。

---

## 四、已知残留

第一轮留下的 5 个 `A or (B and C ...)` 告警文件，第二轮用前瞻扫描（第七节「多操作数条件」）
解决了，告警已归零。

当前 data1 只剩 **1 个**语义不一致的函数：

```
clientlogic/clinterface/clclient/clc_reload.py   superreload
```

形态是 try/finally 嵌套，内层 `try: return ... finally: ...` 的 `return` 之后，
`POP_BLOCK` 等收尾指令作为死代码被删掉了：

```python
try:
    try:
        name = module.__spec__.name
    except AttributeError:
        name = module.__name__
    ...
    try:
        return _superreload(module, ...)
    finally:
        try:
            del _RELOADING[name]
        except KeyError:
            pass
finally:
    if dummy_module is not None:
        sys.modules[module.__name__] = dummy_module
```

pycdc 会丢掉**外层**的 `try/finally`（`finally` 里那段恢复 `sys.modules` 的代码丢失）。这是
开发期热重载工具，游戏逻辑不走它；要改这个文件时手工把外层 try/finally 补回去。

data3（`scriptclient`）语义不一致为 0。data2 全部是打包进去的 CPython 3.6 标准库
（`packfls/python36_lib/StableLib`），还有 227 个文件不一致、26 个告警、4 个回编译失败
（生成器/协程/复杂 try 等），这一轮没处理：改游戏用不到它们，原版源码就在
`m1logic_recompiler/Lib/`。

---

## 五、顺带修掉的 recompiler bug（`UNARY_INVERT` opcode 映射）

`m1logic_recompiler/Python/marshal.c` 的 `m1_std_to_custom()` 里，108 条映射有 107 条与
`tools/opcode_map.json`（IDA 逆向 `m1logic4.dll` 得来）一致，只有一条对不上：

```c
case 15: return 24;   /* UNARY_INVERT -> 自定义 24 */
/* 且没有 case 10（UNARY_POSITIVE）的条目 */
```

而映射表说自定义 24 = `UNARY_POSITIVE`、自定义 73 = `UNARY_INVERT`（原始包里自定义 73 出现
21 次、24 出现 1 次，也符合「`~` 常用于清标志位」的分布）。后果：

* 任何含 `~x` 的改动回编译后写入的是 `UNARY_POSITIVE`，进游戏行为错误；
* 含 `+x` 的源码直接报 `unmarshallable object` 编不出来（`wm3020.py` 就是这么失败的）。

已改成 `case 10: return 24; case 15: return 73;`，重新编译 `build-macos` 并更新
`tools/m1logic_python3.6_macos`。四个一元运算符现在都能精确往返，`wm3020.py` 也能编译了。

---

## 五点五、模块级 `global` 声明丢失

pycdc 在函数体里会输出 `global a, b`（`printDocstringAndGlobals` 那套），但那个标志只在
打印完 `def ...():` 之后置位，**模块顶层永远不输出**。后果：

```python
# 原始字节码（模块级最后一句）
BUILD_MAP
STORE_GLOBAL   g_ClassifyNotify

# 反编译出来
g_ClassifyNotify = { ... }        # 少了前面的 global 声明

# 回编译
STORE_NAME     g_ClassifyNotify   # 和原始对不上
```

模块级 `globals() is locals()`，所以 `STORE_NAME` / `STORE_GLOBAL` 行为等价 —— 但它让
**字节级往返验证做不了**，真差异会被这一条噪声淹掉。data1 里 108 个模块中招。

`ASTree.cpp` 的 `decompyle()` 末尾补了模块级分支。`getGlobals()` 只由 `STORE_GLOBAL` /
`DELETE_GLOBAL` 填充（`ASTree.cpp:1321` 和 `:3374`），所以它恰好就是需要声明的名字集，
不会把普通的全局**读取**也列进来。

一个坑：`from __future__ import ...` 必须是文件里第一条语句，`global` 插它前面会
`SyntaxError`。所以那个分支会先把开头的 future import 排空再打印 `global`。
（`cl_behavior/workspace.py` 和 `cl_behavior/debug/net.py` 就是这么炸的。）

效果（对那 108 个受影响模块，用 `tools/pyc_semantic_diff.py` 量）：

| | 改动前 | 改动后 |
|---|---|---|
| 语义一致 | 5 / 107 | **67 / 107** |
| 重编失败 | 0 | 0 |
| 字节码差异 | 101 / 107 | 34 / 107 |

91 个文件变好，**0 个变差**。另外抽了 200 个不含模块级 `STORE_GLOBAL` 的文件，
输出与改动前逐字节一致 —— 新分支只在 `globs` 非空时触发，不会波及其它文件。

---

## 五点六、`pyc_semantic_diff.py`：把 peephole 噪声和真差异分开

`pycdc_roundtrip_check.py` 报的 `bytecode diff` 里混着两类东西，而且它**比较的是
opname 序列，对跳转目标是盲的**（Python 3.6 的 `dis` 给跳转指令的 `argrepr` 是空串），
所以「diff 为 0」并不代表逻辑一致。

`tools/pyc_semantic_diff.py` 做归一化后再比（每一步都保持语义）：

* **强制优化到底**：两边都喂给 CPython 3.6 自己的 `PyCode_Optimize`（ctypes 调用），事先
  给每条跳转垫满 `EXTENDED_ARG`、lnotab 传空，peephole 的两个「整段放弃」条件都不会触发
* 抽掉 `EXTENDED_ARG`；跳转目标换算成**目标指令的序号**；`JUMP_FORWARD`/`JUMP_ABSOLUTE`
  统一成「无条件跳到 N」，并沿无条件跳转穿透到终点
* `UNARY_NOT; POP_JUMP_IF_X` 折成反向跳转；`not in`/`is not` 的跳转同样规范化
* 删掉执行不到的指令和跳到下一条的空跳转
* 常量按值比（集合常量按元素排序）；嵌套 code object 按「在父函数里被加载的顺序」配对
* 比参数名、docstring、闭包变量、签名/flags；**不比**常量表顺序、names 顺序、stacksize

为什么必须折平 peephole：CPython 3.6 的 `peephole.c` 有两个整段放弃条件——lnotab 里出现
255（某一行生成了 ≥255 字节的字节码，取决于源码怎么换行）和「新目标需要更多
`EXTENDED_ARG`」（取决于跳转距离）。同一份源码在游戏的编译器和本地 recompiler 下就会一处
优化一处不优化。peephole 的每个变换都是语义等价的，所以两边都优化到底后一致 ⇒ 原本等价。

用法：

```bash
python3.6 tools/pyc_semantic_diff.py 原始.pyc 重编.pyc   # 退出码 0 = 语义一致
```

`pycdc_roundtrip_check.py` 第 6 步会自动对所有字节码不一致的文件跑一遍，报 `semantic diff`。

---

## 五点七、3.6 变量注解：两个新 opcode（2026-11 游戏更新引入）

2026-11-27 的版本里 `cl_container/statecon.py` 第一次在类体里写了变量注解：

```python
class CStateContainer(cl_container.CListContainer):
    ...
    if TYPE_CHECKING:
        m_Item: Dict[int, cl_state.CState]
```

这在 3.6 下编出 `SETUP_ANNOTATIONS` / `STORE_ANNOTATION` 两条指令，整条链路三处都不认：

| 环节 | 症状 | 修法 |
|---|---|---|
| convert | `unmapped custom opcode 57 in CStateContainer` | `tools/opcode_map.json` 补 `57 -> 85`、`121 -> 127` |
| pycdc | `Unsupported opcode: STORE_ANNOTATION`，类体只剩 4 行，**所有方法丢失** | `ASTree.cpp` 补 `STORE_ANNOTATION_A` |
| recompiler | `unmapped opcode 85 in code object` | `marshal.c` 的 `m1_std_to_custom` 补 `85 -> 57`、`127 -> 121` |

映射的依据：`57` 出现在类体 `__qualname__` 赋值之后、第一条语句之前，正是 CPython
`compiler_body` 插 `SETUP_ANNOTATIONS` 的位置；`121` 紧跟注解表达式
（`Dict[int, cl_state.CState]` 的 `BINARY_SUBSCR`），参数是 names 下标 `m_Item`。
两个自定义编号都没被现有映射占用，与 recompiler 的输出表也不冲突。

`STORE_ANNOTATION` 是 3.6 独有的（3.7 起降成 `__annotations__[name] = T` 的
`STORE_SUBSCR`，pycdc 原本只认后者）。`x: T = v` 在 3.6 编成
`v; STORE_NAME x; T; STORE_ANNOTATION x`，所以紧邻的同名普通赋值会并成一条
`x: T = v`；不并也行，两种写法编出来字节相同。

修完 `statecon` 类体往返语义一致，整包回编译失败仍为 0。

---

## 六、跑回归

```bash
# 先确保 pycdc 是最新的
cmake --build pycdc/build -j8

# 快速样例（几秒）：每个样例是一类修过的 bug 的最小复现
python3.6 tools/pycdc_samples/run.py

# 完整闭环（约 3 分钟 / 25k 文件）
python3 tools/pycdc_roundtrip_check.py --in-dir converted/converted_data1

# 保留中间产物 + 导出完整报告（report.json 里 "semantic" 是语义不一致的文件和函数）
python3 tools/pycdc_roundtrip_check.py \
    --in-dir converted/converted_data1 \
    --work out/rtcheck --keep --top 30 --report out/rtcheck/report.json
```

看 `semantic diff`：它应该只包含第四节列出的已知文件，多出来的就是新引入的回归。
`decompile warnings` 应为 0；`bytecode diff` / `source instability` 不应比基线明显变差。

改 pycdc 的流程：先写最小复现放进 `tools/pycdc_samples/`，`run.py` 确认它失败 → 修 →
`run.py` 全部通过 → 跑完整闭环，对比修改前后的 `semantic` 文件清单，确认只少不多。

---

## 七、第二轮（2026-11）：按语义比对逐类修复

游戏 2026-11 更新后重跑闭环，`bytecode diff` 853 个文件里用语义比对一筛，有 700 多个是真的
还原错了逻辑。下面按类列出修法，括号里是 `tools/pycdc_samples/` 下对应的最小复现。改动
都在 `pycdc/ASTree.cpp`（另注明的除外），绝大多数只对 3.6–3.9 生效。

核心问题只有一个：**CPython 3.6 peephole 的跳转穿透**。它把「跳到一条无条件跳转」改成
直接跳到终点，而 pycdc 的块结构是靠跳转目标推断的——穿透之后，if 的结束位置、else 的归属、
循环的出口都会错位。而且穿透是逐条、按顺序做的，还会因为 `EXTENDED_ARG` 放不下而放弃，
所以同一个函数里有的跳转穿透了、有的没有。下面大部分修复都是在「认出被穿透的跳转」。

**语句结构**

| 症状 | 修法 | 样例 |
|---|---|---|
| `a, b = b, a` 被拆成两句赋值 | `ROT_TWO`/`ROT_THREE` 识别为元组赋值 | rot |
| `while cond:` 变成 `while True` + 内部 break，或者循环后的代码被吞进循环 | while 条件允许落在 `POP_BLOCK`，记录真实循环出口 | plain |
| 循环内 if 延伸到循环末尾时被提前关闭；`if ...: continue` 的位置错 | `loop_backedge()`：在被穿透到循环头的跳转里找出「本该跳到哪条回边」 | back, back2 |
| `for-else` 的 else 整段丢失或丢第一句 | else 块建成已初始化的；`SETUP_LOOP` 目标被穿透时不建伪 else | forelse, elifloop |
| `else` 里 `if` 后面还有语句却被并成 `elif`（语句被挪出 else） | elif 折叠前检查内层 if 的出口是否就是 else 的出口 | elifx, elify |
| 循环体末尾的 `if A: (if/else) elif B:`，`elif` 变成独立 `if` | 内层 else 结尾那条跳回循环头的跳转，若外层 if 也在此结束，按「跳过 elif」的 `JUMP_FORWARD` 处理；`JUMP_FORWARD` 遇到已结束的 else 时交给外层 if | elifend, elifnest |
| else 分支以 `continue` 结尾，`continue` 丢失 | else 末尾跳回循环头、又不是最后一条回边 → `continue` | elsecont |
| 大函数里 `elif` 挂到最深层的 `if` 上 | 子块的结束位置截到父块结束处（跳转目标只会比真实结束晚，越过父块的部分必然是穿透）；父块末尾若是跳过 else 的跳转，截到它之前；合并出的 and/or 条件块同样截断 | extarg, deepelif, clamp2, clamp3, orterm |
| `continue` 后面不可达的「跳过 else」跳转被当成第二个 `continue`，外层 if 提前结束 | 刚结束的 if 正好在这条跳转之后结束时忽略它 | deadjmp |
| elif 分支以 `continue` 结尾，后面的 else 分支被挪到整个 if 之后 | `continue` 后紧跟本 if 的跳过 else 跳转时不关块 | contelse |
| if 里 `for-else` 的 else 以 `continue` 结尾，被当成 if 的 else；或 if 以 for-else 结尾后接 elif 时 elif 丢失 | 区分 if-else 与循环 else（看前一个兄弟节点），循环语句是否在此结束看 `SETUP_LOOP` 目标 | forelse2, forelif |
| `if c: raise E` 后跟死代码 `return`，后面的语句全部不见 | raise 之后若还有同块死代码，不急着关块（peephole 只删 return 后的死代码，不删 raise 后的） | raiseret |
| 循环末尾 elif 链中带 else 的 elif：else 分支被挪到整个链之后 | elif 分支的跳转若被穿透回循环头（分不清 `continue` 与跳过 else），不折叠成 elif，保留 `else: if ...` | elifelse |

**条件与表达式**

| 症状 | 修法 | 样例 |
|---|---|---|
| 链式比较 `a < b < c` 被拆成 `and`，中间操作数求值两次 | 识别 `DUP_TOP ROT_THREE COMPARE_OP JUMP_IF_FALSE_OR_POP` 链 | chain |
| `x = a or b` 还原成 `if not a: pass` + 裸的 `b` | 预扫描值上下文的 and/or，并还原 peephole 的 `JUMP_IF_*_OR_POP → POP_JUMP` 改写 | val, val2, notor |
| `p and (b or a) or ...` 嵌套错位 | peephole 把内层 or-pop 沿同向链串跳到外层终点，按外层结束位置还原 | valmix |
| `a and (b or c)`、`not r or r.x > 3 and r.y` 被合并错（两两合并表达不了右结合） | 前瞻扫描整段条件跳转，递归拆分成 and/or 树 | creg, andc |
| `if a or b and c:` 体的第一句也是 if 时整个条件识别失败 | 条件区间尝试所有连续子段（不只是去掉开头） | orand |
| 推导式里的 `not` 条件、多个 `if` 子句只剩最后一个 | 条件取反并 AND 到一起 | comp |
| else 里的三元表达式被当成 `elif` | elif 折叠前检查是否是两臂都只有表达式的三元 | tern |
| `(a if c2 else b) if c1 else d` 丢掉 `a`；三层嵌套三元乱掉 | 向前的 `JUMP_ABSOLUTE` 在 if/else 分支里按 `JUMP_FORWARD` 处理；在 `JUMP_FORWARD` 关 else 时先折叠内层三元并保留其值 | nterm |
| `return (a if c2 else b) if c1 else d` 变成 `if/return` 且丢值；`range(0, 三元链, 1)` 只剩常量 | peephole 把跳到 `RETURN_VALUE` 的跳转换成了 `RETURN_VALUE`，按打开 else 的跳转目标把它还原成跳转；循环公共尾折叠在有值在途时不触发 | nterm2 |
| try 里的三元表达式让 except 块继承脏栈（多出 `g`、`print` 这样的裸表达式语句） | 三元折叠时弹掉 else 自己的栈历史 | misc2 |
| `self.x += 1` 之后的 except 块开头多出一句裸的 `self` | `DUP_TOP` 紧跟 `LOAD_ATTR`（增量属性赋值）时只复制栈顶，不压链式赋值标记 | augtry |
| `(a + b)[0]`、`(f or g)(x)`、三元在真值臂/条件里不加括号 | 下标/调用对象、三元的真值臂和条件按优先级加括号 | paren, nterm |
| `{None: v}` 被打印成 `{**v}` | `BUILD_MAP` 的 None 键不再当成 `**` 标记 | misc1 |
| `x in {a, b}` 输出成 `frozenset({a, b})`（编回去是函数调用） | frozenset 常量（只可能来自 peephole 折叠）打印成集合字面量（`bytecode.cpp`） | fset |

**异常处理 / 其他**

| 症状 | 修法 | 样例 |
|---|---|---|
| `except X as e:` 输出成显式的 `try: ... finally: e = None; del e` | 绑定之后的 None 占位节点也跳过，让已有的清理代码展开逻辑生效 | exret |
| 循环末尾 `except: pass` 被还原成 `except: continue`（3.6 里 except 内的 `continue` 是 `CONTINUE_LOOP`，编回去不同） | `POP_EXCEPT`/`END_FINALLY` 之后跳回循环头的跳转不是 `continue` | excont |
| except 里 `if ...: return` 之后的语句被挪进 try 的 `else:` | return 在嵌套块里时，不据此认定 except 块已结束 | exif |
| 模块级 `global g` 之后 `from m import ..., g` 被拆成 `g = g` | `STORE_GLOBAL` 也并入 import 列表 | misc1 |
| `def f(a: int) -> str` 注解丢失 | `MAKE_FUNCTION` 解析注解字典 | annot |

样例集合在 `tools/pycdc_samples/`，`run.py` 的文档字符串里有一一对应的说明。

---

## 八、第三轮（2026-11-27）：从「逻辑一致」到「逐字节一致」

前两轮的目标是语义一致（`pyc_semantic_diff.py` 归一化 peephole 差异之后比）。这一轮的目标
是回编译出来的 pyc 和官方产物**逐字节相同**（这个目标后来放弃了，见第九节；本节的条目
留作排版逻辑的说明）。recompiler
一侧的修正（编码约定、lnotab 坐标、单元模型 peephole、marshal 引用标记）都在那份文档里，
这里只记 pycdc 的改动。

### 18. 语句放回原来的行（`pycdc/lineshape.cpp`）

pycdc 原来完全不管行号：每条语句一行、def 前空一行。回编译出来 `co_lnotab` /
`co_firstlineno` 几乎全不对，而且 lnotab 还会影响 peephole（放弃条件）、影响常量表去重
（code object 相等要比 `co_firstlineno`，同一行的两个相同 lambda 会被合并成一个常量——
之前 103 个文件「code object 数量不对」全是这个）。

做法：

* `PycCode::lineForOffset()` 解析 lnotab（3.6–3.9）；`BuildFromCode` 每取一条指令就把当前
  行号、偏移放进全局变量，`ASTNode` 构造时记下来。
* 打印时在叶子节点（名字、常量、空容器）前写带内标记 `\x01B<行号>\x02`，在块头、def、class、
  return/raise/break/continue 前写 `\x01A<行号>\x02`（只定位、不断行）。赋值目标降级成 A：
  目标在值之后求值，带的是语句最后一行。f-string 内部不打标记。
* `shape_source_lines()` 拿到完整输出后统一排版：语句（含它括号内的续行）取最小行号作锚点，
  前面补空行推到原行；语句内部行号更大的 B 标记前插 `\` 续行；本该和上一条在同一行的，
  简单语句用 `; ` 接上，单行 suite 并回 `if x: return y`；括号内 pycdc 自己断的行（dict 每项
  一行）按行号并回或拉开。
* 头部注释放得下就在文件开头，放不下（首条语句在前几行）就挪到文件末尾；
  `m1logic_repack_v1.py` / 回归工具的头部解析改成首尾都看。新增 `# CoFilename:` 记原始
  `co_filename`。`--no-line-layout` 关掉排版。

### 19. `not (a or b)` / `not (a and b)` 不再展开成 `not a and not b`

3.6 编 `if not (a or b):` 是 `a; JUMP_IF_TRUE_OR_POP L; b; L: UNARY_NOT; POP_JUMP_IF_FALSE`，
peephole 折掉 `UNARY_NOT` 之后 L 变成 `POP_JUMP_IF_TRUE`；or-pop 被访问时目标还是
`UNARY_NOT`，所以保留下来。条件树构建里把「同类 or-pop 链全部指向段尾 `POP_JUMP_IF_TRUE`」
认成一个整体叶子（`CondNode` kind 3）。混合的 or-pop（`JUMP_IF_TRUE_OR_POP` 和
`JUMP_IF_FALSE_OR_POP` 都落在同一终点）是右嵌套链：`not (a or b and not c)`。另外，or-pop
落脚的若是一条条件跳转，两者必须在同一个区域里，否则 not 分组会被拆成
`... and not a` + `if not b:`。样例 notgrp。

### 20. 嵌套 `if a:` / `if not b:` 不再并成 `a and not b`（仅 3.6）

3.6 只在 `not x` 是整个 if 条件时才把它折成 `POP_JUMP_IF_TRUE`；`a and not b` 里
`UNARY_NOT` 和跳转之间隔着汇合标签，折不掉。所以「两个测试从同一出口离开、其中一个是
`POP_JUMP_IF_TRUE`」只可能是嵌套 if。区域构建拒绝这种叶子，两两合并也不合并；
第 19 条的折叠 not 分组同理（分组必须是整个区域，由它产生的 if 块也不参与两两合并）。
`assert` 的语境正好相反（为真跳过），测试后紧跟 `LOAD_GLOBAL AssertionError` 的不适用。
3.7 起 `compiler_jump_if` 会直接为 `and not` 生成 `POP_JUMP_IF_TRUE`，所以只限 3.6。
样例 notgrp。

### 21. 结尾的 `return None`：显式写的保留，`pass` 的行号还给 `pass`

编译器自己补的 `return None` 本身不带行号，但「最后一条语句不产生代码」（`pass`）时，
那条语句的行号会落到隐式 return 上。规则：

* 结尾 `LOAD_CONST None` 不起 lnotab 条目 → 编译器补的，删掉（原逻辑）。
* 起条目、且前一条语句是体为空的 if → 是那个 if 体里 `pass` 的行号：把带行号的 `pass`
  放进去（`pass` 不产生代码，行号只决定隐式 return 报哪一行）。
* 起条目、在函数里 → 源码写的 `return` / `return None`，保留。
* 起条目、在类体 / 模块里（不能写 return）→ 是结尾 `pass` 的行号，输出带行号的 `pass`；
  整个模块只有一个 `pass` 时也一样。
* 补出来的空函数体 `pass` 带上隐式 return 的行号，单行的 `def f(x): pass` 能还原。

样例 retnone、loopelif。

### 22. `None` 常量带上自己的行号

pycdc 把 `LOAD_CONST None` 压成空指针，空指针带不了行号，跨行的 dict / 调用参数里的
`None` 都被挤到上一项的行上（data1 里约 1000 个 code object）。`FastStack` 压入空指针时
记下当前行号；建 list/tuple/set/dict、函数调用（位置参数、关键字参数、`CALL_METHOD`）
出栈时把空指针换成带原行号的 `None` 常量节点。

### 23. 跨行写的折叠元组按元素逐行放

`(10.0,\n 5.0,\n 7.0)` 这样每个元素一行的常量元组，peephole 折叠后元素的
`LOAD_CONST` 都没了，但它们的行条目全留在折叠结果那条指令的偏移上。`PycCode::linesAt()`
取出同一偏移上的所有条目，条目数等于元组叶子元素数时（data1 里 364/378 例如此）
逐个元素打行标记。lineshape 在括号内断行不再加 `\`。

### 24. 循环体末尾的 if/elif 链（仅 3.6）

```python
for s in xs:                       for s in xs:
    if s == 'i':                       if s == 'i':
        out.append(1)                      out.append(1)
    elif s == 'f':          vs             continue
        out.append(2)                  if s == 'f':
                                           out.append(2)
```

左边每个分支跳过其余分支的 `JUMP_FORWARD` 落在循环回边上，peephole 把它穿透成跳回
循环头的 `JUMP_ABSOLUTE`，于是和右边字节码完全相同——只有行号表能区分：写出来的
`continue` 是语句、必起行条目，编译器的跳转没有。没有行条目的这种跳转在进入 opcode
分派前还原成跳到回边的 `JUMP_FORWARD`，链就按 if/elif/else 出来了。样例 loopelif。

### 25. `return a if c else b`（仅 3.6）

peephole 把三元真分支末尾「跳到 `RETURN_VALUE` 的 `JUMP_FORWARD`」换成 `RETURN_VALUE`，
结果和 `if c: return a` + `return b` 字节码相同。区别：`if` 写法里 `return a` 是语句，
测试后的第一条指令必起行条目；三元的真分支没有。预扫描时（从后往前，先处理嵌套在假分支
里的三元）把这种 `RETURN_VALUE` 还原成跳到假分支末尾 `RETURN_VALUE` 的 `JUMP_FORWARD`；
真分支里被穿透到最终 `RETURN_VALUE` 的 or-pop 也改回指向真分支末尾。顺带修掉了
`return (a or b) if c else d` 被还原成 `if c: return b` + `return a or d`（语义错误）的
老问题。lambda 体同理。样例 ternret、tern。

### 26. 以「各分支都 return 的 if/else」结尾的函数保留 `else`（仅 3.6）

跳过 else 的 `JUMP_FORWARD` 紧跟在 return 后面，被 peephole 当死代码删掉；但它原本的
目标——函数结尾的隐式 `return None`——是独立基本块，删不掉，留成一段死代码。省略
`else` 回编译就没了这段。规则：字节码以 `RETURN_VALUE; LOAD_CONST None; RETURN_VALUE`
结尾、后两条没有任何跳转指向且无行条目时，把最后一个「体以 return 结束」的 if/elif
之后的语句收进 `else:`。体以 return 结束时加不加 else 只差这段死代码，所以总是安全的。
样例 deadtail。

### 27. 其他行号细节

* lambda 的 `co_firstlineno` 是 `lambda` 关键字所在行：打印 lambda 前补行标记。
* 空容器（`{}` `[]` `()` `set()`）由自己那条指令构建，带行标记；3.6 不折叠 0 元素元组，
  `()` 是一条 `BUILD_TUPLE 0`。
* `startsLine()` 不把 `(255, 0)` 拆块当成条目。

### 28. 循环里 `continue` 之后的 `elif`（仅 3.6）

`if a: continue` 后接 `elif b:` 时，编译器照样在 `continue` 后面生成跳过 elif 的跳转；它是
死代码，但 3.6 的 peephole 只删 return 之后的死代码，于是它被穿透成又一条跳回循环头的
`JUMP_ABSOLUTE`（无行条目）。原来 pycdc 把它当多余的跳转丢掉，`elif` 变成独立的 `if`。
现在 if 块保持打开，交给第 24 条的改写还原成前跳。样例 loopelif。

### 29. 内层 if 链的结束标签留下的死跳转（仅 3.6）

```python
if not a:
    if b: return 1
    elif c: return 2
    else: return 3
else:
    return 4
```

外层 if 跳过 else 的 `JUMP_FORWARD` 紧跟在 `return 3` 后面，按理是死代码；但它的位置恰好是内层
if 链的结束标签（内层各分支的跳转原本指向这里），是一个基本块的开头，peephole 删不掉。原来
`return` 已经把外层 if 关掉，这条跳转就被当死代码丢了。现在：这种「return 之后、无人跳到、
无行条目」的跳转重新打开刚关掉的 if 开出 else；同时外层 if 体里最后一个「体以 return 结束」
的 if 也补上 else（否则回编译时这里没有标签，跳转会被删掉）。和第 26 条共用
`wrap_else_after_returning_if()`。循环里同样的跳转被穿透成回跳，经第 24 条的改写后走同一条路。
样例 deadtail d6、d7。

### 30. 循环体最后写的 `continue` 保留

`for x in xs: ...; continue` 的 `continue` 紧挨着循环自己的回边，原来在 `POP_BLOCK` 处当作
合成的回跳删掉。3.6 下它的跳转起行条目（编译器自己的跳转从不起行条目），说明是源码写的，
保留。样例 loopelif f7、f8。

### 第三轮结束时的残留

常量折叠（71 个文件）已在第九节解决；其余见 `docs/custom_pyc_format.md` 第六节。

---

## 九、第四轮（2026-11-27）：目标收回到「语义 + 控制流一致」

第三轮之后曾继续往「逐字节一致」推进：从常量表反推被折叠的常量表达式、给被 peephole 删掉的
死代码补占位语句、反编译后回编译并对着官方产物逐个试写法（「编译器当裁判」）、从官方包统计
驻留字符串集合来对齐 marshal 的引用标记、convert 为行号表做的两处补充。这些都只为字节 / 行号
服务，而且后三样要拿官方产物当输入，换一个游戏版本就得重来，**已全部删除**。现在的要求：

> 反编译出的源码逻辑正常，回编译后语义和控制流与原件一致。行号、常量表布局、指令编码不比。

回归也跟着改了：`pycdc_roundtrip_check.py` 以前只对「操作码序列不同」的文件做语义比对，操作码
相同、跳转去向不同的错误会漏掉（下面第 32 条就是这样漏的）。现在对**每个文件**都比。

第三轮为还原行号做的排版（`lineshape.cpp`、第 18 – 30 条）留着：它在 pycdc 内部自洽，不依赖
任何外部输入，输出的源码也更接近原文的分行；但它不再是验收标准。

这一轮留下的都是语义修复：

### 31. `return` / `raise` 之后的代码不能丢

3.6 的 peephole 只删「return 之后、下一个跳转目标之前」的指令，所以**还留在字节码里的指令
都是源码里写了的**。pycdc 原来有几处把它们当噪声扔掉：

* 打印时在 return / raise / continue / break 之后截断；
* if 体以 `raise` 结尾时，后面那条跳过 else 的 `JUMP_FORWARD` 被忽略，else 体变成 if 之后的
  平级语句（if 体以 return 结尾的情况第 13 条修过，现在两者走同一条路）；
* `JUMP_FORWARD +0`（`else: pass`）被跳过。

compile.c 只在 if 体之后、为了跳过 else 才生成 `JUMP_FORWARD`，所以这条跳转在，else 就在。

### 32. 带 else 的嵌套 if 不能并成 `and`

```python
elif a:                 #          elif a and b:
    if b:               #   不是       X
        X               #          else:
else:                   #              continue
    continue
```

只有 b 不成立时，左边不走 else，右边走。循环里 `a` 的假出口被穿透成「跳回循环头」，`b` 的假
出口是向前跳，旧代码看到「一个向后、一个向前」就保守地并成 `and`。现在要求两个出口最终落到
同一处才合并；`loop_backedge` 找 if 体的范围时，也认得「体内的测试经由体自己的收尾跳转被
穿透」这种目标。样例 `andelse`。`crt_raycasttimer.HitTargetClient` 原来就是这样被还原错的。

### 33. `try/finally` 的 try 体以 `try/except` 开头

```python
try:
    try: A
    except E: B
    C                   # 只要这里还有语句，外层的 finally 就整个丢了
finally:
    D
```

`SETUP_FINALLY` 紧跟 `SETUP_EXCEPT` 被当成一条 `try/except/finally` 语句，finally 只在紧跟
except 之后才认。按定义 `try: A except: B finally: D` 就是 `try: (try: A except: B) finally: D`，
所以现在 `SETUP_FINALLY` 一律开自己的 try，内层 try 是整个 try 体时由打印环节折回一条语句。
顺带修了一处栈历史多弹（以 else 结尾的 try 语句收尾时）。样例 `tryfin`。
`clc_reload.superreload` 和标准库的 `ElementTree.XMLParser.close` 因此修好。

### 34. `await x` / `yield from x` 是表达式

`x = await f()`、`return (yield from g())` 原来输出成无法编译的占位节点。现在只有后面跟着
`POP_TOP` 才是语句，其余情况作为表达式留在栈上。

### 结果

| | data1（24930） | data3（795） | data2（814，原版标准库） |
|---|---|---|---|
| 回编译失败 | 0 | 0 | 0 |
| 语义 / 控制流不一致（全量比对） | **0** | **0** | 71 |

data2 剩下的是 `with`、`try` 套 `with`、async for / with 的还原，游戏脚本里没有这些写法。
