# 怪物等级属性的全部键（真代码 cl_formula.py:414）
g_MonsterAttr = ('HPMax', 'RHP', 'ArmorMax', 'ShieldMax', 'RShield', 'ShieldRecoverTime', 'CrazyEff', 'Att', 'MoveSpeed', 'AttSpeed', 'Toughness', 'TurnSpeed',
                 'StruckIgnoreFrame', 'AccuracyProb', 'DefThump', 'ThumpFrame', 'DefKnockBack', 'KnockBackFrame', 'HardEff', 'TurnThresholdAngle',
                 'TurnInterval', 'DodgeProb', 'IntervalTime', 'EnergyMax', 'REnergy', 'SpecialMHPWeight')


def GetResultByData(obj, formula, dData):
    return formula(obj) if callable(formula) else formula


def CalDealTotalDam(dDamage):
    iTotal = sum(dDamage['TotalDam']) + sum(i for i, _ in dDamage['ExcessChange']) + dDamage['DeductionDamage']
    if iTotal % 100:
        iTotal = iTotal - iTotal % 100 + 100
    return iTotal
