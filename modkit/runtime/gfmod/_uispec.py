# mod 自定义界面（gfmod.ui）的规格：控件函数、参数校验与规范化、事件 / 资源引用的收集、布局哈希、通道常量。
# 同一份内容放在两处：运行时 gfmod/_uispec.py 与 SDK gfmod_sdk/uispec.py（测试核对两份逐字相同）。
# 纯 Python，不导入游戏模块，兼容 Python 3.6。加载器（C#）读的是 client.json 里按本规格规范化好的树，同名常量见 ModUiModel.cs。
import json
import re
import zlib

UI_PREFIX = 'gfmod:ui:'       # 逻辑层 -> 客户端：GS2CMonsterActionSM 的 Trigger 名前缀（加载器 UiMsg.Prefix 同值）
CHUNK = 180                   # 每片 base64 字符数（Trigger 名长度 1 字节，<= 255）
MAX_CHUNKS = 200
EVENT_TYPE = 71               # 客户端 -> 逻辑层：C2GSClientEvent 的类型（原版只用 1 / 2）
EVENT_MAGIC = 0x4755
EVENT_BITS = 15               # 每个 2 字节值只用低 15 位
MAX_EVENT_WORDS = 255
MAX_EVENT_BYTES = (MAX_EVENT_WORDS - 2) * EVENT_BITS // 8
MAX_INPUT = 120
REF_W = 1920
REF_H = 1080
WINDOW_PADDING, WINDOW_TITLE, TAB_HEADER = 36.0, 72.0, 64.0     # window 的内边距 / 标题栏高、tabs 的页签头高（加载器 UiConst、离线预览同值）
ID_RE = r'^[a-z][a-z0-9_]{0,31}$'
EVENT_RE = r'^[a-z][a-z0-9_]{0,47}$'
BUILTIN_EVENTS = ('__close', '__error')
SCREEN_PARAMS = ('id', 'modal', 'dim', 'esc_close', 'close_on_death', 'layer', 'on_error')
ON_ERROR = ('close', 'keep')  # 作者回调抛异常时：关掉界面（缺省；记 logic-error，再回调 on_close(why="logic-error")）/ 留着不动

ANCHORS = {'center': (0.5, 0.5), 'top': (0.5, 1.0), 'bottom': (0.5, 0.0), 'left': (0.0, 0.5), 'right': (1.0, 0.5),
           'top_left': (0.0, 1.0), 'top_right': (1.0, 1.0), 'bottom_left': (0.0, 0.0), 'bottom_right': (1.0, 0.0)}
COLORS = {'white': '#ffffff', 'black': '#000000', 'gold': '#f2cc75', 'cream': '#f8edcc', 'red': '#ff6b5e', 'green': '#7ff09a',
          'blue': '#6fb6ff', 'purple': '#c08bff', 'orange': '#ffa64d', 'gray': '#a0a4ab', 'dim': '#ccd1db'}
COLOR_RE = r'^#([0-9a-fA-F]{6}|[0-9a-fA-F]{8})$'

# 参数种类：num / int / bool / text（str 或 {语言: 文本}）/ str / color / src / vec2 / vec4 / event / children / widget / options / tabs / enum:a|b
COMMON = {'id': 'id', 'anchor': 'anchor', 'pivot': 'anchor', 'pos': 'vec2', 'size': 'vec2', 'visible': 'bool', 'tooltip': 'text', 'alpha': 'num'}
ARRANGE = {'layout': 'enum:none|h|v|grid', 'spacing': 'num', 'padding': 'num', 'cols': 'int', 'cell': 'vec2', 'align': 'enum:start|center|end',
           'justify': 'enum:start|center|end'}
