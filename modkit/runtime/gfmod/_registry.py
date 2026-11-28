# 声明登记表：mod 在导入时 declare，_boot 之后统一 apply 写进游戏表。
g_Decls = []
g_Finalizers = []   # [(key, fn)]，apply 收尾时各执行一次
g_Ok = True
g_Error = ''
g_Mods = []


def declare(kind, mod_id, sid, base, cls, meta):
    from . import _apply
    for dOld in ([] if kind in _apply.REPEATABLE_KINDS else g_Decls):
        if dOld['kind'] == kind and dOld['sid'] == sid:
            raise ValueError('duplicate %s sid %s: declared by mod %r and mod %r'
                             % (kind, sid, dOld['mod_id'], mod_id))
    dDecl = {'kind': kind, 'mod_id': mod_id, 'sid': sid, 'base': base, 'cls': cls, 'meta': meta}
    g_Decls.append(dDecl)
    return dDecl


def declarations(kind=None):
    return [d for d in g_Decls if kind is None or d['kind'] == kind]


def clear():
    del g_Decls[:]
    del g_Finalizers[:]
    del g_Mods[:]


def add_finalizer(key, fn):
    # 同一个 key 只登记一次
    for sKey, _ in g_Finalizers:
        if sKey == key:
            return
    g_Finalizers.append((key, fn))


def apply():
    from . import _apply
    del g_Finalizers[:]
    _apply.begin_round()
    lSids = []
    lOrder = list(_apply.KIND_ORDER)
    lOrdered = sorted(g_Decls, key=lambda d: lOrder.index(d['kind']) if d['kind'] in lOrder else len(lOrder))
    for dDecl in lOrdered:
        fn = _apply.HANDLERS.get(dDecl['kind'])
        if fn is None:
            raise ValueError('unknown declaration kind: %r' % (dDecl['kind'],))
        fn(dDecl)
        lSids.append(dDecl['sid'])
    lFinal = list(g_Finalizers)
    del g_Finalizers[:]
    for _, fn in lFinal:
        fn()
    return lSids


def set_status(ok, error=''):
    global g_Ok, g_Error
    g_Ok = bool(ok)
    g_Error = error


def set_loaded_mods(ids):
    del g_Mods[:]
    g_Mods.extend(ids)


def _unique(lSids):
    lOut = []
    for iSid in lSids:
        if iSid not in lOut:
            lOut.append(iSid)
    return lOut


def state():
    lMods = list(g_Mods)
    for dDecl in g_Decls:
        if dDecl['mod_id'] not in lMods:
            lMods.append(dDecl['mod_id'])
    return {
        'ok': g_Ok,
        'error': g_Error,
        'weapons': [d['sid'] for d in g_Decls if d['kind'] == 'weapon'],
        'attacks': [d['sid'] for d in g_Decls if d['kind'] == 'attack'],
        'patches': _unique([d['sid'] for d in g_Decls if d['kind'] == 'patch_weapon']),
        'mods': lMods,
    }
