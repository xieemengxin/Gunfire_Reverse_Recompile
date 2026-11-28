import importlib

import cl_platformdata

from . import load

g_PerformModule = {}


def GetPerformModule(sid):
    oMod = g_PerformModule.get(sid)
    if oMod is None:
        sPkg = load.g_PerformPath.get(sid)
        if sPkg is not None:
            sName = '%s.p%s' % (sPkg, sid)
        else:
            sDir = cl_platformdata.pc.GetPerformPath(sid)
            if sDir is None:
                return None
            sName = 'cl_platformdata.pc.%s.p%s' % (sDir, sid)
        try:
            oMod = importlib.import_module(sName)
        except ImportError:
            return None
        g_PerformModule[sid] = oMod
    return oMod.CPerform
