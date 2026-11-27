# Gunfire Tools 使用说明

这套工具的典型流程是两步：

1. 用 `fls_unpacker_improved.py` 把 `data*.fls` 解包出来
2. 用 `gunfire_pyc_convert.py` + `opcode_map.json` 把乱序 opcode 的 `.pyc` 还原成标准 `.pyc`

## 1. 解包 FLS

单文件解包：

```bash
python3 tools/fls_unpacker_improved.py fls/data1.fls -o extracted/data1
```

批量解包：

```bash
python3 tools/fls_unpacker_improved.py fls/*.fls -o extracted
```

只做小样本验证：

```bash
python3 tools/fls_unpacker_improved.py fls/data1.fls -o extracted/data1 --limit 100
```

如果 TOC 里的名字看起来像真实路径，可以加：

```bash
python3 tools/fls_unpacker_improved.py fls/data1.fls -o extracted/data1 --use-toc-name
```

说明：

- `-o/--output` 在单文件模式下就是输出目录
- 多文件模式下会自动生成 `extracted_<文件名>` 子目录
- `--limit` 适合先抽样验证格式
- `--progress-every` 可以调节进度打印频率

## 1.5 包内 entry 名（fls_entry_name.py）

`data0~data3` 里 entry 名不是路径，是 `"%llx%llx" % (H(prefix_key), H(path_key))`。
算法逆向自 m1logic4.dll 改过的 `zipimport.c`，细节见 `docs/fls_entry_name.md`。

```bash
python3 tools/fls_entry_name.py selftest                     # 自检
python3 tools/fls_entry_name.py name cl_formula.pyc          # 算 entry 名
python3 tools/fls_entry_name.py list fls/data1.fls --limit 5 # 看中央目录
python3 tools/fls_entry_name.py verify fls/data3.fls --names n3.txt --strip 1
```

注意：这套算法和 FLS0/`mdataN` 用的 `namehash_pure.py` 完全不同（后者会转大写、
只返回 32 位），别混用。

## 2. 还原 pyc opcode

批量还原并按 `co_filename` 组织目录：

```bash
python3.6 tools/gunfire_pyc_convert.py convert-dir \
  --in-dir extracted/extracted_data1 \
  --out-dir converted/converted_data1 \
  --map-json tools/opcode_map.json \
  --real-names
```

先看输出路径映射，不真正转换：

```bash
python3.6 tools/gunfire_pyc_convert.py convert-dir \
  --in-dir extracted/extracted_data1 \
  --out-dir converted/converted_data1 \
  --map-json tools/opcode_map.json \
  --real-names \
  --list-only
```

查看每个 pyc 对应的 `co_filename`：

```bash
python3 tools/gunfire_pyc_convert.py list-names --in-dir extracted/extracted_data1
```

说明：

- `opcode_map.json` 是 custom opcode 到标准 opcode 的映射表
- `--real-names` 会优先用 `co_filename` 还原目录结构
- `--limit` 适合先转换少量文件验证结果
- `--jobs` 可以开启并行
- `convert-file` / `convert-dir` 建议直接用 `python3.6` 运行
- 如果你的 `python3.6` 是 `pyenv` shim，也可以用 `PYENV_VERSION=3.6.15 pyenv exec python ...`

## 依赖说明

- 解包脚本用系统 `python3` 即可
- 还原脚本建议使用 Python 3.6；自动化脚本会尽量帮你选择到 3.6 环境

## 3. 自动化脚本

自动解包 `fls/` 下所有 `.fls`：

```bash
bash scripts/unpack_all_fls.sh
```

自动把 `extracted/` 下所有解包目录还原到 `converted/`：

```bash
bash scripts/restore_all_pyc.sh
```

说明：

- `restore_all_pyc.sh` 会优先自动使用 `python3.6`，如果你是 `pyenv` 环境也会自动尝试 3.6
- 如果你想手动指定解释器，可以传环境变量 `PYTHON_BIN=python3.6`
- 这两个脚本都支持传参覆盖默认目录，直接执行 `--help` 可以看到说明

## 3.2 批量反编译（pycdc_decompile_dir.py）

把一棵 `converted_*` 树整个喂给 pycdc，多进程跑，按包结构落 `.py`，并汇总失败/告警：

```bash
python3 tools/pycdc_decompile_dir.py \
  --in-dir converted/converted_data3 --out-dir decompiled_data3_full

# 可选：--jobs N（默认 CPU 数）--timeout 秒 --pycdc <路径> --progress-every N
```

结尾会打印 `{'ok': N, 'warn': N, 'exit-11': N}` 这样的分类计数，
`warn` 是 pycdc 往 stderr 吐了东西，`exit-<n>` 是 pycdc 自己崩了（输出会是空文件）。
文件头的 `# Path:` / `# RelativePath:` 由 pycdc 自己输出，本脚本不重复加。

