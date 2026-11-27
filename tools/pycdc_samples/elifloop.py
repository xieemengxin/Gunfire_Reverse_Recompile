def z1(lst, A, B, out):
    for d in lst:
        if d.t == A:
            for w in d.v:
                out.append(w)
        elif d.t == B:
            for w in d.v:
                out.append(-w)
    return out

def z2(lst, A, B, out):
    for d in lst:
        if d.t == A:
            out.append(1)
        elif d.t == B:
            out.append(2)
        else:
            out.append(3)
    return out

def z3(lst, out):
    for d in lst:
        for w in d:
            if w:
                break
        else:
            continue
        out.append(d)
    return out
