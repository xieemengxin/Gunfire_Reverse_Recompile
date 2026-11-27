def ca(s, a, b, c, d, f):
    if a <= b or c < d:
        p = s.m['x'] if 'x' in s.m else 0
        f(p)
        return 0
    return 1
