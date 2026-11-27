def t1(a, d):
    if a:
        x = d[1]
    else:
        x = d[2] if 2 in d else 0
    return x

def t2(a, d, f):
    if a:
        f(1)
    else:
        f(d[2] if 2 in d else 0)
    return d

def t3(a, d):
    if a:
        x = 1
    elif d:
        x = 2
    else:
        x = 3 if a is None else 4
    return x

def t4(a, d):
    if a:
        return d if d else 0
    return 5 if d else 6
