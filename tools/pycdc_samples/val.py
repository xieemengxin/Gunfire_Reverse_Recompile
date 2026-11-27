def v1(a, b):
    x = a or b
    return x

def v2(a, b, f):
    f(a and b)
    return a or b

def v3(a, b):
    x = not (a or b)
    return x

def v4(a, b, c):
    y = (a or b) and c
    return y

def v5(a, b, c):
    return (a or b) == c

def v6(a, b, c):
    return a or b and c
