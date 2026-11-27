def m1(a, b, c, d):
    x = a and b or c
    y = (a or b) if c else (c and d)
    z = [i or 0 for i in a if i and b]
    w = lambda q: q or a
    return (x, y, z, w)

def m2(a, b, c, d=None):
    d = d or {}
    if a or b:
        c = c and d.get(1) or 0
    while a and (b or c):
        a = a.next
    return {k: (v or None) for k, v in d.items()}

def m3(o, k):
    r = o.get(k) or o.get(k + 1) or o.get(k + 2)
    if not r or r.x > 3 and r.y:
        return None
    s = r.a and r.b and r.c
    return s if s or r.d else r.e