三个包的当前基线见 `WORKFLOW.md` 第 3 步。

## 3.5 反编译质量回归（pycdc_roundtrip_check.py）

改完 `pycdc` 之后跑这个，确认「反编译出来的源码编回去还是同一份逻辑」：

```bash
cmake --build pycdc/build -j8
python3.6 tools/pycdc_samples/run.py          # 几秒：各类已修 bug 的最小复现，先跑这个
python3 tools/pycdc_roundtrip_check.py --in-dir converted/converted_data1   # 约 3 分钟
```

`pycdc_roundtrip_check.py` 走完 `pyc → pycdc → py → 回编译 → convert`，然后对**每个文件**跑
`pyc_semantic_diff.py`（两边强制优化到底、跳转换成最终落点、删掉不可达指令后比指令流），
输出 `decompile warnings / recompile failures / semantic diff`，三个都应为 0。只比语义和
控制流，不比行号、常量表布局和编码。基线见 `WORKFLOW.md` 第 3.5 节，已修 bug 见
`docs/pycdc_fixes.md`。

常用选项：`--work <dir> --keep` 保留中间产物、`--report <json>` 导出完整报告（`semantic`
字段列出不一致的文件和函数）、`--top N` 控制最多列出多少个不一致的文件。

单文件语义比对：`python3.6 tools/pyc_semantic_diff.py 原始.pyc 重编.pyc`，退出码 0 = 一致。

`tools/pycdc_samples/`：每个 `.py` 是一类曾经还原错的结构，`run.py` 对每个做「标准 3.6 编译 →
pycdc → 再编译 → 语义比对」。语义一致但 `co_firstlineno`/`co_lnotab` 不同的标 `LINES`
（不算失败）。修 pycdc 的新 bug 时先把最小复现放进来。

回编译时用 `m1logic_compile_custom_pyc.py --dfile-from-header`：pycdc 在头部注释写了
`# CoFilename: ..\clientlogic\xxx.py`（原始 `co_filename`），用它作 dfile，报错栈里的文件名才和原版一样；
`pycdc_roundtrip_check.py` 和 `m1logic_repack_v1.py` 已经默认这么做。

## 4. macOS 编译源码到魔改 pyc

仓库里已经放了一份本地编出来的 macOS 解释器：

- `tools/m1logic_python3.6_macos`

单文件编译：

```bash
python3 tools/m1logic_compile_custom_pyc.py \
  --src tmp/m1compiler_sample/sample.py \
  --out tmp/m1compiler_sample/sample.pyc
```

目录树批量编译：

```bash
python3 tools/m1logic_compile_custom_pyc.py \
  --src your_source_tree \
  --out your_custom_pyc_tree
```

说明：

- 这个脚本会自动设置 `PYTHONHOME`、`PYTHONPATH` 和 `M1LOGIC_CUSTOM_MARSHAL=1`
- 默认 `co_filename` 前缀是 `./`；如果你想保留绝对路径，可以加 `--use-abs-dfile`
- `--optimize` 支持 `-1/0/1/2`
- `--keep-going` 可以在批量编译时跳过失败文件，最后统一汇总

## 5. 版本1回包：按原路径回编译 pyc

> legacy FLS（data1~data3）现在支持 `--allow-add` 新增条目：工具会从已有条目反推每个目录
> 用的是哪套 entry 名约定（data1 实测 25533 条零误差），再给新文件套用同目录的约定。
> 算法见 `docs/fls_entry_name.md`，速查见 `docs/modding_guide.md`。

如果你的反编译源码头部已经有：

```text
# Path: /abs/path/to/original.pyc
# RelativePath: clientlogic/xxx.pyc
```

可以直接按头部回写到原始 pyc 路径：

```bash
python3 tools/m1logic_repack_v1.py \
  --src decompiled_data1_full/clientlogic/cl_formula.py \
  --use-header-paths
```

如果你的源码树还没有 `# Path:` 头，也可以按目录相对路径回编译到一个新的 pyc 树：

```bash
python3 tools/m1logic_repack_v1.py \
  --src decompiled_data1_full \
  --source-root decompiled_data1_full \
  --out-root repacked_data1_pyc \
  --manifest-out repacked_data1_manifest.json
```

说明：

- 单文件模式下，脚本会优先读取 `# RelativePath:` / `# Path:` 决定输出位置
- 如果头部不存在，就回退到 `--source-root` 下的相对路径
- `--manifest-out` 会输出一份 `src -> out -> relative_pyc` 的 JSON 映射，方便后续做真正的 fls 打包

