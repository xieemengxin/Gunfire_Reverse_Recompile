# 假的 cl_math.GetAttackTargetList（球形）：按假场景里对象的位置筛
def GetAttackTargetList(oGame, oScene, iShape, lstArgs, dMask):
    vPos, fRange = lstArgs
    out = []
    for iId, o in sorted(oGame.objects.items()):
        p = o.GetPos()
        if sum((p[k] - vPos[k]) ** 2 for k in range(3)) <= fRange * fRange:
            out.append(iId)
    return out
