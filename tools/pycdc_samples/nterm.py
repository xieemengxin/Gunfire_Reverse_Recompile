def n1(f, s, g):
    f(s, (270 if g(s) == 1 else (180 if g(s) == 2 else 90)) if g(0) >= 9 else 180, 1)

def n2(s, g):
    x = (270 if g(s) == 1 else 90) if g(0) >= 9 else 180
    return x

def n3(s, g):
    return 1 if s else (2 if g else 3)
