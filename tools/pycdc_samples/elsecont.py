def c1(lst, k, f, g, out):
    for p in lst:
        if k == 1:
            o = f(p)
        elif k in (2, 3):
            o = g(p)
        else:
            out.append(p)
            continue
        if o:
            out.append(o)
    return out
