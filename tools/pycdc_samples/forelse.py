def fe1(x, g):
    for o in x:
        g(o)
    else:
        g(4)
    return 1

def fe2(x, g):
    for o in x:
        if o:
            break
    else:
        g(4)
    return 1

def fe3(x, g):
    for o in x:
        if o > 1:
            g(1)
        else:
            g(3)
    else:
        g(4)
    return 1
