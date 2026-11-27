def y1(dPosData, bHasMax, lstForce, iPos, bCan, R, D, out):
    for o in dPosData:
        if bHasMax:
            if o.t == R:
                continue
        elif lstForce:
            if iPos in lstForce:
                if bCan and o.t != R:
                    continue
            elif o.t == R:
                continue
        elif o.t == R and iPos not in D:
            continue
        out[o] = 1
    return out
