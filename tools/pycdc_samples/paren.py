def p1(a, b, c, f, g, d):
    x = (a + b)[0]
    y = (f or g)(1)
    z = (f if c else g)(2)
    w = (a if c else b).real
    v = (lambda q: q)(3)
    u = ((a if b else c) if d else 4) + (a if b else 5)
    return (x, y, z, w, v, u, (a < b)[0] if 0 else 1)
