"""gfmod install-devtools：安装开发控制台插件（GFMod.DevConsole）到游戏目录的 BepInEx/plugins/GFMod.DevConsole/。
插件目录里除了 dll，还带 recompiler 的库形态 python36.dll（+ vcruntime140.dll）和最小标准库 pylib/（128 KB，清单见 PYLIB_FILES；
用 hosttest 实测得出，缺任何一个 Python 初始化都会直接中止整个进程）。构建见 modkit/devconsole/build.sh。"""
import argparse
import os
import shutil
import sys

from .compiler import PYTHON_HOME, TOOLS_DIR
from .errors import BuildError

REPO_MODKIT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
DEFAULT_PLUGIN_DIR = os.path.join(REPO_MODKIT, "devconsole", "out", "plugins", "GFMod.DevConsole")
WIN_FILES = ("python36.dll", "vcruntime140.dll")
# 最小标准库：Py_InitializeEx（不含 site）实测需要的模块（encodings 的 ascii / latin_1 是 stdio 与文件系统编码初始化要的）。
PYLIB_FILES = ("_weakrefset.py", "abc.py", "codecs.py", "io.py",
               "encodings/__init__.py", "encodings/aliases.py", "encodings/ascii.py", "encodings/latin_1.py", "encodings/utf_8.py")
PLUGIN_DLL = "GFMod.DevConsole.dll"


def stage(dest, win_dir=None, home=None):
    """把 python36.dll、vcruntime140.dll 和最小标准库 pylib/ 放进 dest（构建插件目录时用）。"""
    win_dir = str(win_dir or TOOLS_DIR / "m1logic_python3.6_win64")
    home = str(home or PYTHON_HOME)
    for name in WIN_FILES:
        src = os.path.join(win_dir, name)
        if not os.path.isfile(src):
            raise BuildError("缺少 Windows 版 recompiler 文件 %s（见 tools/m1logic_python3.6_win64/README.md）" % src)
    for rel in PYLIB_FILES:
        if not os.path.isfile(os.path.join(home, "Lib", rel)):
            raise BuildError("缺少标准库文件 %s" % os.path.join(home, "Lib", rel))
    os.makedirs(dest, exist_ok=True)
    for name in WIN_FILES:
        shutil.copy2(os.path.join(win_dir, name), os.path.join(dest, name))
    shutil.rmtree(os.path.join(dest, "pylib"), ignore_errors=True)
    for rel in PYLIB_FILES:
        out = os.path.join(dest, "pylib", rel)
        os.makedirs(os.path.dirname(out), exist_ok=True)
        shutil.copy2(os.path.join(home, "Lib", rel), out)


def install_devtools(game_dir, plugin_dir=None):
    plugin_dir = str(plugin_dir or DEFAULT_PLUGIN_DIR)
    if not os.path.isdir(os.path.join(game_dir, "BepInEx")):
        raise BuildError("找不到 %s（游戏目录里没有 BepInEx）" % os.path.join(game_dir, "BepInEx"))
    if not os.path.isfile(os.path.join(plugin_dir, PLUGIN_DLL)):
        raise BuildError("还没有构建开发控制台插件：%s 不存在（先运行 modkit/devconsole/build.sh）" % os.path.join(plugin_dir, PLUGIN_DLL))
    for name in WIN_FILES + ("pylib",):
        if not os.path.exists(os.path.join(plugin_dir, name)):
            raise BuildError("插件目录不完整，缺 %s（重新运行 modkit/devconsole/build.sh）" % os.path.join(plugin_dir, name))
    dest = os.path.join(game_dir, "BepInEx", "plugins", "GFMod.DevConsole")
    if os.path.isdir(dest):
        shutil.rmtree(dest)
    shutil.copytree(plugin_dir, dest)
    return dest


def main(argv=None):
    p = argparse.ArgumentParser(prog="python3 -m gfmod_sdk.devtools")
    p.add_argument("--stage", required=True, help="把 python36.dll / vcruntime140.dll / pylib 放进这个目录（devconsole/build.sh 用）")
    args = p.parse_args(argv)
    try:
        stage(args.stage)
    except BuildError as e:
        print(e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
