def chain(a, b, c):
    if a < b < c:
        return 1
    return a <= b == c

def chain4(a, b, c, d, f):
    x = a < f(b) <= c < d
    while 0 <= f(a) < 10:
        a += 1
    return [i for i in a if 1 < i < 5]

def nested(a, b, c, d):
    if (a < b) < c:
        pass
    y = a < (b < c < d)
    z = not a < b < c
    return a in b is not c

def cond(a, b, c):
    if a and 1 < b < 3 or c:
        return 2
    elif b is None or 0 < c <= 9:
        return 3
    return 4 if 0 < a < 1 else 5
