def s1(x, y):
    if x in {3921, 3906}:
        return 1
    if y not in {'a', 'b', 'c'}:
        return 2
    return x in {1.5, None, (1, 2)}
