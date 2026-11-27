def w1(lst, u, me, out):
    for o in lst:
        if o.t == u.s or u.i == me and u.t != o.s:
            if o.c:
                out.append(o.c)
            u = o
    return u

def w2(lst, u, me, out):
    for o in lst:
        if o.t == u.s or u.i == me and u.t != o.s:
            out.append(o.c)
    return u
