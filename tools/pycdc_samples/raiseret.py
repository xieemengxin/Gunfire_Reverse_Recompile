class C:
    def __setattr__(self, n, v):
        if self.m:
            raise Exception('x')
            return None
        self.__dict__[n] = v

def r2(a, f):
    if a:
        raise ValueError(a)
        return 1
    f(a)
    return 2
