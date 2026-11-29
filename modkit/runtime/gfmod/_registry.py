# 声明登记表：mod 在导入时 declare，_boot 之后统一 apply 写进游戏表。
g_Decls = []
g_Finalizers = []   # [(key, fn)]，apply 收尾时各执行一次
g_Ok = True
g_Error = ''
g_Mods = []
g_ModDirs = {}   # mod id -> mod 目录（level 声明要从里面读线路 JSON）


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
    g_ModDirs.clear()


def set_mod_dirs(mods):
    g_ModDirs.clear()
    for dMod in mods:
        if dMod.get('dir'):
            g_ModDirs[dMod['id']] = dMod['dir']


def mod_dir(mod_id):
    return g_ModDirs.get(mod_id)


def add_finalizer(key, fn):
    # 同一个 key 只登记一次
    for sKey, _ in g_Finalizers:
        if sKey == key:
            return
    g_Finalizers.append((key, fn))


def apply():
    # 全有或全无（见 _round）：出错时游戏的表、类属性与本平台各模块的登记表一起回到这一轮开始前（= 上一轮结束时）的状态
    from . import _apply
    from . import _tables
    del g_Finalizers[:]
    lOrder = list(_apply.KIND_ORDER)
    lOrdered = sorted(g_Decls, key=lambda d: lOrder.index(d['kind']) if d['kind'] in lOrder else len(lOrder))
    for dDecl in lOrdered:
        if dDecl['kind'] not in _apply.HANDLERS:
            raise ValueError('unknown declaration kind: %r' % (dDecl['kind'],))
    oSnap = _round.snapshot()
    lSids = []
    _tables.begin_journal()
    try:
        _apply.begin_round()
        # 先把怪物、关卡声明全部校验并建好（不写任何表），任何一个有问题就整轮不动
        _apply.prepare(lOrdered)
        for dDecl in lOrdered:
            _apply.HANDLERS[dDecl['kind']](dDecl)
            lSids.append(dDecl['sid'])
        lFinal = list(g_Finalizers)
        del g_Finalizers[:]
        for _, fn in lFinal:
            fn()
    except BaseException:
        _tables.rollback()
        _round.restore(oSnap)
        del g_Finalizers[:]
        _apply.after_rollback()
        raise
    _tables.end_journal()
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
        'skills': [d['sid'] for d in g_Decls if d['kind'] == 'skill'],
        'modes': [d['sid'] for d in g_Decls if d['kind'] == 'mode'],
        'resources': [d['sid'] for d in g_Decls if d['kind'] == 'resource'],
        'heroes': [d['sid'] for d in g_Decls if d['kind'] == 'hero'],
        'patches': _unique([d['sid'] for d in g_Decls if d['kind'] == 'patch_weapon']),
        'monsters': [d['sid'] for d in g_Decls if d['kind'] == 'monster'],
        'levels': [d['sid'] for d in g_Decls if d['kind'] == 'level'],
        'acts': [d['sid'] for d in g_Decls if d['kind'] == 'act'],
        'maps': [d['sid'] for d in g_Decls if d['kind'] == 'game_map'],
        'mods': lMods,
    }


from . import _round  # noqa: E402  放在末尾：apply 时用（_round 反过来按需用到本模块）
