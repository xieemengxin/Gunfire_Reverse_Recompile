def q1(s, V, H, C, T, R, M, E, B, S):
    S(s, 0)
    if H(s, V, 1854):
        S(s, 'Super', True)
        if R(s, V, 1854) < (17 if H(s, 3) and C(s, 3, d = {}) == 360 else 55 if H(s, 3) and C(s, 3, d = {}) >= 180 and C(s, 3, d = {}) < 360 else 95):
            T(s, V, 1854, (17 if H(s, 3) and C(s, 3, d = {}) == 360 else 55 if H(s, 3) and C(s, 3, d = {}) >= 180 and C(s, 3, d = {}) < 360 else 95) + 10)
            if R(s, V, 1864) < (17 if H(s, 3) and C(s, 3, d = {}) == 360 else 55 if H(s, 3) and C(s, 3, d = {}) >= 180 and C(s, 3, d = {}) < 360 else 95):
                if not (M(s, E, V(s)) or M(s, B, V(s))):
                    T(s, V, 1864, (17 if H(s, 3) and C(s, 3, d = {}) == 360 else 55 if H(s, 3) and C(s, 3, d = {}) >= 180 and C(s, 3, d = {}) < 360 else 95) + 10)
    else:
        S(s, 'Super', False)
