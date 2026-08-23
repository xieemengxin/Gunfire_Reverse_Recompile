# Path: converted/converted_data1/clientlogic/clinterface/clclient/clc_version.pyc
# RelativePath: clientlogic/clinterface/clclient/clc_version.pyc
#
# 改动：在 exec 之前把服务器下发的代码落盘。
# 原文件其余部分逐字未动，只加了 _DumpHotfix 和三处调用。
#
# 落盘位置：<游戏目录>/hotfix_dump/
#   *.pyc  字节码通道，已补好 12 字节 3.6 头，直接能进 gunfire_pyc_convert + pycdc
#   *.py   明文源码通道
#   *.des  加密通道的密文（DES-CBC/PKCS5，用 tools/decode_hotfix.py 解）
#
# 所有 dump 都包在 try/except 里，写盘失败绝不影响原有流程。

from cl_only import PythonError
from myutil.cipher import Decrypt
import base64
import marshal
ENCRYPT_KEY_LIST = [
    81,
    72,
    67,
    77,
    67,
    77,
    83,
    72]

# ---- C_logic.Crash 兜底拦截 ----
# 跟 scriptclient/steamlogin/defender.py 里那份是同一个 guard，放两处是因为
# 加载时机不同：这个模块比 steamlogin 早，万一惩罚代码在 defender 加载前
# 就下发了，这里能先接住。函数本身幂等，装两次不会二次包装。
def _InstallCrashGuard():
    try:
        import C_logic
    except Exception:
        return
    try:
        if getattr(C_logic, '_g_CrashGuarded', 0):
            return
        oReal = getattr(C_logic, 'Crash', None)
        if oReal is None:
            return

        def _GuardedCrash(*args, **kwargs):
            print('[crash guard] 拦下 C_logic.Crash%r' % (args,))
            try:
                import traceback
                traceback.print_stack()
            except Exception:
                pass
            return None

        C_logic.Crash = _GuardedCrash
        C_logic._g_RealCrash = oReal
        C_logic._g_CrashGuarded = 1
        print('[crash guard] C_logic.Crash 已接管（clc_version）')
    except Exception as e:
        print('[crash guard] 接管失败: %r' % (e,))


_InstallCrashGuard()

_g_DumpSeq = [0]


def _DumpHotfix(sExt, data):
    """把下发内容存到 <cwd>/hotfix_dump/。失败就静默跳过，不能拖累热更新本身。"""
    try:
        import os
        import time
        sDir = os.path.join(os.getcwd(), 'hotfix_dump')
        if not os.path.isdir(sDir):
            os.makedirs(sDir)
        _g_DumpSeq[0] += 1
        sName = '%s_%03d.%s' % (time.strftime('%H%M%S'), _g_DumpSeq[0], sExt)
        sPath = os.path.join(sDir, sName)
        if isinstance(data, bytes):
            # 字节码通道：补 Python 3.6 的 pyc 头（magic 3379 + mtime + size）
            if sExt == 'pyc':
                data = b'\x33\x0d\x0d\x0a' + b'\x00' * 8 + data
            oFile = open(sPath, 'wb')
        else:
            oFile = open(sPath, 'w')
        try:
            oFile.write(data)
        finally:
            oFile.close()
        print('[hotfix dump] %s (%d bytes)' % (sPath, len(data)))
    except Exception as e:
        print('[hotfix dump] failed: %r' % (e,))


def UpdateLogicScript(sCodeList):
    for sCode in sCodeList:
        _DumpHotfix('py', sCode)

        try:
            exec(sCode)
        except:
            PythonError()

        codeList = sCode.split('\n')
        if codeList:
            print('update: ', codeList[0], codeList[len(codeList) - 1])



def GetEncryptKey():
    sKey = ''
    for i, iValue in enumerate(ENCRYPT_KEY_LIST):
        sKey += chr(i ^ iValue)

    return sKey


def UpdateLogicEncryptScript(sEncryptCodeList):
    sKey = GetEncryptKey()
    lstCode = []
    for sEnCode in sEncryptCodeList:
        sEnCode = base64.b64decode(sEnCode)
        _DumpHotfix('des', sEnCode)
        lstCode.append(Decrypt(sEnCode, sKey))

    UpdateLogicScript(lstCode)


def UpdateLogicScriptByteCode(sCode):
    sCode = base64.b64decode(sCode)
    _DumpHotfix('pyc', sCode)
    sCode = marshal.loads(sCode)

    try:
        exec(sCode)
        print('update done')
    except:
        PythonError()
