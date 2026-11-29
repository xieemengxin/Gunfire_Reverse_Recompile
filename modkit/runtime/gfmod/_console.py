# 开发控制台（运行时一侧）：只提供"执行"，不预置任何替用户做事的函数。
# 流程：开发控制台插件（GFMod.DevConsole，独立于主加载器）在游戏进程内用 recompiler 把源码编成字节码，
# 再生成一小段"调用本模块 remote_exec(...)"的代码，经游戏自带的送码通道（cl_interface.UpdateLogicScriptByteCode，本来就在客户端可调用白名单里）送进逻辑层执行。
# remote_exec 在跨次保留的命名空间里执行脚本，捕获输出与异常，把结果写到 exec/out/<名字>.txt（插件读这个文件）并返回文本。
# 脚本参数：开发机 gfmod run <脚本> -- <参数...> 先写 exec/args/<名字>.json，remote_exec 读入（并删掉）后放进命名空间的 ARGS，arg(位置或名字, 缺省) 按缺省值的类型转换。
# 开关：exec/enabled 文件存在才执行（由开发控制台插件在开启时写、关闭时删）；没有它 remote_exec 什么都不做。
import base64
import json
import marshal
import os
import re
import sys
import traceback

from . import _log

ENABLED = 'enabled'
OUT = 'out'
ARGS = 'args'           # 开发机 gfmod run <脚本> -- <参数...> 把参数写成 exec/args/<名字>.json（在投递 .py 之前写好）
MAX_OUTPUT = 64 * 1024
DONE_MARK = '=== gfmod exec done: %s ==='

g_Dir = None            # 测试用：直接指定 exec 目录


def exec_dir():
    if g_Dir:
        return g_Dir
    if not _log.g_Path:
        return None
    return os.path.join(os.path.dirname(_log.g_Path), 'exec')


class _Capture(object):
    # 同时充当 sys.stdout / sys.stderr：写进缓冲，超出上限的部分丢掉并记一笔
    def __init__(self):
        self.m_Parts = []
        self.m_Size = 0
        self.m_Cut = False

    def write(self, s):
        if not isinstance(s, str):
            s = str(s)
        if self.m_Size >= MAX_OUTPUT:
            self.m_Cut = True
            return len(s)
        self.m_Parts.append(s)
        self.m_Size += len(s)
        return len(s)

    def flush(self):
        pass

    def isatty(self):
        return False

    def text(self):
        sText = ''.join(self.m_Parts)
        if self.m_Cut or len(sText) > MAX_OUTPUT:
            sText = sText[:MAX_OUTPUT] + '\n... (output truncated at %d characters)\n' % MAX_OUTPUT
        return sText


g_Ns = None             # 跨次保留的命名空间（像 REPL：上一段定义的变量下一段还在）；reset() 清空


def reset():
    """清空控制台的命名空间（只清自己的，不动游戏）。"""
    global g_Ns
    g_Ns = None


g_Args = []            # 本次执行的脚本参数（字符串列表）；每次 remote_exec 都重设，F8 控制台与不带参数的 gfmod run 是空表


def namespace():
    global g_Ns
    if g_Ns is None:
        import gfmod
        g_Ns = {'__name__': '__gfmod_console__', 'gfmod': gfmod, 'sys': sys, 'reset': reset, 'arg': arg}
    g_Ns['ARGS'] = list(g_Args)
    return g_Ns


def _convert(sValue, oDefault):
    if oDefault is None or isinstance(oDefault, str):
        return sValue
    if isinstance(oDefault, bool):
        if sValue.lower() in ('1', 'true', 'yes', 'on'):
            return True
        if sValue.lower() in ('0', 'false', 'no', 'off'):
            return False
        raise ValueError('参数 %r 不是布尔值（1/0、true/false）' % sValue)
    if sValue.lower() == 'none':
        return None
    return type(oDefault)(sValue)


