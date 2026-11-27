def k1(st, c, h, B, V, G, fr, f):
    t = 0
    if st == B:
        t = 1
        if c['A']:
            c['O'] = 1
        elif 'n' in h:
            if h['n'][1] <= -0.7:
                if c['H'] == G:
                    t = 2
                if 'T' not in c:
                    c['T'] = fr
    elif st == V:
        f(t)
    return t
