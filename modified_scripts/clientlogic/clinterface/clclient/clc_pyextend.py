# Path: converted/converted_data1/clientlogic/clinterface/clclient/clc_pyextend.pyc
# RelativePath: clientlogic/clinterface/clclient/clc_pyextend.pyc
#
# 改动：给 pyextend 下发通道加落盘。原文件其余部分逐字未动。
#
# 为什么这条通道值得单独埋点：
#   UpdateLogicScriptByteCode 是 exec(code) —— 在 clc_version 自己的作用域里跑。
#   这条是 exec(code, oModule.__dict__) —— 能往任意已加载模块的命名空间里直接注入，
#   而且 sPath 明确指出目标是谁。定向惩罚代码（比如往 steamlogin.defender 里塞
#   Punish 函数）走这条的可能性远大于走前者。
#
# 落盘位置：<游戏目录>/hotfix_dump/pyextend/
#   index.log   每次调用一行：时间 / 阶段 / 路径 / base64 长度
#   *.b64       服务器下发的原始 base64
#   *.pyc       解码后补好 12 字节 3.6 头，直接能进 gunfire_pyc_convert + pycdc
#
# 所有 dump 都包在 try/except 里，写盘失败绝不影响原有流程。

from cl_object.logging import PyextendLog
from cl_only import PythonError
import os
import sys
import types
import marshal
import base64
import pkgutil

_g_ExtSeq = [0]


def _DumpPyExtend(sPath, sCode, sTag):
    """sCode 为 None 时只往 index.log 记一笔，不重复落盘。"""
    try:
        import os
        import time
        import base64 as _b64
        sDir = os.path.join(os.getcwd(), 'hotfix_dump', 'pyextend')
        if not os.path.isdir(sDir):
            os.makedirs(sDir)
        oIdx = open(os.path.join(sDir, 'index.log'), 'a')
        try:
            oIdx.write('%s\t%s\t%s\t%d\n' % (
                time.strftime('%H:%M:%S'), sTag, sPath, len(sCode or '')))
        finally:
            oIdx.close()
        if not sCode:
            return
        _g_ExtSeq[0] += 1
        sSafe = ''
        for c in sPath:
            sSafe += c if (c.isalnum() or c in '._-') else '_'
        sBase = '%s_%03d_%s' % (time.strftime('%H%M%S'), _g_ExtSeq[0], sSafe)
        # 原始 base64 留一份，解析姿势万一有偏差还能回头看
        oRaw = open(os.path.join(sDir, sBase + '.b64'), 'w')
        try:
            oRaw.write(sCode)
        finally:
            oRaw.close()
        try:
            data = _b64.b64decode(sCode)
        except Exception:
            return
        # 补 12 字节 Python 3.6 pyc 头（magic 3379 + mtime + size）
        oPyc = open(os.path.join(sDir, sBase + '.pyc'), 'wb')
        try:
            oPyc.write(b'\x33\x0d\x0d\x0a' + b'\x00' * 8 + data)
        finally:
            oPyc.close()
        print('[pyextend dump] %s (%d bytes) <- %s' % (sBase, len(data), sPath))
    except Exception as e:
        print('[pyextend dump] failed: %r' % (e,))


