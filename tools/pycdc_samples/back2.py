def e1(x, g):
    for o in x:
        if o:
            g(o)
        else:
            continue
        g(1)
    return 1

def e2(x, g):
    for o in x:
        if o > 1:
            g(1)
        elif o < 0:
            g(2)
        else:
            g(3)
    else:
        g(4)
    return [i for i in x if i > 2 if i < 9]

def e3(x, g):
    for a in x:
        for b in a:
            if b:
                if g(b):
                    break
                g(a)
        if a:
            g(0)
    return 1

def e4(x, g):
    for o in x:
        try:
            if o:
                g(o)
        except Exception:
            pass
        if o:
            if g(o) and o.y:
                g(2)
            elif o.z:
                g(3)
    return 1

def e5(x, g):
    while True:
        if x:
            x = g(x)
            if not x:
                g(1)
        else:
            break
    n = 0
    while n < 10:
        n += 1
        if n % 2:
            if g(n):
                continue
            g(-n)
    return n
