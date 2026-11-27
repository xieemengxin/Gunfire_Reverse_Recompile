def d1(lst, a, n, w):
    for o in lst:
        if o.a == a:
            if o.n == n:
                continue
            elif o.w == w:
                return False
    return True

def d2(lst, a, n, w, f):
    for o in lst:
        if o.a == a:
            if o.n == n:
                continue
            else:
                f(o)
                if o.w == w:
                    return False
    return True

def d3(lst, k, v, f):
    for t, d in lst:
        if t == k:
            if not v(d):
                return False
            continue
        if t == 2:
            for a in d:
                if f(a):
                    return False
                break
            continue
        f(t)
    return True

def d4(lst, a, c, f):
    for x in lst:
        if a(x):
            if c(x):
                continue
            continue
        f(x)
    return 1
