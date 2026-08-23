# Gunfire 逆向工作流（解包 → convert → 反编译 → 回编译）

> **只想改东西不想读全文** → `docs/modding_guide.md`（改刷怪/通关/掉落 + 两种封包的解包回包）

本仓库是对游戏《枪火重生 / Gunfire》逻辑层（魔改 CPython 3.6）的逆向与魔改工程。
完整链路分四步：**解包 FLS → 还原乱序 opcode（convert）→ 反编译成 .py → 改完回编译并回包进 FLS**。

> 注意：脚本里的工具默认基于本仓库根目录（`04 Gunfire/`）。下面命令均假设已 `cd` 到根目录。

---

## FLS 封包分工（经验）

`fls/` 下的 `data*.fls` 是游戏的逻辑封包，各包内容（按已知经验）：

| 包 | 格式 | 条目 | 内容 |
|----|------|------|------|
| `data0.fls` | FLS0 | — | 资源索引（levelconf + residx），配合 `mdataN` 使用 |
| `data1.fls` | legacy | 23941 个 pyc | **clientlogic 主逻辑**（约 29MB）：怪物属性、战场规则、构筑、道具等，`decompiled_data1_full/clientlogic` 即来自此包 |
| `data2.fls` | legacy | 814 个 pyc | **Python 3.6 标准库**（`packfls/python36_lib/StableLib/**`，asyncio/json/re…） |
| `data3.fls` | legacy | 778 个 pyc | **scriptclient 客户端脚本**（emotion / season / achievement / unlock 等） |

> data1~data3 里全是 pyc，没有 JSON。包内 entry 名不是路径，而是两个 64 位哈希
> 拼成的十六进制串，算法见 `docs/fls_entry_name.md`，工具 `tools/fls_entry_name.py`。

### data2 是原版标准库，没被动过

把 `m1logic_recompiler/Lib/` 的原版源码用仓库自带的 3.6.3 魔改编译器重编一遍，
再 convert 成标准 opcode，和包里的逐个对拍：

```
逐字节一致 666 / 814
仅跳转指令编码不同（JUMP_IF_*_OR_POP ↔ POP_JUMP_IF_*、EXTENDED_ARG）148
函数名/常量/局部变量层面的差异 0（typing、dis 等属 3.6.x 小版本漂移）
```

另外全树 grep `C_logic` / `m1logic` / `gunfire` / `clientlogic` 零命中。
**结论：data2 就是干净的 CPython 3.6.x 标准库，没有塞私货。**

一个副产品：对拍时必须加 `--optimize 2` 才对得上——游戏的标准库是
**`-OO` 编译**的（docstring 全被剥掉）。要替换 data2 里的模块，编译时也得带上，
否则字节码结构对不上原包。

> 关卡的怪物布点、刷怪规则、通关目标是 JSON 资源（line/level/map json），由 `lib_load.LoadResource` 读取，封在 `data0`（索引）+ `mdataN`（FLS0 包），见第 5 步。
> 怪物属性模板、战场规则、各类挑战定义是 Python 导表类（`cl_wardata/wm30XX.py`、`w30XX/*.py`），在 `data1`。

---

## 目录角色对照

