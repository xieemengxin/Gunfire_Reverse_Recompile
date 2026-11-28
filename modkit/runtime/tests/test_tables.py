import importlib.util
import os
import types

import pytest

_spec = importlib.util.spec_from_file_location(
    'gfmod_tables_under_test',
    os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'gfmod', '_tables.py'))
_tables = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_tables)


def mod_with(**kw):
    m = types.ModuleType('m')
    for k, v in kw.items():
        setattr(m, k, v)
    return m


MAPS = [dict, lambda d: types.MappingProxyType(dict(d))]
SEQS = [list, tuple, set, frozenset]


@pytest.mark.parametrize('mk', MAPS)
def test_set_item(mk):
    m = mod_with(t=mk({1: 'a'}))
    orig = m.t
    _tables.set_item(m, 't', 2, 'b')
    assert type(m.t) is type(orig) and dict(m.t) == {1: 'a', 2: 'b'}
    assert 2 not in orig
    again = m.t
    _tables.set_item(m, 't', 2, 'b')
    assert m.t is again
    _tables.set_item(m, 't', 2, 'c')
    assert m.t[2] == 'c'


@pytest.mark.parametrize('mk', SEQS)
def test_add_member(mk):
    m = mod_with(t=mk([1, 2]))
    orig = m.t
    _tables.add_member(m, 't', 3)
    assert type(m.t) is type(orig) and sorted(m.t) == [1, 2, 3]
    assert 3 not in orig
    _tables.add_member(m, 't', 3)
    _tables.add_member(m, 't', 1)
    assert sorted(m.t) == [1, 2, 3] and len(m.t) == 3


@pytest.mark.parametrize('mk', MAPS)
@pytest.mark.parametrize('gk', [list, tuple])
def test_add_to_group(mk, gk):
    m = mod_with(t=mk({1: gk([10])}))
    old_group = m.t[1]
    _tables.add_to_group(m, 't', 1, 11)
    assert type(m.t) is type(mk({})) and type(m.t[1]) is gk
    assert list(m.t[1]) == [10, 11] and list(old_group) == [10]
    _tables.add_to_group(m, 't', 1, 11)
    assert list(m.t[1]) == [10, 11]
    _tables.add_to_group(m, 't', 2, 20)
    assert list(m.t[2]) == [20]
    _tables.add_to_group(m, 't', 2, 20)
    assert list(m.t[2]) == [20]


@pytest.mark.parametrize('mk', MAPS)
def test_rebind_item(mk):
    a, b = [1], [2]
    m = mod_with(t=mk({5: a}))
    orig = m.t
    _tables.rebind_item(m, 't', 5, b)
    assert m.t[5] is b and orig[5] is a
    assert type(m.t) is type(orig)
    cur = m.t
    _tables.rebind_item(m, 't', 5, b)
    assert m.t is cur
