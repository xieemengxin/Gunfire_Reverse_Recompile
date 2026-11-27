def t1(names, r, f):
    for n in names:
        n = n[1:]
        try:
            r.append(f(n))
        except:
            pass
    return r

def t2(names, r, f):
    for n in names:
        try:
            r.append(f(n))
        except ValueError:
            pass
    return r

def t3(r, f):
    try:
        r.append(f(1))
    except:
        pass
    return r