| 目录 / 文件 | 作用 | 阶段 |
|---|---|---|
| `fls/data0.fls`…`data3.fls` | 游戏原始封包（legacy FLS，内含魔改 pyc / JSON） | 输入 |
| `reverse_bin/` | `m1logic4.dll`/`python36.dll` + IDA 库(`.i64`) + `m1logic4_opcode_review.md` | opcode 映射逆向来源 |
| `tools/opcode_map.json` | 魔改 opcode → 标准 opcode 映射表 | convert 依赖 |
| `extracted/extracted_<包名>/` | 解包出的魔改 pyc | 第 1 步产物 |
| `converted/converted_<包名>/` | opcode 还原后的标准 pyc | 第 2 步产物 |
| `pycdc/` | Decompyle++ 反编译器源码 + `build/pycdc`、`build/pycdas` | 第 3 步工具 |
| `decompiled_data1_full/clientlogic/` | 反编译出的 `.py` 源码（头部标注 "Decompyle++"） | 第 3 步产物 |
| `decompiled_data2_full/` | 反编译出的 Python 3.6 标准库（原版，见下） | 第 3 步产物 |
| `decompiled_data3_full/scriptclient/` | 反编译出的客户端脚本 | 第 3 步产物 |
| `m1logic_recompiler/` | 魔改版 CPython 3.6 源码，`build-macos/` 编出解释器 | 第 4 步工具来源 |
| `tools/m1logic_python3.6_macos` | 编好的魔改解释器（产 custom marshal pyc） | 第 4 步工具 |
| `scripts/` | 批量自动化脚本 | 各步 |
| `tools/` | 全套单步工具脚本 | 各步 |
| `level_editor_web/` | 关卡编辑器（React，浏览器内解包/预览/改刷怪/回包） | 第 5 步 |

---

## 第 1 步：解包 FLS

`tools/fls_unpacker_improved.py` 把 `data*.fls` 拆出内部的魔改 pyc / 资源。

```bash
# 单包
python3 tools/fls_unpacker_improved.py fls/data2.fls -o extracted/data2

# 批量（输出到 extracted/extracted_<名>）
bash scripts/unpack_all_fls.sh
```

常用选项：
- `--use-toc-name`：TOC 名看起来像真实路径时，用它还原文件名
- `--limit N`：抽样验证格式
- `--progress-every N`：进度打印频率

→ 产物：`extracted/extracted_data2/` 等

---

## 第 2 步：Convert（还原乱序 opcode）

游戏用了魔改 opcode，需用 `opcode_map.json` 还原成标准 pyc。**需 Python 3.6。**

```bash
python3.6 tools/gunfire_pyc_convert.py convert-dir \
  --in-dir extracted/extracted_data2 \
  --out-dir converted/converted_data2 \
  --map-json tools/opcode_map.json \
  --real-names              # 用 co_filename 还原目录结构

# 一键脚本（自动找 3.6，extracted_* → converted_*）
bash scripts/restore_all_pyc.sh
```

辅助命令：
```bash
# 只看输出路径映射，不真正转换
python3.6 tools/gunfire_pyc_convert.py convert-dir ... --list-only
# 查看每个 pyc 的 co_filename
python3 tools/gunfire_pyc_convert.py list-names --in-dir extracted/extracted_data2
```

`opcode_map.json` 来自 `reverse_bin/`（对 `m1logic4.dll` 的 IDA 逆向，见 `m1logic4_opcode_review.md`）。

→ 产物：`converted/converted_data2/`（标准 pyc）

---

## 第 3 步：反编译 pyc → 源码

两条路线，本仓库 `decompiled_data1_full` 实际用的是 **pycdc (Decompyle++)**（源码头写着 "Source Generated with Decompyle++"）：

```bash
# 路线 A：pycdc（C++，已编译好）—— 单个文件
pycdc/build/pycdc converted/converted_data1/clientlogic/cl_formula.pyc > out.py

# 路线 A：整棵目录树（多进程，按包结构输出，并汇总失败/告警）
python3 tools/pycdc_decompile_dir.py \
  --in-dir converted/converted_data2 --out-dir decompiled_data2_full

# 路线 B：uncompyle6（脚本自动 pip 装到 .cache，需 3.6）
bash scripts/decompile_all_pyc.sh converted/converted_data1 decompiled
```

→ 产物：`decompiled_<包名>_full/...`，源码头部带 `# Path:` / `# RelativePath:`（pycdc 自己写的），便于回包定位。

三个包的当前结果：

| 包 | 文件数 | ok | 告警 | 崩溃（输出为空） |
|---|---|---|---|---|
| data1 | 23940 | 23935 | 5 | 0 |
| data2 | 814 | 772 | 38 | 4 |
| data3 | 778 | 778 | 0 | 0 |

