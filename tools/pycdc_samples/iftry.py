def s1(o, s, E):
    if o.a:
        try:
            o.c(s)
        except OSError:
            o.d()
            raise E('x')
    else:
        raise E('y')

def s2(o, s, E):
    if o.a:
        try:
            o.c(s)
        except OSError:
            o.d()
    else:
        o.e()
    return 1

def s3(o, s, E):
    if o.a:
        try:
            o.c(s)
        except OSError:
            return 2
    else:
        o.e()
    return 1
def g1(fn, S, B, c):
    if fn.endswith(S):
        try:
            return c(fn)
        except NotImplementedError:
            pass
    elif fn.endswith(B):
        return fn
    else:
        return None
