def a(m, R):
    try:
        try:
            name = m.x
        except AttributeError:
            name = m.y
        R[name] = m
    finally:
        m.done()


def b(m, R):
    try:
        R[m] = 1
        try:
            return m.go()
        finally:
            del R[m]
    finally:
        m.done()


def c(m, R):
    try:
        if m in R:
            return R[m]
        R[m] = 1
        try:
            return m.go()
        finally:
            try:
                del R[m]
            except KeyError:
                pass
    finally:
        if m is not None:
            m.done()


def d(m, R):
    try:
        try:
            name = m.x
        except AttributeError:
            name = m.y
        if name in R:
            return R[name]
        R[name] = m
        try:
            return m.go()
        finally:
            try:
                del R[name]
            except KeyError:
                pass
    finally:
        if m is not None:
            m.done()
def e(m):
    try:
        m.a()
    except KeyError:
        m.b()
    else:
        m.c()
    finally:
        m.d()
    return m