data2 的 42 个问题文件全部卡在 `with` 语句（pycdc 的 `WITH_CLEANUP` 块配对
在 `try: with ...:` 组合下会错位，`glob` / `compileall` / `uuid` / `idlelib.grep`
四个甚至递归爆栈）。这些都是原版标准库，不影响改游戏——真要看源码，
`m1logic_recompiler/Lib/` 下就是对应的原版 `.py`。

### 3.5 反编译质量回归（改 pycdc 后必跑）

`tools/pycdc_roundtrip_check.py` 跑一条闭环：`pyc → pycdc → py → 回编译 → convert → 字节码比对`，
再把两遍反编译的源码互相 diff。用来确认「反编译出来的源码编回去还是同一份逻辑」。

```bash
cmake --build pycdc/build -j8
python3 tools/pycdc_roundtrip_check.py --in-dir converted/converted_data1
```

输出三个指标，data1（23940 个 pyc）的当前基线：

```
decompile warnings : 5        # pycdc 报出的可疑文件，见 docs/pycdc_fixes.md 第四节
recompile failures : 0
bytecode diff      : 892      # 其余为编译器等价编码差异（peephole/死代码）
source instability : 344
```

pycdc 已修的语义 bug（浮点精度、字典顺序、and/or 极性、else 归属、丢 break、装饰器还原等）
和 recompiler 的 `UNARY_INVERT` opcode 映射修复，见 `docs/pycdc_fixes.md`。

---

## 第 4 步：回编译 / 回包

用魔改解释器 `tools/m1logic_python3.6_macos`（由 `m1logic_recompiler/build-macos` 编出）把改过的 `.py` 编回魔改 pyc，再塞回 FLS。

```bash
# 4a. 仅编译源码 → 魔改 pyc（自动设 PYTHONHOME/PYTHONPATH/M1LOGIC_CUSTOM_MARSHAL=1）
python3 tools/m1logic_compile_custom_pyc.py --src your_tree --out custom_pyc_tree

# 4b. 按源码头部 # Path: 回写到原 pyc 路径
python3 tools/m1logic_repack_v1.py \
  --src decompiled_data1_full/clientlogic/cl_formula.py --use-header-paths

# 4c. 一键回包进 FLS（编译 + 替换 entry + 重建 central dir + 更新 CRC/大小/偏移）
python3 tools/fls_repack_v1.py \
  --fls fls/data1.fls \
  --src decompiled_data1_full \
  --source-root decompiled_data1_full \
  --out-fls out/data1_repacked.fls \
  --manifest-out out/data1_repacked_manifest.json
```

- 只回包单文件：`fls_repack_v1.py --src .../cl_formula.py`（其余参数同上）
- 当前仅支持 legacy FLS，不支持 `FLS0`
- 回包输出建议放 `out/`，避免污染 `fls/` 源包

---

## 第 5 步：关卡配置解包（data0 + mdata → 可读 json）

关卡的刷怪/通关配置（`monsterconf` / `SpawnRule` / `linegoal`）是 JSON，封在 `data0`（资源索引）+
`mdataN`（FLS0 包）里，包内 entry 用文件名 hash 标识。本步按游戏自身的加载顺序把名字还原出来：

```bash
# 1) 解包 data0（里面只有两条：levelconf.txt + residx.txt）
python3 tools/fls_unpacker_improved.py fls/data0.fls -o extracted/extracted_data0

# 2) 还原所有关卡配置 → extracted/levelconf/<mapid>/<真实文件名>.json
python3 tools/unpack_levelconf.py

# 只校验命中率不落盘 / 连 navmesh 等二进制资源一起导出
python3 tools/unpack_levelconf.py --verify
python3 tools/unpack_levelconf.py --with-binary
```

