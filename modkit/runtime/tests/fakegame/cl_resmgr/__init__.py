import cl_perform


class CResManager(object):
    def NewPerform(self, iPerform, oOwner, iLevel):
        cls = cl_perform.GetPerformModule(iPerform)
        if not cls:
            return None
        return cls(oOwner, iLevel)
