def w(a, f):
    while 0 <= f(a) and f(a) < 10:
        a += 1
    return a

def w2(a, f):
    while f(a) < 10:
        a += 1
    return a

def cond(a, b, c):
    if a and f(b) or c:
        return 2
    return 4

def w3(a, f):
    while f(a):
        if a > 3:
            break
        a += 1
    else:
        a = 0
    while True:
        if a:
            a -= 1
            continue
        break
    while 1:
        if f(a):
            return a
    return a

def w4(q):
    while q and q[0] < 5:
        q.pop()
    while not q:
        q.append(1)
    return q
