import importlib

import cl_platformdata

g_ItemModule = {}


def GetItemCls(sid):
    oMod = g_ItemModule.get(sid)
    if oMod is None:
        sDir = cl_platformdata.pc.GetItemPath(sid)
        if sDir is None:
            return None
        try:
            oMod = importlib.import_module('cl_platformdata.pc.%s.i%d' % (sDir, sid))
        except ImportError:
            return None
        g_ItemModule[sid] = oMod
    return oMod.CItem
