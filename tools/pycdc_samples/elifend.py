def e1(lst, out, d, f):
    for t in lst:
        v = f(t)
        if v < 0:
            if t in d:
                out.append(1)
            else:
                out.append(2)
        elif v > 0:
            out.append(3)
    return out

def e2(lst, out, d, f):
    for t in lst:
        v = f(t)
        if v < 0:
            out.append(2)
        elif v > 0:
            out.append(3)
    return out

def e3(lst, out, d, f):
    for t in lst:
        v = f(t)
        if v < 0:
            if t in d:
                out.append(1)
        elif v > 0:
            out.append(3)
    return out
