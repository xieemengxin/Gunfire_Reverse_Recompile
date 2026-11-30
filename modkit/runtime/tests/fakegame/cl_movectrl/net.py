# 测试用：cl_movectrl/net.py 的 C2GSMove（真代码 net.py:85）：包的起点 ValidWarningPos 不过 -> WalkTo(出生点) + 停止包；否则交给移动控制。
g_Teleports = []


def C2GSMove(oTarget, iFrame, vStart, lstDisp):
    oScene = oTarget.m_Game.m_SceneMgr.GetScene(oTarget.m_Scene)
    if not oScene.ValidWarningPos(vStart):
        g_Teleports.append((oTarget.m_ID, vStart))
        oTarget.WalkTo(oScene.born)
        return None
    oTarget.m_MoveCtrl.Move(oTarget, iFrame, vStart, lstDisp)
