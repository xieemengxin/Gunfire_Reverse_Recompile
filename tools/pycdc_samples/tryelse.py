def e1(s, f):
    try:
        g = s.g
    except AttributeError:
        d = None
    else:
        d = g()
    return d

def e2(s, f):
    try:
        g = s.g
    except AttributeError:
        f(0)
    else:
        f(1)
        f(2)
    f(3)

def e3(s):
    try:
        d = s.d
    except AttributeError:
        d = None
    return d

def e4(s, f):
    for x in s:
        try:
            f(x)
        except ValueError:
            continue
        else:
            f(1)
        f(2)
try:
    _p = putenv
except NameError:
    _p = 1
else:
    if "p" not in __all__:
        __all__.append("p")

try:
    _u = unsetenv
except NameError:
    _u = 1
else:
    if "u" not in __all__:
        __all__.append("u")

def f(a):
    try:
        x = a.b
    except AttributeError:
        x = 1
    else:
        a.c(x)
    try:
        y = a.d
    except AttributeError:
        y = 2
    else:
        if y:
            a.e(y)
    return (x, y)
