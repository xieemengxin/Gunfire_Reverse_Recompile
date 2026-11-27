def k1(f, a, x, y, ctx):
    f(a, None, context=ctx, **x or {})
    f(a, **x)
    f(a, k=1, **x, **y)
    f(**x, **y)
    f(*a, k=1, **x)
    f(*a, **x)
    return f(a, k=ctx, **(x or {}), j=2)
def k2(x, y):
    return {**(x or {}), "a": 1, **y, **(y if x else x)}

def k3(f, x):
    return f(**{"class": 1}, **x)
def k4(s, E, f):
    s.ar(E, s.r, {}, **{"strict": 1})
    f(*s, k=1)
    f(*s, k=1, j=2)
    return f(**{"a": 1, "b": 2})
