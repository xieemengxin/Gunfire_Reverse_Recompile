def n1(d, a, b):
    if not (a or b) and len(d) == 2:
        return 0
    return 1

def n2(a, b, c):
    if not (a and b) or c:
        return 0
    return 1

def n3(a, b, c):
    x = not (a or b)
    y = (a or b) and c
    if (a or b) == c:
        return x
    return y
