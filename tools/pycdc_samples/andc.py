def c1(d):
    if not d.get(1, 0) and not d.get(2, 0) and len(d) == 2:
        return 0
    return 1

def c2(a, b, c):
    if not a and not b:
        return 0
    return 1

def c3(a, b, c):
    if not a and b and c:
        return 0
    return 1

def c4(a, b, c):
    if a and not b and not c:
        return 0
    return 1
