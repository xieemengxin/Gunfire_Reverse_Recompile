"""gfmod install-devtools：把 Windows 版编译器（及其运行所需的 Lib）复制到游戏目录的 BepInEx/gfmod/tools/，
让游戏机上的开发口能在本地把 .py 源码编成游戏字节码（exec/ 里拖放 .py、游戏内 F8 输入框）。
布局：tools/python.exe、python36.dll、vcruntime140.dll、compile_one.py、home/Lib/（= m1logic_recompiler/Lib，去掉用不上的大目录）。"""
import os
import shutil

from .compiler import PYTHON_HOME, TOOLS_DIR
from .errors import BuildError

# 单个文件的编译：argv = 源文件 输出 pyc dfile。源码第一行是 #gfmod:expr 时，其余部分是一行表达式就包成"打印它的值"（像交互解释器），否则当语句。
# 出错（语法错误等）把 PyCompileError 的文字原样打到 stdout，退出码 2。
COMPILE_ONE = '''import os
import py_compile
import sys

_src, _out, _dfile = sys.argv[1], sys.argv[2], sys.argv[3]
with open(_src, encoding="utf-8") as _f:
    _text = _f.read()
_tmp = None
if _text.startswith("#gfmod:expr\\n"):
    _body = _text[len("#gfmod:expr\\n"):].strip()
    try:
        compile(_body, _dfile, "eval")
        _text = "_ = (%s\\n)\\nif _ is not None:\\n    print(repr(_))\\n" % _body
    except SyntaxError:
        _text = _body + "\\n"
    _tmp = _out + ".src.py"
    with open(_tmp, "w", encoding="utf-8") as _f:
        _f.write(_text)
    _src = _tmp
try:
    py_compile.compile(_src, cfile=_out, dfile=_dfile, doraise=True)
except py_compile.PyCompileError as _e:
    sys.stdout.write(_e.msg + "\\n")
    sys.exit(2)
finally:
    if _tmp and os.path.isfile(_tmp):
        os.remove(_tmp)
'''

SKIP_DIRS = {"__pycache__", "test", "tests", "idlelib", "tkinter", "lib2to3", "ensurepip", "turtledemo", "distutils", "site-packages"}
WIN_FILES = ("python.exe", "python36.dll", "vcruntime140.dll")


def tools_dest(game_dir):
    return os.path.join(game_dir, "BepInEx", "gfmod", "tools")


def install_devtools(game_dir, win_dir=None, home=None):
    win_dir = str(win_dir or TOOLS_DIR / "m1logic_python3.6_win64")
    home = str(home or PYTHON_HOME)
    if not os.path.isdir(os.path.join(game_dir, "BepInEx")):
        raise BuildError("找不到 %s（游戏目录里没有 BepInEx）" % os.path.join(game_dir, "BepInEx"))
    for name in WIN_FILES:
        if not os.path.isfile(os.path.join(win_dir, name)):
            raise BuildError("缺少 Windows 版编译器文件 %s（见 tools/m1logic_python3.6_win64/README.md）" % os.path.join(win_dir, name))
    lib = os.path.join(home, "Lib")
    if not os.path.isdir(lib):
        raise BuildError("缺少 %s" % lib)
    dest = tools_dest(game_dir)
    if os.path.isdir(dest):
        shutil.rmtree(dest)
    os.makedirs(dest)
    for name in WIN_FILES:
        shutil.copy2(os.path.join(win_dir, name), os.path.join(dest, name))
    with open(os.path.join(dest, "compile_one.py"), "w", encoding="utf-8", newline="\n") as f:
        f.write(COMPILE_ONE)
    shutil.copytree(lib, os.path.join(dest, "home", "Lib"),
                    ignore=lambda d, names: [n for n in names if n in SKIP_DIRS or n.endswith(".pyc")])
    return dest
