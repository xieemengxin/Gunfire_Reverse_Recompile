# 循环体末尾的 if/elif 链被还原成 if ...: continue（字节码相同，只有行号表能区分）；
# 单行 def f(): pass；lambda 关键字和 lambda 体不在同一行


def f1(xs, out):
    for s in xs:
        if s[0] == 'i':
            out.append(1)
        elif s[0] == 'f':
            out.append(2)
        elif s[0] == 's':
            out.append(3)


def f2(xs, out):
    for s in xs:
        if s[0] == 'i':
            out.append(1)
            continue
        if s[0] == 'f':
            out.append(2)
            continue
        out.append(3)


def f3(xs, out):
    for s in xs:
        if s:
            out.append(1)
        else:
            out[s] = 2


def f4(xs):
    while xs:
        x = xs.pop()
        if x > 3:
            print(x)
        elif x < 0:
            break
        else:
            xs.append(x - 1)


def g(oLink): pass


def h():
    pass


T = {
    1: ((lambda *a:
        a[0] + 1), 2),
    2: (lambda *a: a, None),
}


def f5(xs, a, b):
    for x in xs:
        if x:
            if a:
                continue
            elif b:
                return 1
    return 2


def f6(xs, a, b):
    for x in xs:
        if a:
            continue
        else:
            b(x)


def f7(xs, out):
    for x in xs:
        if x:
            out.append(x)
            continue


def f8(xs, out):
    for x in xs:
        out.append(x)
        continue
