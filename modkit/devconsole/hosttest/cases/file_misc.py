import sys
x = 123456789012345678901234567890
y = {1, 2, 3}
z = frozenset(['a', 'b'])
s = b'bytes' + 'str'.encode()
lam = lambda a, b=2: (a, b)
with open(sys.argv[0] if sys.argv else 'x') as f:
    pass
while False:
    pass
else:
    print(-x, y, z, s, lam(1))
