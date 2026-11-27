# 带 else 的外层 if 里嵌一个 if，和把两个条件并成 and 不是一回事（只有内层条件不成立时，
# 前者不走 else）。循环里 else: continue 时曾被并成 and。
def f(rays, d, out):
    for pos, vic, state in rays:
        if state == 1:
            out.append(pos)
        elif 'k' in d and d['k'] == 1:
            if state == 2 or state == 3:
                out.append(vic)
        else:
            continue
        d['cur'] = pos
    return out


def g(rays, d, out):
    for pos, vic, state in rays:
        if state == 1:
            out.append(pos)
        elif 'k' in d and d['k'] == 1 and (state == 2 or state == 3):
            out.append(vic)
        else:
            continue
        d['cur'] = pos
    return out


def h(a, b, c, x):
    if a and b:
        if c:
            x(1)
    else:
        x(2)
    x(3)


def labels(code, rel, ab):
    out = []
    for offset, op, arg in code:
        if arg is not None:
            if op in rel:
                label = offset + 2 + arg
            elif op in ab:
                label = arg
            else:
                continue
            if label not in out:
                out.append(label)
    return out
