def r1(a, b, c, x, y, z, f):
    if a:
        f(1)
    elif b:
        if x:
            f(2)
        else:
            f(0)
            if y:
                f(5)
                if z:
                    f(3)
    elif c:
        f(4)

def r2(a, b, c, x, y, z, f):
    if a:
        if x:
            f(2)
        else:
            if y:
                if z:
                    f(3)
    elif b:
        if x:
            f(2)
        else:
            if y:
                if z:
                    f(3)
    elif c:
        f(4)
