def x1(a, b, d):
    if a:
        d.x()
    else:
        if b not in d:
            return None
        d.pop(b)
        d.y()
    return d.z()

def x2(a, b, c):
    if a:
        return 1
    elif b:
        return 2
    elif c:
        x = 3
    else:
        x = 4
    return x

def x3(a, b, d):
    for i in d:
        if a:
            d.x()
        elif b:
            d.y()
        else:
            d.z()
    if a:
        d.x()
    else:
        if b:
            d.y()
        else:
            d.w()
        d.z()
    return d
