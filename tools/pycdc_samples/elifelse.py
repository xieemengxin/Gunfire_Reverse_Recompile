def g1(blk, attrs, types):
    mod = blk
    for k in attrs:
        if hasattr(mod, k):
            mod = getattr(mod, k)
            if type(mod) == types:
                mod = mod()
        elif hasattr(mod, 'Q'):
            mod = mod.Q(k)
        elif isinstance(mod, dict):
            if k.isdigit():
                mod = mod[int(k)]
            else:
                mod = mod[k]
        elif isinstance(mod, (tuple, list)) and k.isdigit():
            mod = mod[int(k)]
        else:
            mod = 0
    return mod
