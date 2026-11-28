"""调用仓库的 M1Logic 编译器，把 .py 编成游戏专用 .pyc。"""
import os
import subprocess
import sys
from pathlib import Path

from .errors import BuildError

REPO_ROOT = Path(__file__).resolve().parents[3]
TOOLS_DIR = REPO_ROOT / "tools"
PYTHON_HOME = REPO_ROOT / "m1logic_recompiler"


def find_compiler():
    override = os.environ.get("GFMOD_COMPILER")
    if override:
        path = Path(override)
    elif sys.platform == "win32":
        path = TOOLS_DIR / "m1logic_python3.6_win64" / "python.exe"
    else:
        path = TOOLS_DIR / "m1logic_python3.6_macos"
    if not path.is_file():
        raise BuildError("找不到编译器文件: %s（可用环境变量 GFMOD_COMPILER 指定）" % path)
    return path


def compile_file(py_path, pyc_path, dfile):
    compiler = find_compiler()
    if str(TOOLS_DIR) not in sys.path:
        sys.path.insert(0, str(TOOLS_DIR))
    import m1logic_compile_custom_pyc as mc
    # 固定哈希种子：集合/frozenset 常量的存放顺序取决于字符串哈希，不固定则同一份源码每次编出的字节不同。
    old_seed = os.environ.get("PYTHONHASHSEED")
    os.environ["PYTHONHASHSEED"] = "0"
    try:
        proc = mc.compile_jobs([(py_path, pyc_path, dfile)], compiler=compiler,
                               python_home=PYTHON_HOME, capture=True)
    except OSError as e:
        raise BuildError("无法运行编译器 %s: %s" % (compiler, e))
    finally:
        if old_seed is None:
            os.environ.pop("PYTHONHASHSEED", None)
        else:
            os.environ["PYTHONHASHSEED"] = old_seed
    if proc.returncode != 0 or not os.path.isfile(str(pyc_path)):
        raise BuildError("编译失败 %s:\n%s%s" % (py_path, proc.stdout or "", proc.stderr or ""))
