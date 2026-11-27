def f(a, b):
    a, b = b, a
    return (a, b)

def g(a, b, c):
    a, b, c = c, a, b
    return (a, b, c)

def h(x, d, i, j):
    p, q = {}, []
    x.y, x.z = x.z, x.y
    d[i], d[j] = d[j], d[i]
    return (p, q)

def chain(a, b, c):
    if a < b < c:
        return 1
    return a <= b == c

def aug(x, d, i):
    x.a += 1
    d[i] -= 2
    x.b.c *= 3
    return x

def mixed(o):
    o.n, k = o.k, o.n
    for i in range(3):
        i, o.m = o.m, i
    return k
