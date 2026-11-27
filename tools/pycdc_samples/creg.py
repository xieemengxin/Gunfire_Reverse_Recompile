def r1(a, b, c):
    while a and (b or c):
        a = a.next
    return a

def r2(o, k):
    r = o.get(k)
    if not r or r.x > 3 and r.y:
        return None
    return r

def r3(a, b, c, f):
    if a and f(b) or c:
        return 2
    elif (a or b) and not c:
        return 3
    elif not (a and b) or (c and not a):
        return 4
    return 5

def r4(x, a, b):
    assert a and b, 'msg'
    assert not a or b
    for i in x:
        if i and (a or b):
            continue
        if not i or i > 3:
            break
    return [i for i in x if i or a]

def r5(a, b, c, d):
    y = 1 if a and (b or c) else 2
    if (a or b) == c and d:
        y = 3
    if a < b < c and d:
        y = 4
    return y
