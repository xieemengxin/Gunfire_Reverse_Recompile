def h1(t, d, M, K):
    if t & M:
        if t in d:
            b = d[t]
        elif t in d['F']:
            b = d['F'][t]
        else:
            b = d['D']
    elif t in d['F']:
        b = d['F'][t]
    else:
        b = d['D']
    return b

def h2(lst, d, M):
    for t in lst:
        if t & M:
            if t in d:
                b = d[t]
            else:
                b = d['D']
        elif t in d['F']:
            b = 2
        else:
            b = 3
        d[t] = b
    return d