def arg(key, default=None):
    """读脚本参数（gfmod run <脚本> -- 40101 count=3 ...）。key 是整数：第 key 个位置参数（不含 名字=值 形式的）；
    key 是字符串：名字=值 形式的那一个。没给时返回 default；给了就按 default 的类型转换（int / float / bool / str；default 为 None 时原样返回字符串，
    非字符串的 default 时写 none 得到 None）。"""
    lPos = [s for s in g_Args if '=' not in s]
    if isinstance(key, int):
        if key < len(lPos):
            return _convert(lPos[key], default)
        return default
    sPrefix = key + '='
    for s in g_Args:
        if s.startswith(sPrefix):
            return _convert(s[len(sPrefix):], default)
    return default


def _take_args(sDir, sName):
    """读并删掉 exec/args/<名字>.json（开发机投递的参数）；没有就是空表。"""
    sPath = os.path.join(sDir, ARGS, sName + '.json')
    if not os.path.isfile(sPath):
        return []
    with open(sPath, 'r', encoding='utf-8') as f:
        lArgs = json.load(f)
    try:
        os.remove(sPath)
    except OSError:
        pass
    if not isinstance(lArgs, list) or not all(isinstance(s, str) for s in lArgs):
        raise ValueError('exec/args/%s.json 应是字符串列表' % sName)
    return lArgs


def _displayhook(oValue):
    # 与交互解释器一样：表达式的值（不是 None）存进 _ 并回显 repr
    if oValue is None:
        return
    namespace()['_'] = oValue
    print(repr(oValue))


def run_code(oCode, sMode='file'):
    """在命名空间里执行一个 code object。sMode：file（整段脚本）/ single（交互式一条语句，表达式值回显）/ eval（一个表达式，值回显）。
    返回 (是否成功, 输出文本)。输出 = print / stdout / stderr 的内容 + 出错时的 traceback。"""
    oCap = _Capture()
    oOut, oErr, oHook = sys.stdout, sys.stderr, sys.displayhook
    sys.stdout = sys.stderr = oCap
    sys.displayhook = _displayhook
    bOk = True
    try:
        if sMode == 'eval':
            _displayhook(eval(oCode, namespace()))
        else:
            exec(oCode, namespace())
    except BaseException:
        bOk = False
        oCap.write(traceback.format_exc())
    finally:
        sys.stdout, sys.stderr, sys.displayhook = oOut, oErr, oHook
    return bOk, oCap.text()


def _write_result(sDir, sName, bOk, sText):
    sOutDir = os.path.join(sDir, OUT)
    os.makedirs(sOutDir, exist_ok=True)
    sFinal = os.path.join(sOutDir, sName)
    sTmp = sFinal + '.tmp'
    if sText and not sText.endswith('\n'):
        sText += '\n'
    with open(sTmp, 'w', encoding='utf-8') as f:     # 显式 UTF-8：游戏内 Python 的缺省编码是系统区域（中文 Windows = GBK），SDK 按 UTF-8 读
        f.write(sText + DONE_MARK % ('ok' if bOk else 'error') + '\n')
    os.replace(sTmp, sFinal)
    return sFinal


def remote_exec(sPayload, sMode='file', sName='console'):
    """开发控制台插件的入口。sPayload：base64(marshal(code object))；sMode：file / single / eval；sName：结果文件名（只许字母数字 _ -）。
    返回结果文本（含结束标记行）；开关没开（没有 exec/enabled）返回 None 且不执行。"""
    sDir = exec_dir()
    if not sDir or not os.path.isfile(os.path.join(sDir, ENABLED)):
        return None
    if sMode not in ('file', 'single', 'eval') or not re.match(r'^[A-Za-z0-9_-]{1,80}$', sName or ''):
        raise ValueError('remote_exec: bad mode or name: %r %r' % (sMode, sName))
    global g_Args
    try:
        g_Args = _take_args(sDir, sName)
        oCode = marshal.loads(base64.b64decode(sPayload))
        bOk, sText = run_code(oCode, sMode)
    except Exception:
        bOk, sText = False, 'cannot load the payload:\n' + traceback.format_exc()
    g_Args = []
    sPath = _write_result(sDir, sName + '.txt', bOk, sText)
    _log.write('console: %s %s' % (sName, 'ok' if bOk else 'error'))
    with open(sPath, 'r', encoding='utf-8') as f:
        return f.read()