class CExtendPackageMgr(object):
    
    def __init__(self):
        self.m_dPackData = { }

    
    def AcceptData(self, sPath, sCode, iFinish):
        PyextendLog.Info('accept data: %s' % sPath)
        _DumpPyExtend(sPath, sCode, 'accept')
        sPath = self.AdjustPath(sPath)
        self.SaveInfo(sPath, sCode)
        self.DynamicCreate(sPath, iFinish)

    
    def SaveInfo(self, sPath, sCode):
        self.m_dPackData[sPath] = sCode

    
    def AdjustPath(self, sPath):
        if sPath.endswith('/__init__.py'):
            sPath = sPath[:-12]
        return sPath

    
    def IsModuleExists(self, sPath):
        for _, sModuleName, _ in pkgutil.iter_modules():
            if sModuleName == sPath:
                return True
        
        return False

    
    def DynamicCreate(self, sPath, iFinish):
        lPath = sPath.split('/')
        sFrontPath = ''
        for sComponent in lPath:
            if sFrontPath:
                sFrontPath += '/' + sComponent
            else:
                sFrontPath = sComponent
            if not self.IsModuleExists(sFrontPath.replace('/', '.')):
                sScrRootPath = self.GetScrRootPath(sFrontPath)
                if not sys.modules.get(sScrRootPath.replace('/', '.'), None):
                    PyextendLog.Info('dynamic create: %s' % sScrRootPath)
                    if sComponent.endswith('.py'):
                        self.CreateModule(sScrRootPath, sComponent)
                        continue
                    self.CreatePackage(sScrRootPath, sComponent)
        
        if iFinish:
            self.RunCode()

    
    def GetScrRootPath(self, sFrontPath):
        lFrontPath = sFrontPath.split('/')
        if len(lFrontPath) <= 1:
            return sFrontPath
        sScrRootPath = ''
        for sComponent in lFrontPath:
            if sys.modules.get(sComponent, None):
                iIndex = lFrontPath.index(sComponent)
                sScrRootPath = '/'.join(lFrontPath[iIndex:])
                break
        
        if not sScrRootPath:
            return lFrontPath[-1]
        return sScrRootPath

    
    def RunCode(self):
        PyextendLog.Info('runcode start')
        lLeafNodes = self.m_dPackData.keys()
        self.ExcetLeafCode(lLeafNodes)
        self.Clear()
        PyextendLog.Info('runcode end')

    
    def ExcetLeafCode(self, lLeafNodes):
        lNotExec = []
        for sTargetPath in lLeafNodes:
            sCode = self.m_dPackData.get(sTargetPath, None)
            if sCode:
                sScrRootPath = self.GetScrRootPath(sTargetPath)
                if sScrRootPath.endswith('.py'):
                    sScrRootPath = sScrRootPath[:-3]
                oModule = sys.modules.get(sScrRootPath.replace('/', '.'), None)
                if oModule:
                    _DumpPyExtend(sTargetPath, None,
                                  'exec->' + sScrRootPath.replace('/', '.'))
                    sCode = base64.b64decode(sCode)
                    sCode = marshal.loads(sCode)
                    
                    try:
                        exec(sCode, oModule.__dict__)
                    except:
                        PythonError()
                        lNotExec.append(sTargetPath)

        
        if lNotExec and len(lNotExec) == len(lLeafNodes):
            PyextendLog.Error('leafcode err:%s' % lLeafNodes)
            return None
        if not lNotExec:
            PyextendLog.Info('excet leafcode end')
        else:
            self.ExcetLeafCode(lNotExec)

    
    def CreatePackage(self, sPath, sName):
        if sPath != sName:
            sParentPath = os.path.dirname(sPath).replace('/', '.')
            sPath = sPath.replace('/', '.')
            oPackage = types.ModuleType(sName)
            sys.modules[sPath] = oPackage
            oPackage.__package__ = sPath
            oParent = sys.modules.get(sParentPath, None)
            if not oParent:
                oParent = __import__(sParentPath)
                for sComponent in sParentPath.split('.'):
                    oParent = getattr(oParent, sComponent)
                
            setattr(oParent, sName, oPackage)
        else:
            oPackage = types.ModuleType(sName)
            sys.modules[sName] = oPackage
            oPackage.__package__ = sName

    
    def CreateModule(self, sPath, sName):
        if sPath != sName:
            sPath = sPath[:-3]
            sName = sName[:-3]
            sParentPath = os.path.dirname(sPath).replace('/', '.')
            sPath = sPath.replace('/', '.')
            oModule = types.ModuleType(sName)
            sys.modules[sPath] = oModule
            oModule.__package__ = sParentPath
            oParent = sys.modules.get(sParentPath, None)
            if not oParent:
                oParent = __import__(sParentPath)
                for sComponent in sParentPath.split('.'):
                    oParent = getattr(oParent, sComponent)
                
            setattr(oParent, sName, oModule)
        else:
            sName = sName[:-3]
            oModule = types.ModuleType(sName)
            sys.modules[sName] = oModule

    
    def Clear(self):
        self.m_dPackData = { }


if 'g_ExtendPackageMgr' not in globals():
    g_ExtendPackageMgr = CExtendPackageMgr()

def AcceptExtendData(sPath, sCode, iFinish):
    g_ExtendPackageMgr.AcceptData(sPath, sCode, iFinish)
