# -*- coding: utf-8 -*-
"""游戏进程内的模块转储探针（Python 3.6，塞进 data1.fls 后在游戏里 import 即可）。

回答的问题是"运行时能不能拿到内嵌模块的字节码"：

  * frozen 模块（_frozen_importlib 等）—— 能。`_imp.get_frozen_object(name)`
    直接返回 code object，marshal 出来就是字节码。
  * builtin / C 扩展模块（C_logic、C_frscene、zipimport、marshal …）—— 不能。
    它们是原生代码，PyCFunction 没有 __code__。这里退而求其次，把 API 表面
    （成员名、类型、docstring、__text_signature__）导成 .pyi 存根。
  * 已加载的 Python 模块 —— 模块级 code object 执行完就没了，但每个函数
    对象的 __code__ 还在，逐个 marshal 出来即可。

用法（三选一）：

    import gfprobe; gfprobe.dump()                 # 落到默认目录
    import gfprobe; gfprobe.dump(r"D:\\gfdump")     # 指定目录
    # 或设环境变量 GF_PROBE_DIR，import 时自动跑一次

产物直接进现有流水线：

    python3.6 tools/gunfire_pyc_convert.py convert-dir --in-dir <dump>/frozen \
        --out-dir converted/frozen --map-json tools/opcode_map.json
    python3 tools/pycdc_decompile_dir.py --in-dir converted/frozen --out-dir decompiled/frozen
"""
import marshal
import os
import sys

PYC_MAGIC_36 = b"\x33\x0d\x0d\x0a"

# frozen 表不对 Python 暴露，只能拿候选名去问 _imp.is_frozen。
# 这几个是 CPython 自带的全部；游戏若自己塞了别的，会被 sys.modules 那一轮兜住。
_FROZEN_CANDIDATES = (
    "_frozen_importlib", "_frozen_importlib_external",
    "__hello__", "__phello__", "__phello__.spam",
)


def _write(path, data):
    d = os.path.dirname(path)
    if d and not os.path.isdir(d):
        os.makedirs(d)
    mode = "wb" if isinstance(data, bytes) else "w"
    with open(path, mode) as fh:
        fh.write(data)


def _write_pyc(path, code):
    _write(path, PYC_MAGIC_36 + b"\0" * 8 + marshal.dumps(code))


def _describe(obj):
    try:
        sig = getattr(obj, "__text_signature__", None)
    except Exception:
        sig = None
    try:
        doc = (obj.__doc__ or "").strip().splitlines()
        doc = doc[0] if doc else ""
    except Exception:
        doc = ""
    return sig, doc


def _stub_for(mod):
    """给一个 C 模块生成 .pyi 风格的存根。"""
    lines = ["# 自动生成：%s（C 实现，无字节码，只有 API 表面）" % mod.__name__, ""]
    doc = getattr(mod, "__doc__", None)
    if doc:
        lines.append('"""%s"""' % doc.replace('"""', "'''"))
        lines.append("")
    for name in sorted(dir(mod)):
        if name.startswith("__") and name.endswith("__"):
            continue
        try:
            obj = getattr(mod, name)
        except Exception as exc:
            lines.append("# %s: 取值失败 %r" % (name, exc))
            continue
        kind = type(obj).__name__
        sig, doc = _describe(obj)
        if callable(obj):
            lines.append("def %s%s: ...%s" % (name, sig or "(*args, **kwargs)",
                                              ("  # " + doc) if doc else ""))
        elif isinstance(obj, (int, float, str, bytes, bool, type(None))):
            lines.append("%s = %r" % (name, obj))
        else:
            lines.append("%s = ...  # %s%s" % (name, kind, ("  " + doc) if doc else ""))
    lines.append("")
    return "\n".join(lines)


