def c1(y, c, d):
    a = [x for x in y if not c]
    b = [x for x in y if x > 2 if x < 9]
    e = {x: 1 for x in y if x and d}
    return (a, b, e)
