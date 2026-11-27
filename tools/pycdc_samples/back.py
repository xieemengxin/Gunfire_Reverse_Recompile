def f(x, g, h):
    for o in x:
        if o:
            if o.a():
                g()
            h(o)
    return 1

def f2(x, g, h):
    for o in x:
        if o in g:
            if o not in h:
                continue
            h.add(o)
    return 1

def f3(x, g, h):
    for o in x:
        if o and o.a():
            g()
    return 1

def f4(x, g, h):
    for o in x:
        if o:
            g()
        h(o)
    while x:
        if g(x):
            h()
            if h(1):
                g(2)
    return 1