## 6. 版本1一键回包到 legacy FLS

如果你已经改好了反编译源码，可以直接把改动重新编译成魔改 pyc，并替换回原始 `data*.fls` 里的对应 entry：

```bash
python3 tools/fls_repack_v1.py \
  --fls fls/data1.fls \
  --src decompiled_data1_full/clientlogic/cl_formula.py \
  --source-root decompiled_data1_full \
  --out-fls out/data1_formula_repacked.fls
```

`--src` 给的每个文件都编译，编出来与包里原件不同的就整个文件替换；没给的条目原封不动
（什么都没换时输出与原包逐字节相同）。改了哪个文件就传哪个文件，也可以传一个目录。

说明：

- 当前版本只支持传统 legacy FLS，不支持 `FLS0`
- 脚本会先用本地 `m1logic_python3.6_macos` 把源码编译回魔改 pyc
- 然后按 `RelativePath` / `source-root` 相对路径匹配原 FLS entry
- 最后重建 central directory，并同步更新每个替换文件的明文 `CRC32`、压缩大小、解压大小和本地偏移

## 7. 关卡配置（data0 + mdataN）

```bash
python3 tools/fls_unpacker_improved.py fls/data0.fls -o extracted/extracted_data0
python3 tools/unpack_levelconf.py             # -> extracted/levelconf/<mapid>/<name>.json
python3 tools/unpack_levelconf.py --verify    # 只看命中率
```

包内 entry 名 = `name_hash("<mapinfo|levelinfo|line名>.txt")`，非 json 资源 =
`name_hash("<mapid>.<后缀>")`。完整链路见 `tools/unpack_levelconf.py` 文件头。
`tools/levelconf_extra_lines.txt` 是 levelconf 没引用、靠 hash 反推回来的孤儿 line 名。

## 8. FLS0 回包（fls0_repack.py）

改完 `extracted/levelconf/<mapid>/*.json` 之后塞回 mdataN：

```bash
python3 tools/fls0_repack.py list fls/mdata1.fls

# 通用解包/回包（不需要知道资源名，按 hash 命名，往返逐字节一致）
python3 tools/fls0_repack.py dump fls/mdata1.fls --out work/mdata1
python3 tools/fls0_repack.py pack fls/mdata1.fls --src work/mdata1 --out out/mdata1.fls

# 按真实名字回包（配合 unpack_levelconf.py 的产物）
python3 tools/fls0_repack.py pack fls/mdata1.fls --src extracted/levelconf/1010101 --out out/mdata1.fls
python3 tools/fls0_repack.py pack fls/mdata1.fls --set 1_0203001.txt=my.json --out out/mdata1.fls

python3 tools/fls0_repack.py verify fls/data0.fls fls/mdata*.fls   # 原样重打包逐字节自检
```

会自动按扩展名决定加不加 XOR（`.json`/`.txt` 加，navmesh/pxsc/hidepos 这类二进制不加），
TOC 重新按 hash 升序并重算加密字段。`--allow-new` 允许新增原包没有的资源。

---

## 9. 内嵌模块（dump_frozen_modules.py / runtime_probe/gfprobe.py）

C 实现的模块没有字节码，frozen 模块有。完整说明见 `docs/embedded_modules.md`。

```bash
# 从 DLL 里抠 frozen 模块的字节码（自动定位 _PyImport_FrozenModules 表）
python3 tools/dump_frozen_modules.py reverse_bin/m1logic4_dump.dll -o out/frozen

# 产物是补好 3.6 头的 pyc，直接进流水线
python3.6 tools/gunfire_pyc_convert.py convert-dir \
  --in-dir out/frozen --out-dir converted/frozen --map-json tools/opcode_map.json
python3 tools/pycdc_decompile_dir.py --in-dir converted/frozen --out-dir decompiled/frozen
```

`tools/runtime_probe/gfprobe.py` 是塞进游戏进程里跑的探针，转储 frozen 字节码、
C 模块 API 存根、以及已加载 Python 模块里每个函数的 `__code__`。注入方式见文档。

---

## 10. Duoyi 配置表解码（dy_config_decode.py）

`Res/Configs/EncryptedJson/` 下的表名字叫 Encrypted，实际只是 **gzip**，无密钥。

```bash
# 已导出的 TextAsset 原始字节
python3 tools/dy_config_decode.py decode scanruledata.bytes -o scanruledata.json

# 直接在 assets/bundle 二进制里扫 gzip 块（整包 LZ4/LZMA 压缩时无效）
python3 tools/dy_config_decode.py scan "<游戏目录>/Gunfire Reborn_Data" -o out/dyconfig
```

反外挂扫描规则表 `scanruledata` 就在这里，格式与用途见 `docs/anticheat.md`。
