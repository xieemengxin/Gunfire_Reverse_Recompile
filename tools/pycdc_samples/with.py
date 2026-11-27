def w1(d, f):
    try:
        with f(d) as it:
            for e in it:
                try:
                    if not d or e.x():
                        yield e.name
                except OSError:
                    pass
    except OSError:
        return

def w2(d, f):
    with f(d) as it:
        for e in it:
            f(e)

def w3(d, f):
    try:
        with f(d) as it:
            f(it)
    except OSError:
        return

def w4(d, f):
    with f(d) as it:
        return it.read()
def b1(d, f):
    try:
        with f(d) as it:
            for e in it:
                f(e)
    except OSError:
        return

def b2(d, f):
    try:
        with f(d) as it:
            f(it)
    except OSError:
        f(0)

def b3(d, f):
    try:
        with f(d) as it:
            for e in it:
                f(e)
    except OSError:
        f(0)
