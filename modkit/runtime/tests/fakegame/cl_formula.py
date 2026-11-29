def GetResultByData(obj, formula, dData):
    return formula(obj) if callable(formula) else formula
