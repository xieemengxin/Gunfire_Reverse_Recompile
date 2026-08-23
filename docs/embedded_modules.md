# 内嵌模块能不能拿到字节码

游戏进程里的模块分三类，只有一类有字节码。先给结论：

| 类别 | 例子 | 有字节码吗 | 怎么拿 |
|---|---|---|---|
| **frozen 模块** | `_frozen_importlib`、`_frozen_importlib_external` | **有** | 静态：`tools/dump_frozen_modules.py`；运行时：`_imp.get_frozen_object(name)` |
| **builtin / C 扩展** | `C_logic`、`C_frscene`、`zipimport`、`marshal`、`_io` | **没有** | 只能导 API 存根；要"反汇编"得去 IDA 看 x86-64 |
| **fls 包里的 pyc** | `clientlogic/**`、`scriptclient/**`、`StableLib/**` | 有 | 走正常流水线（解包 → convert → pycdc） |

关键区别：C 模块的函数是 `PyCFunction`，指向的是一段机器码，**根本不存在 code
object**，所以 `__code__` / `dis.dis()` / `marshal.dumps()` 全都无从下手。而 frozen
模块是编译期把 code object marshal 成一个 `unsigned char[]` 内嵌进 DLL，本质上就是
一个"没有文件的 pyc"，能整块抠出来。

---

## 一、frozen 模块

### 1. DLL 里长什么样

CPython 用一张以 `{0,0,0}` 结尾的数组存 frozen 模块：

```c
struct _frozen { const char *name; const unsigned char *code; int size; };
/* size 为负表示这是个 package */
const struct _frozen *PyImport_FrozenModules = _PyImport_FrozenModules;
```

x64 下每条 24 字节（两个指针 + int32 + 4 字节对齐）。在 `m1logic4.dll` 里实测：

```
frozen 表 @ file 0xAE17D0 (VA 0x7FFBF48C2DD0)，ImageBase 0x7FFBF3DE0000
  _frozen_importlib              29623 字节  package=False
  _frozen_importlib_external     39739 字节  package=False
  __hello__                        139 字节  package=False
  __phello__                       139 字节  package=True
  __phello__.spam                  139 字节  package=False
```

就是 CPython 自带的那 5 条，游戏没往里加东西。

### 2. 静态导出

```bash
python3 tools/dump_frozen_modules.py reverse_bin/m1logic4_dump.dll -o out/frozen
```

脚本自己定位表（找 `"_frozen_importlib"` 字符串的 VA，再在 `.rdata`/`.data` 里扫
指向它的 8 字节指针），不依赖硬编码偏移；也支持 `--table-offset` 手动指定。
产物是补好 12 字节 3.6 头的 `.pyc`，直接进流水线：

```bash
python3.6 tools/gunfire_pyc_convert.py convert-dir \
  --in-dir out/frozen --out-dir converted/frozen --map-json tools/opcode_map.json
python3 tools/pycdc_decompile_dir.py --in-dir converted/frozen --out-dir decompiled/frozen
```

两个 importlib 能完整还原（1094 / 1314 行）。`__hello__` 那三个转换会失败——它们在
`Python/frozen.c` 里是**硬编码的字节数组**，用的是标准 opcode，没跟着魔改，
不用管（也没用）。

已核对：frozen 的 `_bootstrap_external` 是原版，`MAGIC_NUMBER = 3379`，
`SOURCE_SUFFIXES` / `BYTECODE_SUFFIXES` 都没动。**import 机制的魔改不在这里，
在 C 层的 `Modules/zipimport.c`**（见 `docs/fls_entry_name.md`）。

### 3. 运行时拿

```python
import _imp, marshal
code = _imp.get_frozen_object('_frozen_importlib_external')   # 直接是 code object
open('x.pyc','wb').write(b'\x33\x0d\x0d\x0a' + b'\0'*8 + marshal.dumps(code))
```

`_imp` 还有 `is_frozen(name)` / `is_frozen_package(name)` / `is_builtin(name)`。
注意 frozen 表本身**不对 Python 暴露**，没有"列出所有 frozen 模块"的 API，只能
拿候选名一个个问 `is_frozen`。要完整清单就走上面的静态路线。

---

## 二、C 实现的模块

### 1. 有哪些