WIDGETS = {
    'panel': dict(ARRANGE, children='children', bg='src', color='color', border='vec4', on_click='event', clip='bool'),
    'window': dict(ARRANGE, children='children', bg='src', color='color', border='vec4', title='text', close_button='bool', draggable='bool'),
    'image': {'src': 'src', 'color': 'color', 'mode': 'enum:simple|sliced|tiled|filled', 'fill': 'num', 'fill_dir': 'enum:horizontal|vertical|radial',
              'keep_aspect': 'bool', 'border': 'vec4', 'on_click': 'event'},
    'text': {'text': 'text', 'font_size': 'num', 'color': 'color', 'align': 'enum:left|center|right', 'valign': 'enum:top|middle|bottom', 'bold': 'bool',
             'outline': 'color', 'shadow': 'bool', 'wrap': 'bool', 'rich': 'bool', 'font': 'str'},
    'button': {'text': 'text', 'on_click': 'event', 'style': 'enum:game|plain|image', 'src': 'src', 'icon': 'src', 'font_size': 'num', 'color': 'color',
               'enabled': 'bool'},
    'checkbox': {'text': 'text', 'value': 'bool', 'on_change': 'event', 'enabled': 'bool', 'font_size': 'num', 'color': 'color'},
    'toggle': {'text': 'text', 'value': 'bool', 'on_change': 'event', 'enabled': 'bool', 'font_size': 'num', 'color': 'color'},
    'radio': {'options': 'options', 'value': 'any', 'on_change': 'event', 'direction': 'enum:h|v', 'spacing': 'num', 'enabled': 'bool', 'font_size': 'num',
              'color': 'color'},
    'slider': {'min': 'num', 'max': 'num', 'value': 'num', 'step': 'num', 'on_change': 'event', 'show_value': 'bool', 'enabled': 'bool'},
    'input': {'text': 'str', 'placeholder': 'text', 'max_len': 'int', 'on_submit': 'event', 'font_size': 'num', 'enabled': 'bool'},
    'dropdown': {'options': 'options', 'value': 'any', 'on_change': 'event', 'enabled': 'bool', 'font_size': 'num'},
    'scroll': dict(ARRANGE, children='children', bg='src', color='color'),
    'tabs': {'tabs': 'tabs', 'value': 'int', 'on_change': 'event', 'font_size': 'num'},
    'progress': {'value': 'num', 'max': 'num', 'color': 'color', 'bg': 'src', 'fill_src': 'src', 'text': 'text', 'fill_dir': 'enum:horizontal|vertical|radial',
                 'font_size': 'num'},
    'icon': {'src': 'src', 'badge': 'text', 'badge_color': 'color', 'frame': 'src', 'color': 'color', 'on_click': 'event'},
    'card': {'title': 'text', 'desc': 'text', 'icon': 'src', 'badge': 'text', 'color': 'color', 'frame': 'src', 'selected': 'bool', 'enabled': 'bool',
             'on_click': 'event', 'font_size': 'num'},
    'countdown': {'seconds': 'num', 'format': 'text', 'on_end': 'event', 'font_size': 'num', 'color': 'color', 'align': 'enum:left|center|right'},
    'spacer': {},
    'repeat': {'items': 'str', 'template': 'widget'},
}
# 控件没写 size 时的尺寸（加载器 UiLayout.DefaultSize、离线预览同值）；repeat 在排版前就展开成模板，不参与排版，所以不在表里
DEFAULT_SIZE = {'panel': (400, 300), 'window': (800, 600), 'image': (64, 64), 'text': (300, 40), 'button': (220, 60), 'checkbox': (300, 40),
                'toggle': (300, 40), 'radio': (400, 40), 'slider': (320, 40), 'input': (320, 50), 'dropdown': (320, 50), 'scroll': (400, 300),
                'tabs': (600, 400), 'progress': (300, 20), 'icon': (64, 64), 'card': (300, 420), 'countdown': (200, 40), 'spacer': (10, 10)}
CONTAINERS = ('panel', 'window', 'scroll')
ALIASES = {'row': ('panel', {'layout': 'h'}), 'column': ('panel', {'layout': 'v'}), 'grid': ('panel', {'layout': 'grid'})}


class SpecError(ValueError):
    pass


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def is_binding(v):
    """整串是 {键} 的字符串：值由数据决定（任意类型）。"""
    return isinstance(v, str) and len(v) >= 3 and v[0] == '{' and v[-1] == '}' and v[1] != '{' and '{' not in v[1:-1] and '}' not in v[1:-1]


def _check_text(where, v):
    if isinstance(v, str):
        return v
    if isinstance(v, dict) and v and all(isinstance(k, str) and isinstance(t, str) for k, t in v.items()):
        return dict(v)
    raise SpecError('%s must be a string or {language: text}' % where)


