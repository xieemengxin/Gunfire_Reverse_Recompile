# 假的 cl_math.GetAttackTargetList（球形）：按假场景里对象的位置筛
def GetAttackTargetList(oGame, oScene, iShape, lstArgs, dMask):
    vPos, fRange = lstArgs
    out = []
    for iId, o in sorted(oGame.objects.items()):
        p = o.GetPos()
        if sum((p[k] - vPos[k]) ** 2 for k in range(3)) <= fRange * fRange:
            out.append(iId)
    return out


def CalDistance(v1, v2):
    # 真代码 cl_math 从 C_frgame 导入（另有 CalDistance3D）：这里按水平距离（x、z）
    return ((v1[0] - v2[0]) ** 2 + (v1[2] - v2[2]) ** 2) ** 0.5
