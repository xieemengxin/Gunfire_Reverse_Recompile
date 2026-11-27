# 函数以 if/else 结尾且各分支都 return：跳过 else 的跳转被 peephole 删掉，但结尾的隐式
# return None 留成死代码；省略 else 会丢掉它


def d1(a):
    if a:
        return 1
    else:
        return 2


def d2(a, b):
    if a:
        return 1
    elif b:
        return 2
    else:
        return 3


def d3(a, b):
    x = a
    if a:
        return 1
    else:
        y = b
        if b:
            return y
        return 3


def d4(a):
    if a:
        return 1
    return 2


def d5(xs):
    for x in xs:
        if x:
            return x
    else:
        return None


def d6(a, b, c):
    if not a:
        if b:
            return 1
        elif c:
            return 2
        else:
            return 3
    else:
        return 4


def d7(a, b, c, f):
    for x in a:
        if x:
            if b:
                return 1
            else:
                return 2
        else:
            f(x)
    return c
