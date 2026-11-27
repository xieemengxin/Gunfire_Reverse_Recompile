# 游戏自定义 pyc 格式与官方编译器模型

`data1~3.fls` 里的 pyc、服务器下发的热更新 payload 都是这个格式。本文记录它的完整结构，
以及 recompiler 写这个格式时遵循的编码模型。回编译的要求是**语义和控制流与原件一致**，
不要求与官方产物逐字节相同（见第五、六节）。

相关实现：

| 环节 | 位置 |
|---|---|
| 解码（custom → 标准 3.6） | `tools/gunfire_pyc_convert.py`（`decode_custom_stream`、`custom_lnotab_entries`） |
| 编码（标准 → custom） | `m1logic_recompiler/Python/marshal.c`（`m1_encode_code_bytes`） |
| 官方 peephole 的单元模型版 | `m1logic_recompiler/Python/m1_peephole.h` |
| 语义 / 控制流比对 | `tools/pyc_semantic_diff.py`、`tools/pycdc_roundtrip_check.py` |

---

## 一、IDA 核对（2026-11-27，`reverse_bin/m1logic4_unpacked_iat.dll`）

| 函数 | 地址 | 作用 |
|---|---|---|
| evalframe | `sub_7FF9642A9F20` | 主分发 `switch`（0x7ff9642aa602，252 个 case） |
| `r_object` | `sub_7FF9642F8F70` | marshal 读对象，`'c'` 分支读 code object |
| `do_richcompare` | `sub_7FF96426F620` | 比较运算符字符串表 `<, <=, ==, !=, >, >=`（未打乱） |

结论：

* **opcode 映射没变**。`tools/opcode_map.json` 原有的 111 个 custom opcode，逐个按 handler
  的特征核对（调用的 `PyNumber_*` 带的运算符字符串、错误信息、栈操作、block 类型常量）全部
  对得上。
* evalframe 还支持 7 个之前没映射的 opcode，已补进 `opcode_map.json` 和 recompiler：

  | custom | 标准 | 依据 |
  |---|---|---|
  | 5 | GET_ANEXT (51) | `'async for' requires an iterator with __anext__ method` |
  | 11 | GET_AITER (50) | `'async for' requires an object with __aiter__ method` |
  | 69 | BEFORE_ASYNC_WITH (52) | 两次特殊方法查找 + 调用，后接 GET_AWAITABLE 快速路径 |
  | 78 | PRINT_EXPR (70) | `lost sys.displayhook` |
  | 106 | NOP (9) | 直接回到分发 |
  | 136 | SETUP_ASYNC_WITH (154) | 双参数、相对跳转、block 类型 236（SETUP_FINALLY） |
  | 211 | BUILD_SET_UNPACK (153) | `_PySet_Update` 循环 |

* **code object 结构没变**，但有两处之前没被工具链注意到的约定（第三节、第四节）。

---

## 二、code object

`r_object` 的 `'c'` 分支：

```
int argcount, kwonlyargcount, nlocals, stacksize, flags, split   ← split 写到 code+136
object co_code, consts, names, varnames, freevars, cellvars, filename, name
int firstlineno
object lnotab
```

比标准 3.6 多一个 `split`：`co_code` 由两条流拼成，`co_code[:split]` 是 op 流，
`co_code[split:]` 是参数流。evalframe 用两个指针分别取指（`f_lasti` 记 op 流偏移，
frame+124 记参数流偏移）。

---

## 三、co_code：op 流 + 参数流

| 指令 | op 流 | 参数流 |
|---|---|---|
| 普通，参数 ≤ 0xFF | `op` | `arg` |
| 无参指令（标准 opcode < 90） | `op` | **恒为 1**（evalframe 不读） |
| 普通，参数 > 0xFF（marker） | `118 op` | `hi 0 lo` |
| 跳转（双参数），坐标都 ≤ 0xFF | `op` | `a1 a2` |
| 跳转，坐标 > 0xFF（marker） | `118 op` | `hi1 hi2 lo1 lo2` |

