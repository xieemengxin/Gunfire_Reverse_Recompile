class CWarRecordContainer(object):
    def __init__(self):
        self.m_Records = {}

    def DealRecordReport(self, dInfo):
        self.m_Records[dInfo.get('FightIndex', 0)] = dInfo['SavedRecord']
