# 字节码里的每条指令都要在源码里有着落：return 之后的死代码（peephole 没删干净的部分）、
# 跳过空 else 的跳转（else: pass）、raise 之后跳过 else 的跳转。
def dead1(who, iID):
    return
    oCon = who.m_Con
    oCon.Remove(iID, 1, sReason='client')


def dead2(a, b):
    return None
    x = a.kind
    if x not in TABLE:
        return
    y = TABLE[x][0]
    for i in range(y):
        if i > b:
            break
        a.use(i)
    a.done()


def dead3(a):
    if a:
        return 1
    return 2
    a.never()


def elsepass(c, f):
    if c:
        f()
    else:
        pass


def raiseelse(c, g):
    if c:
        raise ValueError('x' + str(c))
    else:
        g()
    g(2)


def tips(a, b):
    a.show(b)
    return
    if FLAG:
        return
    if a > b:
        return
    a.more()