def _dump_module_functions(mod, out_dir, seen):
    """已加载的 Python 模块：逐个函数把 __code__ marshal 出来。"""
    n = 0
    for name in dir(mod):
        try:
            obj = getattr(mod, name)
        except Exception:
            continue
        code = getattr(obj, "__code__", None)
        if code is None:
            inner = getattr(obj, "__func__", None)          # 绑定方法
            code = getattr(inner, "__code__", None) if inner else None
        if code is None or id(code) in seen:
            continue
        seen.add(id(code))
        try:
            _write_pyc(os.path.join(out_dir, "%s.%s.pyc" % (mod.__name__, name)), code)
            n += 1
        except Exception:
            pass
    return n


def dump(out_dir=None):
    import _imp

    out_dir = out_dir or os.environ.get("GF_PROBE_DIR") or os.path.join(
        os.path.expanduser("~"), "gfprobe_dump")
    report = []
    add = report.append

    add("sys.version   = %s" % sys.version.replace("\n", " "))
    add("sys.executable= %r" % getattr(sys, "executable", None))
    add("sys.prefix    = %r" % getattr(sys, "prefix", None))
    add("sys.flags     = %r" % (sys.flags,))
    add("")
    add("--- sys.path (%d) ---" % len(sys.path))
    for p in sys.path:
        add("  %s" % p)

    add("")
    add("--- sys.builtin_module_names (%d，全是 C 实现，无字节码) ---"
        % len(sys.builtin_module_names))
    for n in sys.builtin_module_names:
        add("  %s" % n)

    # 1) frozen：真的有字节码
    add("")
    add("--- frozen 模块（有字节码，已导出到 frozen/） ---")
    frozen_names = set(_FROZEN_CANDIDATES)
    frozen_names.update(sys.modules.keys())
    got = 0
    for name in sorted(frozen_names):
        try:
            if not _imp.is_frozen(name):
                continue
            code = _imp.get_frozen_object(name)
        except Exception as exc:
            continue
        try:
            _write_pyc(os.path.join(out_dir, "frozen", name + ".pyc"), code)
            got += 1
            add("  %-30s package=%-5s consts=%d" % (
                name, bool(_imp.is_frozen_package(name)), len(code.co_consts)))
        except Exception as exc:
            add("  %-30s 导出失败 %r" % (name, exc))
    add("  合计 %d 个" % got)

    # 2) builtin / C 扩展：只有 API 表面
    add("")
    add("--- C 实现的模块（无字节码，存根导出到 stubs/） ---")
    stubs = 0
    for name, mod in sorted(sys.modules.items()):
        if mod is None:
            continue
        loader = type(getattr(mod, "__loader__", None)).__name__
        has_file = hasattr(mod, "__file__")
        is_builtin = name in sys.builtin_module_names
        try:
            is_frozen = _imp.is_frozen(name)
        except Exception:
            is_frozen = False
        if is_frozen:
            continue
        if is_builtin or not has_file:
            try:
                _write(os.path.join(out_dir, "stubs", name + ".py"), _stub_for(mod))
                stubs += 1
                add("  %-24s builtin=%-5s loader=%s" % (name, is_builtin, loader))
            except Exception as exc:
                add("  %-24s 存根失败 %r" % (name, exc))
    add("  合计 %d 个" % stubs)

    # 3) 已加载的 Python 模块：逐函数 code object
    add("")
    add("--- 已加载 Python 模块的函数字节码（codes/） ---")
    seen = set()
    total = 0
    for name, mod in sorted(sys.modules.items()):
        if mod is None or name in sys.builtin_module_names:
            continue
        if not hasattr(mod, "__file__"):
            continue
        try:
            n = _dump_module_functions(mod, os.path.join(out_dir, "codes"), seen)
        except Exception:
            n = 0
        total += n
    add("  %d 个 code object" % total)

    add("")
    add("--- sys.modules 全量清单 ---")
    for name, mod in sorted(sys.modules.items()):
        add("  %-40s %r" % (name, getattr(mod, "__file__", None)))

    _write(os.path.join(out_dir, "report.txt"), "\n".join(report))
    print("[gfprobe] 转储完成 -> %s" % out_dir)
    return out_dir


if os.environ.get("GF_PROBE_DIR"):
    try:
        dump()
    except Exception as _exc:      # 绝不能因为探针把游戏搞崩
        print("[gfprobe] 失败: %r" % (_exc,))
