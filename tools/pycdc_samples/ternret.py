# return a if c else b：peephole 把真分支的 JUMP_FORWARD 换成 RETURN_VALUE 后，
# 字节码和 if c: return a / return b 相同，只能靠行号表区分


def r1(a, b, c):
    return a if c else b


def r2(a, b, c, d):
    return a if c and d else b


def r3(a, b, c, d):
    return a if c else (b if d else None)


def r4(a, b, c):
    if c:
        return a
    return b


def r5(a, b, c):
    if c: return a
    return b if a else c


def r6(a, b, c):
    return (a
            if c else b)


def r7(a, b, c):
    return a if not c else b


def r8(xs):
    return [x for x in xs if x] if xs else None


def r9(a, b, c, d):
    return (a or b) if c else d


F = lambda a, b: a if b else -a
G = lambda a: (a if a > 0 else 0) if a else None