* 每个 code object 的 op 流末尾**多一个不配参数的 106**（NOP），`split` 计入它。
* 跳转的两个坐标：`a1` = 目标在 op 流的位置，`a2` = 目标在参数流的位置（相对跳转是到本指令
  末尾的距离）。双参数 opcode：110 136 140 151 173 185 195 197 208 217 220 236 240。
* marker 后面紧跟的 opcode 若是上面这些跳转，就按 4 字节参数读，否则按 3 字节读；中间那个
  字节进入一个持久的进位寄存器，官方产物里恒为 0。

「无参填 1」和「末尾 106」是全量统计出来的固定约定（data1/2/3 和服务器热更新无一例外）。
之前 recompiler 没照做，产出的 co_code **一个都不和官方相同**——convert 成标准字节码后比
才看不出来（`payload_equivalence_check.py` 说的「字节级等价」是 convert 之后的）。

---

## 四、官方编译器的「单元模型」

官方编译器是 CPython 3.6 的 compile.c + peephole.c，但 wordcode 的一个单元对应最终
**参数流里的一个字节**：

| | 参数 ≤ 0xFF | 参数 > 0xFF |
|---|---|---|
| 普通指令 | 1 单元 | 3 单元 |
| 跳转 | 2 单元 | 4 单元 |

跳转参数是目标的单元坐标（参数流位置），照 CPython 惯例再乘 2。汇编（求跳转坐标）和
peephole 都在这个模型里跑，最后才拆成两条流。依据：

1. **lnotab 是 op 流坐标**，生成规则（命中 238029/238032 个 code object）：
   官方偏移 = 2 × 参数流位置，在这个偏移空间里按 CPython `assemble_lnotab` 编码
   （地址差 > 255 拆 `(255,0)`），再把每个累计偏移映射回 op 流位置
   （落在第 k 条指令第 j 个单元上 → `op_pos[k] + min(j, op_len[k]-1)`）。所以官方 lnotab
   里会出现 `(127,0)(128,0)`、`(85,0)` 这样的拆分块，而从不出现 255。
   之前 convert 原样拷贝、recompiler 写标准偏移——**标准侧行号是错的，游戏里回编译模块的
   报错行号也是错的**。
2. **常量折叠在下标 256 处停止**：`(x,)` 这种单元素元组，原跨度 `LOAD_CONST 小下标 +
   BUILD_TUPLE` 是 2 单元，新常量下标 ≥ 256 需要 3 单元，`copy_op_arg` 放不下就放弃。
   `cl_monster/load.py` 里最后一个被折叠的元组常量下标正好是 255。
3. **「放得下却用了 marker」的跳转**：peephole 缩短代码后保留原尺寸（CPython 的
   `EXTENDED_ARG 0` 填充语义），在 custom 里就是高字节为 0 的 marker。
4. 「跳转变长就整段放弃」「lnotab 出现 255 就放弃」两个判断也按单元尺寸算，所以官方和标准
   3.6 放弃优化的函数不同（这是之前 `UNARY_NOT` 不折叠、残留 `return None` 等差异的来源）。

### 单元的排列：操作码在前，多出来的参数字节在后

上面的「单元模型」只说了每条指令占几个单元。单元内部怎么排，是从原始字节读出来的
（marker 跳转的参数流是 `hi1 hi2 lo1 lo2`，普通 marker 是 `hi 0 lo`），并且用它能推出
之前各自当特例处理的三件事：

```
普通指令        (op, arg)
跳转            (op, a1) (--, a2)
marker 前缀     (118, hi1) (--, hi2)      后面接上面两种之一
```

官方的汇编器和 peephole 是原版代码跑在这个数组上，所以原版公式里「操作码后面那个单元」
指到的是指令自己的尾随单元：

1. **相对跳转距离 255 就得用 marker**。相对参数从「操作码之后」量起，比真实距离多 1（多的
   正是跳转自己的尾随单元），所以真实距离 ≤ 254 才放得进直接形式；绝对跳转没有这一格，
   目标坐标 ≤ 255 都是直接形式。数据：官方产物里坐标恰为 255 的直接绝对跳转 24 个，
   距离恰为 255 的相对跳转 3 个、全是 marker。
