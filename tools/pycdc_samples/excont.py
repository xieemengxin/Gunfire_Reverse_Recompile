def x1(d):
    for k, v in d.items():
        if type(v) != str:
            continue
        try:
            d[k] = int(v)
            continue
        except ValueError:
            pass
        try:
            d[k] = float(v)
        except ValueError:
            pass
    return d

def x2(d, f):
    for k in d:
        try:
            f(k)
        except ValueError:
            continue
        f(d)
    return d

def x3(d, f):
    for k in d:
        try:
            f(k)
        except ValueError:
            f(0)
    return d
def y1(ids, f):
    for i in ids:
        try:
            f(i)
        except Exception as e:
            f(e)
    return ids

def y2(ids, f):
    for i in ids:
        try:
            f(i)
        except Exception as e:
            f(e)
            continue
        f(0)
    return ids
