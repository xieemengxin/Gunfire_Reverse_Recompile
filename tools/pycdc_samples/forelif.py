def g1(es, info, ex, allm):
    for sid, s in es.items():
        if sid in info:
            m = info[sid]
            for k in m:
                if k not in es or not es[k].ok():
                    break
            else:
                ex[(sid, s.lv)] = 1
        elif sid not in allm and s.ok():
            ex[(sid, s.lv)] = 1
    return ex