2. **or-pop 改写「放不放得下」看的是目标跳转的尾随单元**。`x: JUMP_IF_FALSE_OR_POP y`、
   `y: JUMP_IF_TRUE_OR_POP z` 改写成 `x: POP_JUMP_IF_FALSE y+1`，原版的 `y+1` 是
   「y 的操作码之后」——在这个布局里是 y 的最后一个单元，比「y 之后那条指令」小 1。
   `urllib/parse.py::urlsplit`（下一条指令在 256，判据看到的是 255，放得下，改写）和
   `cl_platformdata/pc/throw/p1445.py::Action`（下一条在 257，看到 256，放不下，不改写）
   正好卡在两边。
3. **改写之后不再穿透**。那个坐标不是一条指令的开头，原版 `nexti = h` 回头再看时找不到
   可穿透的无条件跳转。这就是下面那条「42 个文件」的行为差异的原因，不再是独立的经验规则。

实现：`m1_peephole.h` 内部仍用 CPython 的前缀式排列（原版的模式匹配代码不用动），在上面
三处套用推论（`M1_JUMP_DIRECT_MAX`、`m1_unit_after_opcode`）。

> 官方编译器本身无从查证：`m1logic4.dll` 的版本串是
> `3.6.3 (...) (encrypt, doublehash, fake_compiler)`，`builtin_compile`
> （`sub_7FF964322B50`）调用的 `PyAST_CompileObject`（`sub_7FF963EFC240`）是直接
> `return 0` 的空桩。本节每一条都是从官方产物的字节里读出来的（操作码与参数字节的排列）。

（上面第 3 条在数据上的表现：42 个文件）：`JUMP_IF_*_OR_POP` 被改写成「跳过第二个测试」的
`POP_JUMP_IF_*` 之后，官方不再对它做跳转穿透（标准 3.6 用 `nexti = h` 重新处理一次）。

recompiler 的实现：compile.c 在 `M1LOGIC_CUSTOM_MARSHAL` 下不跑标准 peephole；marshal.c
写 custom 格式时先按单元模型求布局（`assemble_jump_offsets` 的等价迭代），生成单元模型
wordcode 和 lnotab，跑 `m1_peephole.h`（peephole.c 的单元模型版），再从结果里每条指令的
单元数读出直接/marker 编码。

---

## 五、marshal 流：FLAG_REF 与 co_filename

marshal 给引用计数 > 1 的对象打 `FLAG_REF`，后面再遇到同一个对象就写 `TYPE_REF`。recompiler
用的就是标准 marshal 的这套逻辑，不做任何额外处理。

驻留字符串全进程共享，所以一个只在本模块出现一次的名字带不带标记，取决于编译进程里别处有没有
人引用它。官方产物和我们的产物在这一位上会有出入，但它**只影响文件里的字节，不影响加载出来的
对象**：带了标记而没人引用，读的时候只是多登记一个用不到的引用槽。以前为了对齐这一位，先是在
编译脚本里手抄名单、后来改成从官方包里统计出一份字符串集合喂给编译器，两种做法都绑死在某个
游戏版本的官方产物上，已全部去掉。

`co_filename` 是 `..\clientlogic\xxx.py` 这种 Windows 相对路径。pycdc 在头部注释写
`# CoFilename:`，`m1logic_compile_custom_pyc.py --dfile-from-header` 和回包工具用它作 dfile，
报错栈里的文件名才和原版一样。

---

## 六、验证

不和官方产物逐字节对拍。验证的是「反编译 → 回编译」之后语义和控制流不变：

```bash
python3 tools/pycdc_roundtrip_check.py --in-dir converted/converted_data1
```

| | data1（24930） | data3（795） | data2（814，原版标准库） |
|---|---|---|---|
| 回编译失败 | 0 | 0 | 0 |
| 语义 / 控制流不一致 | **0** | **0** | 71（pycdc 对 `with` / async 等写法的还原，游戏脚本里没有） |

热更新 payload 的自组装（`docs/bytecode_exec.md`）另有 `tools/payload_equivalence_check.py`。
