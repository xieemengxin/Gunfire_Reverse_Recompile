# not (a or b) / not (a and b) 被展开成 not a and not b；嵌套 if not b 被并成 a and not b


def n1(a, b):
    if not (a or b):
        return 1
    return 2


def n2(a, b, c):
    if c and not (a and b):
        return 1
    return 2


def n3(a, b):
    if a:
        if not b:
            return 1
    return 2


def n4(a, b, c):
    for x in a:
        if not (x or b):
            continue
        c(x)


def n5(a, b):
    if not a:
        if not b:
            return 1
    return 2


def n6(a, b):
    assert not a or b
    assert a or b, 'm'


def n7(a, b, c):
    if not (a or b or c):
        return 1
    elif a and not b:
        return 2
    return 3


def n8(a, b, c):
    if a:
        if not (b or c):
            return 1
    return 2


def n9(a, b, c):
    if not (a and b):
        if c:
            return 1
    return 2


def n10(a, b, c, d):
    if a or not (b or c):
        return d
    return 2


def n11(a, b, c, d):
    if a:
        x = d(a)
        if not (x == 1 or x != 1 and not c):
            return 1
    return 2


def n12(a, b, c):
    if not (a and (b or c)):
        return 1
    return 2
