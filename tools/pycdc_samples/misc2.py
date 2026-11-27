class C:
    def __setattr__(self, n, v):
        if self.m:
            raise Exception('x')
        self.__dict__[n] = v

def p1(s, f):
    try:
        g = f(s)
        print('v: ' + (g if g else 'null'))
    except:
        print('unknown')
    return 1

def p2(g):
    print('v: ' + (g if g else 'null'))
