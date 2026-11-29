# 假的原因对象（真游戏 cl_object/reason.py：构造后不可变，Query 取值、ExtInfo 复制并追加）
class _Reason(object):
    def __init__(self, dData=None):
        self.m_Info = dict(dData or {})

    def Query(self, key, default=None):
        return self.m_Info.get(key, default)

    def ExtInfo(self, dData):
        o = self.__class__.__new__(self.__class__)
        o.__dict__.update(self.__dict__)
        o.m_Info = dict(self.m_Info, **dData)
        return o


class CStrReason(_Reason):
    def __init__(self, sText, oSrc=None, dData=None):
        _Reason.__init__(self, dData)
        self.m_Text = sText


class CPerformReason(_Reason):
    def __init__(self, iPerform, iOwner, iOwnerSID=0, iFightType=0, oSrc=None, dData=None):
        _Reason.__init__(self, dData)
        self.m_Perform = iPerform
        self.m_Owner = iOwner
