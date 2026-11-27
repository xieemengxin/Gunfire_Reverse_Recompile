# 源码里显式写的结尾 return None 被当成编译器补的删掉（行号表对不上）；类体不能有 return


class C:
    pass


class D:
    x = 1
    pass


def f(a):
    if a:
        return 1
    return None


def g(a):
    x = a
    return


def h(a):
    x = a
    pass
