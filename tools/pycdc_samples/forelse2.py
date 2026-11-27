def f1(rays, g, out):
    for v, h in rays:
        if v:
            if not g(h):
                r = g(v)
                if r != -1:
                    for c in r:
                        if v == c:
                            break
                    else:
                        g(0)
                        continue
            o = g(v)
            if o and not o.x:
                g(1)
                continue
        out.append(v)
    return out