def _check_src(where, v):
    if v is None:
        return None
    if not isinstance(v, str):
        raise SpecError('%s must be "game:<sprite>" / "mod:<path>" / None' % where)
    if is_binding(v):
        return v
    if v.startswith('game:') and len(v) > 5 and ' ' not in v:
        return v
    if v.startswith('mod:') and len(v) > 4 and '..' not in v and not v[4:].startswith('/'):
        return v
    raise SpecError('%s %r must be "game:<sprite>" (from the game sprite list) or "mod:<path inside the mod>"' % (where, v))


def _check_value(where, kind, v):
    if is_binding(v) and kind not in ('children', 'widget', 'id', 'event', 'tabs'):
        return v
    if kind == 'any':
        if v is None or isinstance(v, (str, int, float, bool)):
            return v
        raise SpecError('%s must be a string / number / bool' % where)
    if kind == 'num':
        if not _is_num(v):
            raise SpecError('%s must be a number' % where)
        return v
    if kind == 'int':
        if isinstance(v, bool) or not isinstance(v, int):
            raise SpecError('%s must be an integer' % where)
        return v
    if kind == 'bool':
        if not isinstance(v, bool):
            raise SpecError('%s must be True / False' % where)
        return v
    if kind == 'str':
        if not isinstance(v, str):
            raise SpecError('%s must be a string' % where)
        return v
    if kind == 'text':
        return _check_text(where, v)
    if kind == 'color':
        if v is None:
            return None
        if isinstance(v, str) and (v in COLORS or re.match(COLOR_RE, v)):
            return v
        raise SpecError('%s %r must be "#rrggbb" / "#rrggbbaa" or one of %s' % (where, v, ', '.join(sorted(COLORS))))
    if kind == 'src':
        return _check_src(where, v)
    if kind in ('vec2', 'vec4'):
        n = 2 if kind == 'vec2' else 4
        if not isinstance(v, (list, tuple)) or len(v) != n or not all(_is_num(x) for x in v):
            raise SpecError('%s must be a list of %d numbers' % (where, n))
        return list(v)
    if kind == 'id':
        if not isinstance(v, str) or not re.match(ID_RE, v):
            raise SpecError('%s %r must be lower-case letters / digits / _ (starting with a letter, <= 32 chars)' % (where, v))
        return v
    if kind == 'anchor':
        if isinstance(v, str) and v in ANCHORS:
            return v
        if isinstance(v, (list, tuple)) and len(v) == 2 and all(_is_num(x) and 0 <= x <= 1 for x in v):
            return list(v)
        raise SpecError('%s must be one of %s or [x, y] in 0..1' % (where, ', '.join(sorted(ANCHORS))))
    if kind == 'event':
        if v is None:
            return None
        if not isinstance(v, str) or not re.match(EVENT_RE, v):
            raise SpecError('%s %r must be the name of a method of the screen class (lower-case letters / digits / _)' % (where, v))
        return v
    if kind == 'options':
        if not isinstance(v, (list, tuple)) or not v:
            raise SpecError('%s must be a non-empty list' % where)
        out = []
        for i, o in enumerate(v):
            if isinstance(o, dict):
                if set(o) - {'value', 'text'} or 'text' not in o:
                    raise SpecError('%s[%d] must be {"value": ..., "text": ...}' % (where, i))
                out.append({'value': _check_value('%s[%d].value' % (where, i), 'any', o.get('value', i)),
                            'text': _check_text('%s[%d].text' % (where, i), o['text'])})
            else:
                out.append({'value': i, 'text': _check_text('%s[%d]' % (where, i), o)})
        return out
    if kind == 'tabs':
        if not isinstance(v, (list, tuple)) or not v:
            raise SpecError('%s must be a non-empty list of {"text": ..., "children": [...]}' % where)
        out = []
        for i, t in enumerate(v):
            if not isinstance(t, dict) or 'text' not in t or set(t) - {'text', 'children'}:
                raise SpecError('%s[%d] must be {"text": ..., "children": [...]}' % (where, i))
            out.append({'text': _check_text('%s[%d].text' % (where, i), t['text']),
                        'children': _check_children('%s[%d].children' % (where, i), t.get('children') or [])})
        return out
    if kind == 'children':
        return _check_children(where, v)
    if kind == 'widget':
        return check_widget(v, where)
    if kind.startswith('enum:'):
        lOpts = kind[5:].split('|')
        if v not in lOpts:
            raise SpecError('%s %r must be one of %s' % (where, v, ', '.join(lOpts)))
        return v
    raise SpecError('%s: unknown kind %s' % (where, kind))


