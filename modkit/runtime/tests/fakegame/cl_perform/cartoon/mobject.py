g_Calls = []


class CBaseCartoon(object):
    m_SID = 0

    @classmethod
    def Init(cls, skill, cartoon, **kw):
        g_Calls.append((cls, skill, cartoon))
        return cls
