# 开发控制台（运行时一侧）：只提供"执行"，不预置任何替用户做事的函数。
# 流程：开发控制台插件（GFMod.DevConsole，独立于主加载器）在游戏进程内用 recompiler 把源码编成字节码，
# 再生成一小段"调用本模块 remote_exec(...)"的代码，经游戏自带的送码通道（cl_interface.UpdateLogicScriptByteCode，本来就在客户端可调用白名单里）送进逻辑层执行。
# remote_exec 在跨次保留的命名空间里执行脚本，捕获输出与异常，把结果写到 exec/out/<名字>.txt（插件读这个文件）并返回文本。
# 开关：exec/enabled 文件存在才执行（由开发控制台插件在开启时写、关闭时删）；没有它 remote_exec 什么都不做。
import base64
import marshal
import os
import re
import sys
import traceback

from . import _log

ENABLED = 'enabled'
OUT = 'out'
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


def namespace():
    global g_Ns
    if g_Ns is None:
        import gfmod
        g_Ns = {'__name__': '__gfmod_console__', 'gfmod': gfmod, 'sys': sys, 'reset': reset}
    return g_Ns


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
    try:
        oCode = marshal.loads(base64.b64decode(sPayload))
        bOk, sText = run_code(oCode, sMode)
    except Exception:
        bOk, sText = False, 'cannot load the payload:\n' + traceback.format_exc()
    sPath = _write_result(sDir, sName + '.txt', bOk, sText)
    _log.write('console: %s %s' % (sName, 'ok' if bOk else 'error'))
    with open(sPath, 'r', encoding='utf-8') as f:
        return f.read()
