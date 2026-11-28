class CPlayer(object):
    def __init__(self, sdk_id=1, name='P'):
        self.m_SdkID = sdk_id
        self.m_Name = name

    def GetFightData(self, iTeamSize, iWarNo, iRound, iCycle, lstMode, dExtraInfo):
        return {'Name': self.m_Name, 'Weapon': {'Unlock': ()}}