def _check_children(where, v):
    if not isinstance(v, (list, tuple)):
        raise SpecError('%s must be a list of widgets' % where)
    return [check_widget(c, '%s[%d]' % (where, i)) for i, c in enumerate(v)]


def check_widget(node, where='layout'):
    """校验一棵控件树并返回规范化的副本（dict：type + 给出的参数）。"""
    if not isinstance(node, dict) or 'type' not in node:
        raise SpecError('%s must be a widget (made with ui.panel / ui.text / ...)' % where)
    sType = node['type']
    if sType not in WIDGETS:
        raise SpecError('%s: unknown widget type %r' % (where, sType))
    dParams = dict(COMMON)
    dParams.update(WIDGETS[sType])
    out = {'type': sType}
    for k in sorted(node):
        if k == 'type':
            continue
        if k not in dParams:
            raise SpecError('%s (%s): unknown parameter %r; allowed: %s' % (where, sType, k, ', '.join(sorted(dParams))))
        sWhere = '%s.%s' % (where, k)
        if node[k] is None and dParams[k] not in ('src', 'color', 'event', 'any'):
            continue
        out[k] = _check_value(sWhere, dParams[k], node[k])
    if sType == 'repeat':
        if 'items' not in out or 'template' not in out or is_binding(out['items']):
            raise SpecError('%s: repeat needs items="<data key of a list>" and template=<widget>' % where)
        if out['template']['type'] == 'repeat':
            raise SpecError('%s: the template of a repeat cannot be another repeat' % where)
    if sType == 'input' and isinstance(out.get('max_len'), int) and not 1 <= out['max_len'] <= MAX_INPUT:
        raise SpecError('%s.max_len must be 1..%d' % (where, MAX_INPUT))
    if isinstance(out.get('alpha'), (int, float)) and not 0 <= out['alpha'] <= 1:
        raise SpecError('%s.alpha must be 0..1' % where)
    return out


def widget(sType, **kw):
    """ui.<控件>(...) 的实现：只留下给出的参数（None 也留，校验时去掉）。"""
    if sType in ALIASES:
        sBase, dPre = ALIASES[sType]
        d = dict(dPre)
        d.update(kw)
        return widget(sBase, **d)
    if sType not in WIDGETS:
        raise SpecError('unknown widget type %r' % sType)
    out = {'type': sType}
    for k, v in kw.items():
        if v is not None:
            out[k] = v
    return check_widget(out, sType)


WIDGET_FUNCS = tuple(sorted(list(WIDGETS) + list(ALIASES)))


