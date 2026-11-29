def GetResultByData(obj, formula, dData):
    return formula(obj) if callable(formula) else formula


def CalDealTotalDam(dDamage):
    iTotal = sum(dDamage['TotalDam']) + sum(i for i, _ in dDamage['ExcessChange']) + dDamage['DeductionDamage']
    if iTotal % 100:
        iTotal = iTotal - iTotal % 100 + 100
    return iTotal
