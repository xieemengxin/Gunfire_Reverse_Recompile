# 通用写表函数：复制 -> 修改 -> 保持原类型重新绑定到模块全局。
# 游戏的表可能被 cl_only.ReadOnly 包成只读（MappingProxyType / tuple / frozenset），所以不能原地改。
import copy
import types


def _thaw(obj):
    # 取一份可改的拷贝
    if isinstance(obj, types.MappingProxyType):
        return dict(obj)
    if isinstance(obj, tuple):
        return list(obj)
    if isinstance(obj, frozenset):
        return set(obj)
    if isinstance(obj, (dict, list, set)):
        return copy.copy(obj)
    raise TypeError('gfmod: unsupported container type: %s' % type(obj).__name__)


def _refreeze(orig, new):
    # 把改好的拷贝还原成 orig 的类型
    if isinstance(orig, types.MappingProxyType):
        return types.MappingProxyType(new)
    if isinstance(orig, tuple):
        return tuple(new)
    if isinstance(orig, frozenset):
        return frozenset(new)
    return new


def _with_member(container, value):
    # 返回加入 value 后的新容器；已有则返回 None
    if value in container:
        return None
    oNew = _thaw(container)
    if isinstance(oNew, set):
        oNew.add(value)
    else:
        oNew.append(value)
    return _refreeze(container, oNew)


def set_item(module, name, key, value):
    oCur = getattr(module, name)
    if key in oCur and oCur[key] == value:
        return
    oNew = _thaw(oCur)
    oNew[key] = value
    setattr(module, name, _refreeze(oCur, oNew))


def add_member(module, name, value):
    oNew = _with_member(getattr(module, name), value)
    if oNew is not None:
        setattr(module, name, oNew)


def add_to_group(module, name, key, value):
    oCur = getattr(module, name)
    oGroup = oCur.get(key)
    if oGroup is None:
        oNewGroup = [value]
    else:
        oNewGroup = _with_member(oGroup, value)
        if oNewGroup is None:
            return
    oNew = _thaw(oCur)
    oNew[key] = oNewGroup
    setattr(module, name, _refreeze(oCur, oNew))


def rebind_item(module, name, key, obj):
    oCur = getattr(module, name)
    if oCur[key] is obj:
        return
    oNew = _thaw(oCur)
    oNew[key] = obj
    setattr(module, name, _refreeze(oCur, oNew))
