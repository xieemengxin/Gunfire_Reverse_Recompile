# gfmod.ui：mod 自定义界面的公开接口（from gfmod import ui）。见 modkit/docs/mod_ui.md。
#   @ui.screen(id=..., modal=True, dim=None, esc_close=True, close_on_death=True, layer=0, on_error="close")
#   class X:
#       defaults = {...}                     # 可选：静态缺省数据
#       layout = ui.window(...)              # 控件树（ui.panel / ui.text / ui.button / ... ）
#       def <事件名>(cls, ev): ...            # on_click / on_change / on_submit / on_end 写的名字
#       def on_close(cls, ev): ...           # 可选：玩家关掉（Esc / 关闭钮 / 按住 Esc 强制关闭）、死亡、出错时（ev.why）
#   on_error：事件回调抛异常时 "close"（缺省：关掉界面、记 logic-error、回调 on_close(why="logic-error")）或 "keep"（只记日志，界面留着）
#   ui.open(英雄, X, data) / ui.update(英雄, X, data) / ui.close(英雄, X=None) / ui.is_open / ui.data_of
from . import _ui
from . import _uispec as _spec

__all__ = ['screen', 'open', 'update', 'close', 'is_open', 'data_of', 'SpecError'] + list(_spec.WIDGET_FUNCS)

SpecError = _spec.SpecError


def _mod_id_of(cls):
    lParts = cls.__module__.split('.')
    if len(lParts) < 2 or lParts[0] != 'gfmods':
        raise ValueError('gfmod.ui: class %r is not inside a gfmods.<id> package (module %r)' % (cls.__name__, cls.__module__))
    return lParts[1]


def screen(id, modal=True, dim=None, esc_close=True, close_on_death=True, layer=0, on_error='close'):
    def deco(cls):
        _ui._declare(_mod_id_of(cls), id, cls, {'id': id, 'modal': modal, 'dim': dim, 'esc_close': esc_close,
                                                 'close_on_death': close_on_death, 'layer': layer, 'on_error': on_error})
        return cls
    return deco


def _make(sType):
    def fn(**kw):
        return _spec.widget(sType, **kw)
    fn.__name__ = sType
    return fn


panel = _make('panel')
window = _make('window')
row = _make('row')
column = _make('column')
grid = _make('grid')
image = _make('image')
text = _make('text')
button = _make('button')
checkbox = _make('checkbox')
toggle = _make('toggle')
radio = _make('radio')
slider = _make('slider')
input = _make('input')
dropdown = _make('dropdown')
scroll = _make('scroll')
tabs = _make('tabs')
progress = _make('progress')
icon = _make('icon')
card = _make('card')
countdown = _make('countdown')
spacer = _make('spacer')
repeat = _make('repeat')

open = _ui.open
update = _ui.update
close = _ui.close
is_open = _ui.is_open
data_of = _ui.data_of
