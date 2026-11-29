from cl_only import ReadOnly

g_Rule2Forbid = ReadOnly({1044: {1005: 1}, 1064: {1001: 1, 1004: 1}})


def GetRule2Forbid(iRule):
    return g_Rule2Forbid[iRule]