def check_screen(sId, dMeta, layout, defaults=None, where=None):
    """一个 @ui.screen 的规范化描述（client.json 的 ui.screens 一项，不含 mod 前缀）。"""
    where = where or 'screen %s' % sId
    if not isinstance(sId, str) or not re.match(ID_RE, sId):
        raise SpecError('%s: id must be lower-case letters / digits / _ (starting with a letter, <= 32 chars)' % where)
    for k in dMeta:
        if k not in SCREEN_PARAMS:
            raise SpecError('%s: unknown parameter %r; allowed: %s' % (where, k, ', '.join(SCREEN_PARAMS)))
    bModal = dMeta.get('modal', True)
    if not isinstance(bModal, bool):
        raise SpecError('%s: modal must be True / False' % where)
    fDim = dMeta.get('dim', 0.6 if bModal else 0.0)
    if not _is_num(fDim) or not 0 <= fDim <= 1:
        raise SpecError('%s: dim must be 0..1' % where)
    bEsc = dMeta.get('esc_close', True)
    bDeath = dMeta.get('close_on_death', True)
    iLayer = dMeta.get('layer', 0)
    if not isinstance(bEsc, bool) or not isinstance(bDeath, bool):
        raise SpecError('%s: esc_close / close_on_death must be True / False' % where)
    if isinstance(iLayer, bool) or not isinstance(iLayer, int) or not 0 <= iLayer <= 9:
        raise SpecError('%s: layer must be an integer 0..9' % where)
    sOnError = dMeta.get('on_error', 'close')
    if sOnError not in ON_ERROR:
        raise SpecError('%s: on_error must be "close" (default) or "keep"' % where)
    if layout is None:
        raise SpecError('%s: the class must define layout = ui.<widget>(...)' % where)
    dLayout = check_widget(layout, '%s.layout' % where)
    if defaults is not None and not isinstance(defaults, dict):
        raise SpecError('%s: defaults must be a dict' % where)
    try:
        json.dumps(defaults or {})
    except (TypeError, ValueError):
        raise SpecError('%s: defaults must contain only JSON values (str / number / bool / list / dict)' % where)
    out = {'id': sId, 'modal': bModal, 'dim': fDim, 'esc_close': bEsc and bModal, 'close_on_death': bDeath, 'layer': iLayer,
           'layout': dLayout, 'defaults': dict(defaults or {})}
    if sOnError != 'close':
        out['on_error'] = sOnError    # 缺省值不写进描述：没写 on_error 的界面，布局哈希与以前的构建相同
    out['hash'] = layout_hash(out)
    return out


def layout_hash(dScreen):
    d = dict((k, v) for k, v in dScreen.items() if k != 'hash')
    s = json.dumps(d, sort_keys=True, separators=(',', ':'), ensure_ascii=True)
    return '%08x' % (zlib.crc32(s.encode('utf-8')) & 0xffffffff)


def walk(node):
    """深度优先遍历一棵规范化的控件树（含 repeat 模板、页签内容）。"""
    yield node
    for c in node.get('children') or []:
        for x in walk(c):
            yield x
    if node.get('template'):
        for x in walk(node['template']):
            yield x
    for t in node.get('tabs') or []:
        for c in t['children']:
            for x in walk(c):
                yield x


EVENT_KEYS = ('on_click', 'on_change', 'on_submit', 'on_end')


def events(layout):
    out = set()
    for n in walk(layout):
        for k in EVENT_KEYS:
            if isinstance(n.get(k), str):
                out.add(n[k])
    return out


def refs(obj):
    """一个值（控件树 / 数据）里出现的 game: / mod: 字面引用。"""
    out = set()
    if isinstance(obj, str):
        if (obj.startswith('game:') or obj.startswith('mod:')) and not is_binding(obj):
            out.add(obj)
    elif isinstance(obj, dict):
        for v in obj.values():
            out |= refs(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            out |= refs(v)
    return out


# ---- 通道编码（逻辑层用；加载器有对应的 C# 实现）----
def pack_event_bytes(data):
    """字节串 -> [魔数, 字节数, 15 位一字...]（客户端 -> 逻辑层的 lstKey）。"""
    if len(data) > MAX_EVENT_BYTES:
        raise SpecError('event too large: %d bytes > %d' % (len(data), MAX_EVENT_BYTES))
    words = [EVENT_MAGIC, len(data)]
    acc = 0
    nbits = 0
    for b in bytearray(data):
        acc = (acc << 8) | b
        nbits += 8
        while nbits >= EVENT_BITS:
            nbits -= EVENT_BITS
            words.append((acc >> nbits) & 0x7fff)
            acc &= (1 << nbits) - 1
    if nbits:
        words.append((acc << (EVENT_BITS - nbits)) & 0x7fff)
    return words


def unpack_event_bytes(words):
    """pack_event_bytes 的逆；不是本平台的事件返回 None。"""
    words = [int(w) & 0xffff for w in words]
    if len(words) < 2 or words[0] != EVENT_MAGIC:
        return None
    n = words[1]
    out = bytearray()
    acc = 0
    nbits = 0
    for w in words[2:]:
        acc = (acc << EVENT_BITS) | (w & 0x7fff)
        nbits += EVENT_BITS
        while nbits >= 8 and len(out) < n:
            nbits -= 8
            out.append((acc >> nbits) & 0xff)
            acc &= (1 << nbits) - 1
    if len(out) != n:
        return None
    return bytes(out)
