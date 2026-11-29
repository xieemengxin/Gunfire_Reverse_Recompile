"""开发用脚本执行口的命令行一侧：把脚本编成游戏字节码，投到 <游戏目录>/BepInEx/gfmod/exec/，等结果文件，打印输出。
协议见 modkit/docs/dev_console.md：投递用 <名字>.pyc.tmp 写完再改名成 <名字>.pyc（加载器只认 .pyc）；
结果在 exec/out/<名字>.txt（每次一个新名字，不覆盖——网络盘对同名文件的内容有缓存），最后一行 `=== gfmod exec done: ok|error ===`。"""
import ast
import os
import tempfile
import time

from .compiler import compile_file
from .errors import BuildError

DONE_PREFIX = "=== gfmod exec done: "
ENV_GAME_DIR = "GFMOD_GAME_DIR"
TIMEOUT_HINT = (
    "超时：没有等到执行结果。可能的原因：\n"
    "  1. 游戏没有运行，或还没进到逻辑层初始化完成（登录之后）；\n"
    "  2. 没有开启开发口：BepInEx 配置 Dev.Console = true，或在 BepInEx/gfmod/ 下放一个空文件 dev_console，然后重启游戏；\n"
    "  3. 没有安装任何 mod（开发口随 GFMod 的逻辑层运行时加载）；\n"
    "  4. 游戏目录不对（当前：%s）。")


def exec_dir(game_dir):
    return os.path.join(game_dir, "BepInEx", "gfmod", "exec")


def resolve_game_dir(arg):
    game_dir = arg or os.environ.get(ENV_GAME_DIR)
    if not game_dir:
        raise BuildError("需要游戏目录：--game <游戏目录>，或设环境变量 %s" % ENV_GAME_DIR)
    if not os.path.isdir(os.path.join(game_dir, "BepInEx")):
        raise BuildError("找不到 %s（游戏目录里没有 BepInEx）" % os.path.join(game_dir, "BepInEx"))
    return game_dir


def source_for_code(code):
    """-c 的一行代码：能当表达式的话，把值打印出来（像交互解释器）；否则原样执行。"""
    try:
        ast.parse(code, mode="eval")
    except SyntaxError:
        return code if code.endswith("\n") else code + "\n"
    return "_ = (%s\n)\nif _ is not None:\n    print(repr(_))\n" % code


def new_name(now=None):
    t = time.time() if now is None else now
    return "%s-%03d-%d" % (time.strftime("%Y%m%d-%H%M%S", time.localtime(t)), int(t * 1000) % 1000, os.getpid())


def deliver(game_dir, source, dfile="cmdline.py", name=None):
    """编译并投递，返回名字。"""
    name = name or new_name()
    d = exec_dir(game_dir)
    os.makedirs(d, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="gfmod_run_") as td:
        py = os.path.join(td, "script.py")
        pyc = os.path.join(td, "script.pyc")
        with open(py, "w", encoding="utf-8") as f:
            f.write(source)
        compile_file(py, pyc, dfile)
        with open(pyc, "rb") as f:
            data = f.read()
    tmp = os.path.join(d, name + ".pyc.tmp")
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, os.path.join(d, name + ".pyc"))
    return name


def wait_result(game_dir, name, timeout=30.0, interval=0.3, sleep=time.sleep, clock=time.time):
    """等 exec/out/<名字>.txt；返回文本或 None（超时）。用目录列表判断存在（比直接 stat 更不受网络盘缓存影响）。"""
    out_dir = os.path.join(exec_dir(game_dir), "out")
    target = name + ".txt"
    end = clock() + timeout
    while True:
        try:
            if target in os.listdir(out_dir):
                with open(os.path.join(out_dir, target), encoding="utf-8", errors="replace") as f:
                    return f.read()
        except OSError:
            pass
        if clock() >= end:
            return None
        sleep(interval)


def split_result(text):
    """-> (输出, 是否成功)。没有结束标记当失败。"""
    lines = text.rstrip("\n").split("\n")
    if lines and lines[-1].startswith(DONE_PREFIX):
        return "\n".join(lines[:-1]), "ok" in lines[-1]
    return text, False


def withdraw(game_dir, name):
    """超时后撤回还没被取走的投递，免得游戏以后启动时意外执行。返回是否撤回。"""
    try:
        os.remove(os.path.join(exec_dir(game_dir), name + ".pyc"))
        return True
    except OSError:
        return False
