def GetPropValue(obj, sAttr, iMode=0, oGame=None):
    return getattr(obj, 'm_%s' % sAttr)
