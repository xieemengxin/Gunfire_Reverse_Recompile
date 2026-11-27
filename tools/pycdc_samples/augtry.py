class R:
    def c1(self, f):
        self.n += 1
        if self.n % 2 == 0:
            return 1
        try:
            r = f(self.a)
            self.c = (r, r)
            res = 1
        except:
            f(self.w)
            res = 0
        return res

    def c2(self, f):
        self.n += 1
        try:
            res = f(1)
        except:
            res = 0
        return res

def c3(o, k, f):
    o.a.b += 1
    o.c -= f(k)
    o[k] += 1
    o.d = o.e = 0
    try:
        f(o)
    except:
        f(0)
    return o
