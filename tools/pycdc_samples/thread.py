def t1(lst, a, b, c, out):
    for h in lst:
        if not h or h.dead():
            continue
        if a and h.dying():
            continue
        if b:
            o = h.attack()
            if not c(o, h, b):
                continue
        out.append(h)
    return out

def t2(flag, imp):
    if flag:
        try:
            f = imp()
        except:
            def f():
                pass
            print('err')
    else:
        def f():
            pass
    return f

def t3(w, life, hs, cnt, add, rm):
    if w.energy() <= 6000:
        if hs(w, life):
            if cnt(w, life) == 0:
                rm(w)
                add(w, 0)
        else:
            add(w, 0)
    elif hs(w, life) and cnt(w, life) == 1:
        rm(w)
        add(w, 600)
    return w

def t4(w, x, y, z, f):
    if w:
        if x:
            if y:
                f(1)
            else:
                if z:
                    f(2)
        else:
            f(3)
    else:
        f(4)
    return f(5)
