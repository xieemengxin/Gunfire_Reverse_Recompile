global g_X
from os.path import join, g_X, exists
d = {(73,): ('a', True, {None: 'B'}), 1: {None: None, 2: None}}

def m1(k):
    return {None: k, k: None}
def d1(a):
    x = a
    def g():
        return x
    r = g()
    del x
    return r
