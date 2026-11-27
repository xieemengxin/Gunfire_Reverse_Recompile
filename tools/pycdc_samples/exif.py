def z1(o, E):
    if not o.b:
        return None
    try:
        o.h()
    except:
        E()
        if not o.b:
            return None
        o.d()

def z2(o, E):
    try:
        o.h()
    except:
        E()
        if not o.b:
            return 1
        o.d()
    return 2