产物 `extracted/levelconf/`：
- `<mapid>/mapinfo.json`、`<mapid>/levelinfo.json`、`<mapid>/<line名>.json`
- `manifest.json` / `manifest.csv` —— 每个文件在哪个 mdata 包、包内 hash、被哪些关卡的哪个 area 引用

当前命中：1934 条 json entry 还原 1933 条（1 条孤儿数据未反推出名字）。

说明：
- 完整机制（FLS0 格式、TOC 解密、`SetResourcePath` → `residx` → 包表 → `LoadResource` →
  `ReadFile` 的定位链路、各类资源的命名规则）见 `docs/levelconf_mechanism.md`。
- 文件名 hash 逆向自 `m1logic4.dll`，纯 Python 实现见 `tools/namehash_pure.py`
  （unicorn 版 `tools/fls_namehash.py` 为对拍基准）。**这套和 data1~data3 的
  entry 名算法不是一回事**，后者见 `docs/fls_entry_name.md`。
- 改 `<line>.json` 的 `SpawnRule` / `monsterconf` 即可改刷怪；改 `linegoal` 改通关条件；
  改 `levelconf.txt` 的 `arealine` 权重即可换线路。
- 改完 json 回包用 `tools/fls0_repack.py`（FLS0 写入端已用 289 个包原样重打包逐字节验证）：
  ```bash
  python3 tools/fls0_repack.py pack fls/mdata1.fls \
      --src extracted/levelconf/1010101 --out out/mdata1.fls
  ```
- 刷怪流程、Cond/Action 参数、字段谁读谁不读、改配置的坑，见 `docs/spawn_mechanism.md`。
- `tools/build_levelconf_manifest.py` 是旧流程（把文件改回 hash 命名再出清单），
  名字已经能还原之后不再需要。

---

## 整条链路一图

```
fls/dataN.fls
   │  ① fls_unpacker_improved.py            (unpack_all_fls.sh)
   ▼
extracted/extracted_dataN/   (魔改 pyc / 资源)
   │  ② gunfire_pyc_convert.py + opcode_map.json   (restore_all_pyc.sh, py3.6)
   ▼
converted/converted_dataN/   (标准 pyc)
   │  ③ pycdc/build/pycdc   或   uncompyle6 (decompile_all_pyc.sh)
   │     ③.5 pycdc_roundtrip_check.py 验证往返一致
   ▼
decompiled_dataN_full/...    ←── 在这里改逻辑
   │  ④ m1logic_python3.6_macos 编译 → fls_repack_v1.py 回包
   ▼
out/dataN_repacked.fls   →   覆盖回游戏
```

---

## 文档索引

| 文档 | 内容 |
|---|---|
| `docs/modding_guide.md` | **改装速查**：改刷怪、改通关条件、改掉落、data0/mdata 与 data1 的解包回包 |
| `docs/spawn_mechanism.md` | 刷怪机制、通关判定、奖励发放的完整调用链 |
| `docs/levelconf_mechanism.md` | FLS0 格式、TOC 解密、资源定位链路、关卡配置结构 |
| `docs/fls_entry_name.md` | legacy FLS（data1~3）包内 entry 名的哈希算法 |
| `docs/pycdc_fixes.md` | pycdc 修了哪些反编译 bug、回归怎么跑、已知残留 |
| `docs/embedded_modules.md` | 内嵌模块（frozen / C 扩展）能不能拿字节码、怎么拿、运行时探针 |
| `docs/anticheat.md` | 反外挂链路：BepInEx 检测、规则表格式、上报、处罚、杀进程 |
| `level_editor_web/README.md` | 关卡编辑器（web）：浏览/预览/改刷怪配置，直接导出 mdataN.fls |

---

## 依赖

- 解包：系统 `python3` 即可
- convert / 反编译（uncompyle6）：Python 3.6（脚本会自动找 `python3.6` 或 pyenv 3.6）
- 回编译：仓库自带 `tools/m1logic_python3.6_macos`
- pycdc：`pycdc/build/` 下已有编好的 `pycdc` / `pycdas`
