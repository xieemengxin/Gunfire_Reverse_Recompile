# 假的 cl_betree.pfai：照真游戏 cl_betree/pfai/__init__.py（缓存 g_PFAIModule 先查，再要 ValidPFAI 才 import 平台模块）
import importlib

import cl_platformdata

from . import mobject

g_PFAIModule = {}


def ImportPFAIMod(sImport, iPFAIIdx):
    try:
        return importlib.import_module('%s.pfai%s' % (sImport, iPFAIIdx))
    except ImportError:
        return None


def GetPerformAI(iPFAIIdx):
    if iPFAIIdx not in g_PFAIModule:
        oValid = getattr(cl_platformdata.pc, 'ValidPFAI', None)
        if oValid is None or not oValid(iPFAIIdx):
            return None
        mod = ImportPFAIMod('cl_platformdata.pc.pfai', iPFAIIdx)
        if not mod:
            return None
        g_PFAIModule[iPFAIIdx] = mod
    return g_PFAIModule[iPFAIIdx].CPerformAI


def NewPFAI(iPFAIIdx, oOwner):
    clsPFAI = GetPerformAI(iPFAIIdx)
    if not clsPFAI:
        return None
    return clsPFAI(oOwner)
