def p1(w, a, b, f):
    if w == a:
        pass
    elif w == b:
        f(1)
    else:
        raise ValueError(w)
    return f(2)

def p2(w, a, f):
    if w == a:
        pass
    else:
        f(1)
    return f(2)

def p3(w, a, f):
    for x in w:
        if x == a:
            pass
        elif x:
            f(1)
    return f(2)