`sys.builtin_module_names` 是权威清单。`m1logic4.dll` 的 inittab 就是 Windows 版
CPython 3.6 的标准那套（文件偏移 0xACEE3C~0xACF078 连续排布）：

```
array _ast audioop binascii cmath faulthandler math nt _operator _signal
_md5 _sha1 _sha256 _sha512 _sha3 _blake2 _thread msvcrt _locale _tracemalloc
_winapi _codecs _weakref _random _bisect _heapq _lsprof itertools _collections
_symtable mmap _csv _sre parser winreg _struct _datetime _functools _json
xxsubtype zlib _multibytecodec _codecs_cn _codecs_hk _codecs_iso2022 _codecs_jp
_codecs_kr _codecs_tw marshal _io _pickle atexit _stat _opcode
```

外加 `zipimport`、`_imp`、`builtins`、`sys`。

游戏自己的原生模块（统计 `decompiled_data1_full` + `decompiled_data3_full` 里
真正写成 `import C_xxx` 的，括号是出现次数）：

```
C_logic(47) C_customnet(22) C_net(18) C_component(8) C_frgame(6)
C_object(4) C_frscene(4) C_game(2) C_debug(2) C_rdev(1) C_math(1)
C_json(1) C_core(1)
```

注意 `C_OnTrigger` / `C_UpdatePos` / `C_OnContact` 这些**不是模块**，是引擎回调的
方法名（`def C_OnTrigger(self, ...)`），别搞混。

### 2. 能拿到什么

字节码没有，但 API 表面是全的：`dir(mod)`、每个成员的 `type()`、`__doc__`、
`__text_signature__`（有的话），以及故意传错参数时报错信息里带的形参名。
`tools/runtime_probe/gfprobe.py` 会把这些导成 `.py` 存根，写 mod 的时候当接口文档用。

真要看逻辑只能反汇编：`reverse_bin/m1logic4_dump.dll.i64` 是现成的 IDA 库，
模块的方法表是 `PyMethodDef[]`，一条 `{name, meth, flags, doc}`，
顺着 `"C_logic"` 字符串的交叉引用能找到 `PyModuleDef`，再摸到方法表。

---

## 三、运行时探针

`tools/runtime_probe/gfprobe.py`。塞进 `data1.fls` 后在游戏里 import，它会转储：

```
<dump>/report.txt         sys.version / sys.path / builtin 清单 / sys.modules 全量
<dump>/frozen/*.pyc       frozen 模块的字节码（真字节码）
<dump>/stubs/*.py         C 模块的 API 存根
<dump>/codes/*.pyc        已加载 Python 模块里每个函数的 __code__
```

`codes/` 那一路是兜底：模块级的 code object 执行完就释放了，但函数对象的
`__code__` 还在，逐个 marshal 出来照样能反编译。**任何来源不明的模块**
（不在 data1~data3 里的、运行时动态生成的）都能靠这条路捞出来。

### 注入

```bash
# 1. 编译成魔改 pyc
python3 tools/m1logic_compile_custom_pyc.py \
  --src tools/runtime_probe/gfprobe.py \
  --out /tmp/gfprobe.pyc

# 2. 加进 data1.fls（entry 名会按同目录邻居的命名约定自动算，见 docs/fls_entry_name.md）
mkdir -p /tmp/add/clientlogic && cp /tmp/gfprobe.pyc /tmp/add/clientlogic/
python3 tools/fls_repack_v1.py fls/data1.fls -o fls/data1.mod.fls \
  --src /tmp/add --allow-add
```

然后需要有人 import 它。两种办法：

* **改一个启动期必经模块**，加一行 `import gfprobe`。
  `clientlogic/clinterface/cli_init.py` 的 `ClientInit()` 很合适——它是客户端
  最早跑的逻辑入口，那里已经 `import sys` / `import site` 了。
* **设环境变量 `GF_PROBE_DIR`**：模块 import 时会自动跑一次 `dump()`，
  但仍然得先有人 import 它，所以还是要挂第一条。

探针整体包在 try/except 里，出错只打印不抛，不会把游戏搞崩。

### 一个坑

游戏进程里 `marshal.dumps` 走的是**魔改 marshal**（受
`M1LOGIC_CUSTOM_MARSHAL` 环境变量控制），导出来的不是标准格式。
`tools/gunfire_pyc_convert.py` 两种都认，直接喂给它就行。
