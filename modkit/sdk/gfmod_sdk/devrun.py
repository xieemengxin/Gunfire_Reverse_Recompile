"""开发机 gfmod run：把源码投到 <游戏目录>/BepInEx/gfmod/exec/，等结果文件，打印输出。
编译不在这里做：开发控制台插件（GFMod.DevConsole）在游戏进程内用 recompiler 库编成字节码再执行（见 docs/dev_console.md）。
投递协议：先写 <名字>.py.tmp 再改名成 <名字>.py（插件只认 .py）；第一行 `#gfmod:single` 表示按交互式单条语句编译（表达式的值回显）。
脚本参数（gfmod run <脚本> -- <参数...>）：先写 exec/args/<名字>.json（字符串列表），再投递 .py；运行时读入后放进命名空间的 ARGS / arg()。
结果在 exec/out/<名字>.txt（每次一个新名字，不覆盖——网络盘对同名文件的内容有缓存），最后一行 `=== gfmod exec done: ok|error ===`。"""
import json
import os
import time

from .errors import BuildError

DONE_PREFIX = "=== gfmod exec done: "
ENV_GAME_DIR = "GFMOD_GAME_DIR"
TIMEOUT_HINT = (
    "超时：没有等到执行结果。可能的原因：\n"
    "  1. 游戏没有运行，或还没进到逻辑层初始化完成（登录之后）；\n"
    "  2. 没有开启开发口：BepInEx 配置 Dev.Console = true，或在 BepInEx/gfmod/ 下放一个空文件 dev_console，然后重启游戏；\n"
    "  3. 没有安装开发控制台插件（gfmod install-devtools）或没有安装任何 mod（逻辑层运行时要先加载）；\n"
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


SINGLE_HEADER = "#gfmod:single\n"


def source_for_code(code):
    """-c 的一行代码：单行按交互式单条语句执行（表达式的值回显，像解释器）；多行当整段脚本。"""
    code = code.rstrip("\n")
    return (SINGLE_HEADER if "\n" not in code else "") + code + "\n"


def new_name(now=None):
    t = time.time() if now is None else now
    return "%s-%03d-%d" % (time.strftime("%Y%m%d-%H%M%S", time.localtime(t)), int(t * 1000) % 1000, os.getpid())


def deliver(game_dir, source, name=None, args=None):
    """投递源码，返回名字。args：脚本参数（字符串列表），在投递 .py 之前写到 exec/args/<名字>.json。"""
    name = name or new_name()
    d = exec_dir(game_dir)
    os.makedirs(d, exist_ok=True)
    if args:
        ad = os.path.join(d, "args")
        os.makedirs(ad, exist_ok=True)
        atmp = os.path.join(ad, name + ".json.tmp")
        with open(atmp, "w", encoding="utf-8", newline="\n") as f:
            json.dump([str(a) for a in args], f, ensure_ascii=False)
        os.replace(atmp, os.path.join(ad, name + ".json"))
    tmp = os.path.join(d, name + ".py.tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(source)
    os.replace(tmp, os.path.join(d, name + ".py"))
    return name


def decode_result(data):
    """结果文件按 UTF-8 解（运行时与开发控制台都写 UTF-8）；解不了时按 GBK 解——旧版运行时用游戏内 Python 的缺省编码（中文 Windows = GBK）写。"""
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        pass
    try:
        return data.decode("gbk")
    except UnicodeDecodeError:
        return data.decode("utf-8", errors="replace")


def wait_result(game_dir, name, timeout=30.0, interval=0.3, sleep=time.sleep, clock=time.time):
    """等 exec/out/<名字>.txt；返回文本或 None（超时）。用目录列表判断存在（比直接 stat 更不受网络盘缓存影响）。"""
    out_dir = os.path.join(exec_dir(game_dir), "out")
    target = name + ".txt"
    end = clock() + timeout
    while True:
        try:
            if target in os.listdir(out_dir):
                with open(os.path.join(out_dir, target), "rb") as f:
                    return decode_result(f.read())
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
        os.remove(os.path.join(exec_dir(game_dir), "args", name + ".json"))
    except OSError:
        pass
    try:
        os.remove(os.path.join(exec_dir(game_dir), name + ".py"))
        return True
    except OSError:
        return False
