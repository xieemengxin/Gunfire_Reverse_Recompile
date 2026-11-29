# 开发用脚本执行口（运行时一侧）：只提供"执行"，不预置任何替用户做事的函数。
# 流程：命令行 `gfmod run` 把编好的字节码文件（.pyc，游戏格式）投到 <游戏目录>/BepInEx/gfmod/exec/；加载器发现 exec/ 里有待执行文件时，
# 经游戏自带的送码通道送进一段固定的小引导（runtime/exec_poll.py），它调 poll()：逐个执行 exec/*.pyc，
# 输出 + 异常 traceback 写到 exec/out/<同名>.txt，文件移到 exec/done/。
# 这样脚本多大都一样处理（走磁盘，不受送码通道大小限制），也不依赖游戏有没有 compile。
# 开关：exec/enabled 文件存在才执行（由加载器在开启 Dev.Console / dev_console 标记时写，关闭时删）；不存在时 poll 什么都不做。
import os
import sys
import traceback

from . import _finder
from . import _log

ENABLED = 'enabled'
OUT = 'out'
DONE = 'done'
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


def run_code(oCode, sName='script'):
    """执行一个 code object。返回 (是否成功, 输出文本)。输出 = print / stdout / stderr 的内容 + 出错时的 traceback。"""
    oCap = _Capture()
    oOut, oErr = sys.stdout, sys.stderr
    sys.stdout = sys.stderr = oCap
    bOk = True
    try:
        exec(oCode, namespace())
    except BaseException:
        bOk = False
        oCap.write(traceback.format_exc())
    finally:
        sys.stdout, sys.stderr = oOut, oErr
    return bOk, oCap.text()


def _write_result(sDir, sName, bOk, sText):
    sOutDir = os.path.join(sDir, OUT)
    os.makedirs(sOutDir, exist_ok=True)
    sBase = sName[:-4] if sName.endswith('.pyc') else sName
    sFinal = os.path.join(sOutDir, sBase + '.txt')
    sTmp = sFinal + '.tmp'
    if sText and not sText.endswith('\n'):
        sText += '\n'
    with open(sTmp, 'w') as f:
        f.write(sText + DONE_MARK % ('ok' if bOk else 'error') + '\n')
    os.replace(sTmp, sFinal)
    return sFinal


def _move_done(sDir, sName):
    sDoneDir = os.path.join(sDir, DONE)
    os.makedirs(sDoneDir, exist_ok=True)
    os.replace(os.path.join(sDir, sName), os.path.join(sDoneDir, sName))


def run_file(sDir, sName):
    """执行 exec/<sName>，写结果、把文件移到 done/。返回是否成功。"""
    sPath = os.path.join(sDir, sName)
    try:
        oCode = _finder.load_code(sPath)
    except Exception:
        bOk, sText = False, 'cannot load %s as a game pyc:\n%s' % (sName, traceback.format_exc())
    else:
        bOk, sText = run_code(oCode, sName)
    try:
        _write_result(sDir, sName, bOk, sText)
    finally:
        try:
            _move_done(sDir, sName)
        except Exception:
            _log.write('console: cannot move %s to done/: %s' % (sName, traceback.format_exc()))
    _log.write('console: %s %s' % (sName, 'ok' if bOk else 'error'))
    return bOk


def pending(sDir):
    try:
        lNames = os.listdir(sDir)
    except OSError:
        return []
    return sorted(s for s in lNames if s.endswith('.pyc') and os.path.isfile(os.path.join(sDir, s)))


def poll():
    """执行 exec/ 里所有待执行的 .pyc（按文件名顺序）。返回执行过的文件名。开关没开（没有 exec/enabled）就什么都不做。"""
    sDir = exec_dir()
    if not sDir or not os.path.isfile(os.path.join(sDir, ENABLED)):
        return []
    lRan = []
    for sName in pending(sDir):
        run_file(sDir, sName)
        lRan.append(sName)
    return lRan
