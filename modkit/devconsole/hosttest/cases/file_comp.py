# 推导式 / 嵌套函数 / 闭包 / 生成器 / 类 / 异常
def outer(n):
    def inner(k):
        return [i * k for i in range(n) if i % 2 == 0]
    return inner

class A(object):
    m_X = {'a': (1, 2.5, 'é中')}
    def f(self, *a, **kw):
        try:
            return sum(x for x in a)
        except Exception as e:
            raise ValueError("bad %s" % e)

print(outer(6)(3), A().f(1, 2, 3))
