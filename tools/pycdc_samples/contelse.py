def c1(lst, a, b, c, d, f, out):
    for v in lst:
        if v.ok:
            if v in out:
                continue
            if a != -1:
                f(1)
            elif b(v):
                f(2)
            elif c(v) >= 2:
                x = v.k if v in d else 0
                f(x)
                continue
            else:
                if d and v == d:
                    f(3)
                    continue
            out.append(v)
    return out
