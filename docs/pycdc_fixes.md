# pycdc 反编译修复记录（往返可编译 / 可运行）

目标：`converted/*.pyc → pycdc → .py → m1logic 回编译 → 回包`，产出的 `.py` 不但要能编译，
还要**编回去还是同一份逻辑**。

验证手段是一条闭环回归：`tools/pycdc_roundtrip_check.py`。它把原始 pyc 和「反编译再编译」
出来的 pyc 逐条指令比对，再把两遍反编译的源码互相 diff。三个指标见下面「回归数据」。

---

## 一、结果

以 `data1`（23940 个 pyc）为基准：

| 指标 | 修复前 | 修复后 |
|---|---|---|
| 语法错误（无法编译） | 0 | 0 |
| 回编译失败 | 1 (`wm3020.py`) | **0** |
| 反编译告警（可疑文件） | 无检测 | **5**（已定位，见第四节） |
| 字节码不一致文件数 | 5632 | **892**（其余为编译器等价编码差异） |
| 源码往返不稳定文件数 | 1915 | **344** |

字节码不可能完全归零：游戏发行包的编译器与本仓库 recompiler 的 peephole 输出存在等价差异
（`JUMP_FORWARD`/`JUMP_ABSOLUTE` 编码、`JUMP_IF_*_OR_POP` 折叠、函数尾部不可达的
`return None`、模块级 `STORE_GLOBAL` vs `STORE_NAME`、元组解包拆成多条赋值等）。这些不改变
运行语义。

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

## 四、已知残留（5 个文件，需要人工核对）

以下文件里存在 `A or (B and C ...)` 形态：第一个条件跳转直接跳进函数体，而函数体入口在后续
若干个条件跳转之后。pycdc 的线性解码在合并时看不到「函数体入口」，会退化成嵌套 if，并且求值栈
错位产生 `None.<attr>`：

```
clientlogic/cl_action/ac_pfative.py          WeaponDamage
clientlogic/cl_behavior/nodes/composites/parallel.py   Update
clientlogic/cl_item/component/comenhance.py
clientlogic/cl_platformdata/custom/state/customaction.py
clientlogic/cl_warmgr/weaponanalyse.py
```

这类形态与「`if not a:` 带 else 的嵌套 if」在数值特征上完全一致（都是 `pos < end() < offs`），
不做前瞻扫描无法区分，所以没有硬改。这 5 个文件会被回归脚本的 decompile warnings 列出来，
改这些模块前先手工对照 `pycdas` 输出修正条件。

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

## 六、跑回归

```bash
# 先确保 pycdc 是最新的
cmake --build pycdc/build -j8

# 完整闭环（约 2 分钟 / 24k 文件）
python3 tools/pycdc_roundtrip_check.py --in-dir converted/converted_data1

# 保留中间产物 + 导出完整报告
python3 tools/pycdc_roundtrip_check.py \
    --in-dir converted/converted_data1 \
    --work out/rtcheck --keep --top 30 --report out/rtcheck/report.json
```

看三个数字：`decompile warnings` 必须是已知的 5；`bytecode diff` / `source instability`
不应该比上面的基线更差；新出现的差异签名要逐个查明。
