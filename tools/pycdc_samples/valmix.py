def v1(p, a, b, c, d):
    return p == 2 and a >= 2 or p == 3 and (b >= 1 or a >= 2) or p == 1 and a >= 3 or p == 4 and (b >= 1 or c >= 2)

def v2(p, a, b):
    return p == 2 and a or p == 3 and (b or a)

def v3(p, a, b):
    return p == 3 and (b or a) or p == 2 and a

def v4(p, a, b, c):
    return p == 2 and a or p == 3 and b or c
