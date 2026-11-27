def t1(f, c1, c2, c3, c4):
    for i in range(0, (1 if c2() else 1 if c3() else 1 if c4() else 1) if c1() else 1, 1):
        f(i)

def t2(c1, c2, c3):
    return (2 if c2() else 3 if c3() else 4) if c1() else 5

def t3(c1, c2):
    return (2 if c2() else 3) if c1() else 5

def t4(c1, c2):
    return (2 if c2() else 2) if c1() else 2
