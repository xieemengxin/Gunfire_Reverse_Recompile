# 测试用：逻辑层 cl_war.UsePerform 的替身（记下调用，返回成功）
calls = []


def UsePerform(oAttack, pfobj, dData):
    calls.append((oAttack, pfobj, dData))
    return 1
