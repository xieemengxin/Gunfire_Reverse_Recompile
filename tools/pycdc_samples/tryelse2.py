def t1(buffer, encoding, os):
    if encoding is None:
        try:
            import locale
        except ImportError:
            encoding = "ascii"
        else:
            encoding = locale.gpe(False)
    if not isinstance(encoding, str):
        raise ValueError(encoding)
    return encoding

def t2(s, env):
    if s.a:
        try:
            a = s.b(1)
        except ValueError:
            pass
        else:
            a = a.split(':')
            if len(a) == 2:
                env['U'] = a[0]
    if s.headers.get('ct') is None:
        env['CT'] = 1
    return env
def n1(t):
    return t in {None, None.__new__, object.__new__}

def n2():
    return None.__class__
def c1(o, io):
    try:
        f = io.open(1)
    except OSError:
        with io.open(2) as f:
            o.ch(f)
    else:
        f.close()

def c2(o, io):
    try:
        f = io.open(1)
    except OSError:
        if o.x:
            o.ch(f)
    else:
        f.close()
