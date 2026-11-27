#!/usr/bin/env python3
"""语义等价比对：把两个 pyc 的 code object 归一化后逐个比对。

为什么需要它：`pycdc_roundtrip_check.py` 报的「bytecode diff」里混着两类东西 ——

  1. 真正的逻辑差异（反编译错了）—— 必须为 0
  2. peephole 状态差异 —— CPython 3.6 的 peephole 有两个「整段放弃」条件，
     任一触发，整个 code object 原样不动（常量不折叠、`not` 不并进跳转、
     死代码不删……）：
       * lnotab 里出现 255（某一行生成了 >=255 字节的字节码）
       * 跳转重定位后需要比原来更多的 EXTENDED_ARG（peephole.c 的 instrsize 守卫）
     前者取决于源码怎么换行（游戏的导表代码常把大字典写在一行，pycdc 会拆成多行），
     后者取决于跳转距离。所以原版和重编版谁被优化了、谁没有，基本是随机的。

第 2 类掩盖第 1 类，导致「diff 不为 0」变成没法用的信号。这里把第 2 类消掉，
剩下的就是必须解释清楚的真差异。

归一化（每一步都是语义保持的）：
  * 强制优化到底：两边都喂给 CPython 3.6 自己的 `PyCode_Optimize`（ctypes 调用），
    事先给每条跳转垫满 EXTENDED_ARG、lnotab 传空，两个放弃条件都不会触发。
    peephole 的每个变换本身就是语义等价的，所以两边优化后一致 => 原始两边等价。
  * 抽掉 EXTENDED_ARG；跳转目标换算成「目标指令的序号」
  * 跳到无条件跳转 -> 直接跳终点；JUMP_IF_*_OR_POP 跳到同向 POP_JUMP_* -> 换成后者
    （peephole 也做这两条，但同样受 instrsize 守卫影响，这里再兜一次）
  * JUMP_FORWARD / JUMP_ABSOLUTE 统一成「无条件跳到序号 N」
  * `UNARY_NOT; POP_JUMP_IF_X t` 折成反向的 `POP_JUMP_IF_<not X> t`（见 _fold_not_jumps）
  * 删掉执行不到的指令（例如 `if x: continue` 后面 else 留下的死跳转、函数尾部
    永远到不了的 `return None`），以及跳到下一条的空跳转
  * LOAD_CONST 按值比较（不是按常量表下标）；装 code object 时只比名字；集合常量
    （`x in {a, b}` 折出的 frozenset）按元素排序后比较 —— 两份 pyc 里元素的存储
    顺序可以不同，字符串 hash 又随进程随机，repr 顺序不可比

嵌套的 code object 按「在父函数里被 LOAD_CONST 的顺序」配对（见 pair_walk），
不受常量去重和常量表顺序影响。

比对的字段：归一化后的指令流、参数名（关键字传参要用）、函数 docstring、
闭包变量、签名/flags。**不比**常量表顺序、names 表顺序、co_stacksize ——
这三个只跟 peephole 做没做、源码排版有关，语义由指令流里的值/名字决定。

用法：
    python3.6 tools/pyc_semantic_diff.py A.pyc B.pyc
退出码 0 = 语义一致。需要 Python 3.6（读 3.6 marshal、调 3.6 的 peephole）。
"""
import ctypes
import dis
import marshal
import opcode
import sys
import types

JUMP_OR_POP = {'JUMP_IF_FALSE_OR_POP': 'POP_JUMP_IF_FALSE',
               'JUMP_IF_TRUE_OR_POP': 'POP_JUMP_IF_TRUE'}
# 无条件跳转：跳到它等于跳到它的目标
UNCOND = ('JUMP_ABSOLUTE', 'JUMP_FORWARD')

CO_NEWLOCALS = 0x0002
CO_VARARGS = 0x0004
CO_VARKEYWORDS = 0x0008


def load(path):
    with open(path, 'rb') as fh:
        fh.read(12)
        return marshal.load(fh)


def walk(co, path='<m>', out=None):
    if out is None:
        out = []
    out.append((path, co))
    n = 0
    for c in co.co_consts:
        if hasattr(c, 'co_code'):
            walk(c, '%s/%s#%d' % (path, c.co_name, n), out)
            n += 1
    return out


def _loaded_code(co):
    """按指令顺序列出被 LOAD_CONST 装载的 code object（同一个可能出现多次）。"""
    return [i.argval for i in dis.get_instructions(co)
            if i.opname == 'LOAD_CONST' and hasattr(i.argval, 'co_code')]


def pair_walk(A, B, path='<m>', seen=None):
    """把两边的 code object 按「在父函数里被装载的顺序」递归配对。

    不按常量表下标配对：CPython 会把**完全相同**的常量去重（code object 的相等
    比较包含行号），原版里写在同一行的两个相同 lambda 只占一个常量、被装载两次，
    pycdc 换行输出后就变成两个。按装载顺序配对与这种去重无关。
    装载个数不同的话父函数的指令流本身就不同，已经会被报出来。
    """
    if seen is None:
        seen = set()
    key = (id(A), id(B))
    if key in seen:
        return
    seen.add(key)
    yield path, A, B
    la, lb = _loaded_code(A), _loaded_code(B)
    names = {}
    for a, b in zip(la, lb):
        k = names.get(a.co_name, 0)
        names[a.co_name] = k + 1
        for item in pair_walk(a, b, '%s/%s#%d' % (path, a.co_name, k), seen):
            yield item


# ---------------------------------------------------------------- 强制 peephole

_EXT = opcode.opmap['EXTENDED_ARG']
_JREL, _JABS = set(opcode.hasjrel), set(opcode.hasjabs)
_JUMP_UNITS = 4      # 每条跳转垫到 4 个 code unit（3 个 EXTENDED_ARG），够 32 位目标
_optimize = None


def _peephole():
    global _optimize
    if _optimize is None:
        if sys.version_info[:2] != (3, 6):
            raise RuntimeError('需要 Python 3.6（要调用 3.6 的 PyCode_Optimize）')
        f = ctypes.pythonapi.PyCode_Optimize
        f.restype = ctypes.py_object
        f.argtypes = [ctypes.py_object] * 4
        _optimize = f
    return _optimize


def _units(arg):
    n = 1
    arg >>= 8
    while arg:
        n += 1
        arg >>= 8
    return n


def _decode(code):
    """-> [(op, arg, 前缀起点偏移, 指令本身偏移)]"""
    out, ext, start = [], 0, None
    for i in range(0, len(code), 2):
        op, a = code[i], code[i + 1]
        if start is None:
            start = i
        if op == _EXT:
            ext = (ext | a) << 8
            continue
        out.append((op, (ext | a) if op >= opcode.HAVE_ARGUMENT else 0, start, i))
        ext, start = 0, None
    return out


def pad_jumps(code):
    """重新编码 co_code：每条跳转固定占 _JUMP_UNITS 个 code unit，其余按最短编码。"""
    ins = _decode(code)
    at = {}
    for k, (_, _, start, real) in enumerate(ins):
        at[start] = k
        at[real] = k
    tgt = []
    for op, arg, _, real in ins:
        if op in _JABS:
            tgt.append(at[arg])
        elif op in _JREL:
            tgt.append(at[real + 2 + arg])
        else:
            tgt.append(None)
    sizes = [_JUMP_UNITS if t is not None
             else (_units(a) if op >= opcode.HAVE_ARGUMENT else 1)
             for (op, a, _, _), t in zip(ins, tgt)]
    offs, cur = [], 0
    for s in sizes:
        offs.append(cur)
        cur += 2 * s
    out = bytearray()
    for k, (op, arg, _, _) in enumerate(ins):
        if tgt[k] is not None:
            arg = offs[tgt[k]] if op in _JABS else offs[tgt[k]] - (offs[k] + 2 * sizes[k])
        parts = [(arg >> (8 * j)) & 0xFF for j in range(sizes[k])][::-1]
        for b in parts[:-1]:
            out += bytes([_EXT, b])
        out += bytes([op, parts[-1] if op >= opcode.HAVE_ARGUMENT else 0])
    return bytes(out)


def full_optimize(co):
    """用 3.6 自己的 peephole 把 co 优化到底（绕开两个整段放弃条件）。"""
    consts = list(co.co_consts)
    code = co.co_code
    for _ in range(3):              # 嵌套常量可能要多轮才折干净，跑到不动点
        new = _peephole()(pad_jumps(code), consts, co.co_names, b'')
        if new == code:
            break
        code = new
    return types.CodeType(co.co_argcount, co.co_kwonlyargcount, co.co_nlocals,
                          co.co_stacksize, co.co_flags, code, tuple(consts),
                          co.co_names, co.co_varnames, co.co_filename, co.co_name,
                          co.co_firstlineno, b'', co.co_freevars, co.co_cellvars)


# ---------------------------------------------------------------- 归一化

def _const_key(v):
    """常量的比较键。集合常量（`x in {a, b}` 折叠出的 frozenset）按元素排序：
    两份 pyc 里元素的存储顺序可能不同，字符串 hash 又随进程随机，repr 顺序不可比。"""
    if isinstance(v, (frozenset, set)):
        return '%s:{%s}' % (type(v).__name__, ', '.join(sorted(_const_key(e) for e in v)))
    if isinstance(v, tuple):
        return 'tuple:(%s)' % ', '.join(_const_key(e) for e in v)
    return '%s:%r' % (type(v).__name__, v)


def normalize(co, optimize=True):
    """指令流 -> [(opname, arg)]。optimize=False 只做编码层面的归一化。"""
    if optimize:
        co = full_optimize(co)
    raw = list(dis.get_instructions(co))
    ins = [i for i in raw if i.opname != 'EXTENDED_ARG']
    # 跳转目标可能落在 EXTENDED_ARG 上（它是目标指令的前缀），
    # 所以每个字节偏移都要映射到「其后第一条真指令」的序号。
    idx = {}
    n = -1
    for x in raw:
        if x.opname != 'EXTENDED_ARG':
            n += 1
            idx[x.offset] = n
        else:
            idx[x.offset] = n + 1
    isjump = lambda x: x.opcode in dis.hasjabs or x.opcode in dis.hasjrel

    out = []
    for x in ins:
        if isjump(x):
            out.append([x.opname, idx.get(x.argval, x.argval)])
        elif x.opname == 'LOAD_CONST' and hasattr(x.argval, 'co_code'):
            out.append(['LOAD_CONST', '<code %s>' % x.argval.co_name])
        elif x.opname == 'LOAD_CONST':
            # repr 区分 1 / 1.0 / True、0.0 / -0.0；再带上类型防 repr 撞车
            out.append(['LOAD_CONST', _const_key(x.argval)])
        else:
            out.append([x.opname, x.argrepr])

    # 迭代到不动点（上界防环）：
    #   a) 跳到无条件跳转 -> 直接跳它的终点
    #   b) JUMP_IF_*_OR_POP 跳到同向 POP_JUMP_* -> 换成那个 POP_JUMP_*
    for _ in range(len(out) + 1):
        changed = False
        for e in out:
            op, arg = e
            if not isinstance(arg, int) or not (0 <= arg < len(out)):
                continue
            top, targ = out[arg]
            if top in UNCOND and isinstance(targ, int) and targ != arg:
                e[1] = targ
                changed = True
            elif op in JUMP_OR_POP and top == JUMP_OR_POP[op] and isinstance(targ, int):
                e[0], e[1] = top, targ
                changed = True
        if not changed:
            break
    for e in out:
        if e[0] in UNCOND:
            e[0] = 'JUMP'
    return [tuple(e) for e in _prune(_fold_not_jumps(out))]


_FLIP = {'POP_JUMP_IF_TRUE': 'POP_JUMP_IF_FALSE', 'POP_JUMP_IF_FALSE': 'POP_JUMP_IF_TRUE'}
_NEG_CMP = {'not in': 'in', 'is not': 'is'}


def _fold_not_jumps(out):
    """UNARY_NOT; POP_JUMP_IF_X t  ->  POP_JUMP_IF_<not X> t。

    两者对栈和控制流的效果完全相同（都弹出 x、按 x 的真值跳转、只调一次真值判断）。
    3.6 的 peephole 只折 `UNARY_NOT; POP_JUMP_IF_FALSE` 这一个方向，所以同一个条件
    写成 `not (a and b)` 还是 `not a or not b`、或者 peephole 当时有没有轮到它，都会
    留下不同的残余。要求那条跳转本身不是任何跳转的目标（否则从别处跳来的值没有取反）。
    UNARY_NOT 后面跟 JUMP_IF_*_OR_POP 不等价（留在栈上的值不同），不动。
    """
    targeted = set(a for op, a in out if isinstance(a, int) and _is_target_op(op))
    # `a not in b` 就是 `not (a in b)`（is not 同理）：紧跟 POP_JUMP 时换成肯定形式
    # 加反向跳转。peephole 会把 `COMPARE_OP in; UNARY_NOT` 折成 `not in`，所以
    # `not (x in d)` 与 `x in d` 配反向跳转是同一个测试的两种残余。
    for i in range(len(out) - 1):
        if out[i][0] == 'COMPARE_OP' and out[i][1] in _NEG_CMP \
                and out[i + 1][0] in _FLIP and (i + 1) not in targeted:
            out[i] = ['COMPARE_OP', _NEG_CMP[out[i][1]]]
            out[i + 1] = [_FLIP[out[i + 1][0]], out[i + 1][1]]
    drop = set()
    for i in range(len(out) - 1):
        if out[i][0] == 'UNARY_NOT' and out[i + 1][0] in _FLIP and (i + 1) not in targeted \
                and i not in drop:
            out[i] = [_FLIP[out[i + 1][0]], out[i + 1][1]]
            drop.add(i + 1)
    if not drop:
        return out
    n = len(out)
    remap, nxt = [0] * (n + 1), n - len(drop)
    remap[n] = nxt
    for i in range(n - 1, -1, -1):
        if i not in drop:
            nxt -= 1
        remap[i] = nxt
    new = []
    for i, (op, a) in enumerate(out):
        if i in drop:
            continue
        if isinstance(a, int) and _is_target_op(op):
            a = remap[a]
        new.append([op, a])
    return new


# 执行完不会落到下一条的指令
_NO_FALLTHROUGH = {'JUMP', 'RETURN_VALUE', 'RAISE_VARARGS', 'BREAK_LOOP', 'CONTINUE_LOOP'}


def _prune(out):
    """删掉执行不到的指令和「跳到下一条」的空跳转，迭代到不动点。

    都是语义保持的：不可达代码不会执行；跳到下一条等于没跳。
    可达性的边：顺序执行（除 _NO_FALLTHROUGH）+ 所有跳转/SETUP_* 的目标。
    BREAK_LOOP 的去处是外层 SETUP_LOOP 的目标，那条边已经由 SETUP_LOOP 给出。
    """
    out = [list(e) for e in out]
    while True:
        n = len(out)
        seen = [False] * n
        work = [0] if n else []
        while work:
            i = work.pop()
            if i >= n or seen[i]:
                continue
            seen[i] = True
            op, arg = out[i]
            if isinstance(arg, int) and _is_target_op(op):
                work.append(arg)
            if op not in _NO_FALLTHROUGH:
                work.append(i + 1)
        drop = [not seen[i] for i in range(n)]
        for i, (op, arg) in enumerate(out):
            if not drop[i] and op == 'JUMP' and arg == i + 1:
                drop[i] = True
        if not any(drop):
            return out
        # 被删的序号映射到其后第一条保留指令
        remap, nxt = [0] * (n + 1), sum(1 for d in drop if not d)
        remap[n] = nxt
        for i in range(n - 1, -1, -1):
            if not drop[i]:
                nxt -= 1
            remap[i] = nxt
        new = []
        for i, (op, arg) in enumerate(out):
            if drop[i]:
                continue
            if isinstance(arg, int) and _is_target_op(op):
                arg = remap[arg]
            new.append([op, arg])
        out = new


def _is_target_op(op):
    return op == 'JUMP' or op in _TARGET_OPS


_TARGET_OPS = set(dis.opname[o] for o in dis.hasjabs + dis.hasjrel)


def _params(co):
    n = co.co_argcount + co.co_kwonlyargcount
    n += bool(co.co_flags & CO_VARARGS) + bool(co.co_flags & CO_VARKEYWORDS)
    return co.co_varnames[:n]


def _docstring(co):
    """函数的 docstring 在 co_consts[0]；只在它没被 LOAD_CONST 0 引用时才算 docstring。"""
    if not (co.co_flags & CO_NEWLOCALS) or not co.co_consts:
        return None
    c0 = co.co_consts[0]
    if not isinstance(c0, str):
        return None
    if any(i.opname == 'LOAD_CONST' and i.arg == 0 for i in dis.get_instructions(co)):
        return None
    return c0


def compare_code(A, B, optimize=True):
    """-> 差异描述列表；空列表 = 语义一致。"""
    msgs = []
    sa, sb = normalize(A, optimize), normalize(B, optimize)
    if sa != sb:
        n = min(len(sa), len(sb))
        k = next((i for i in range(n) if sa[i] != sb[i]), n)
        msgs.append('指令流不同（%d vs %d 条），首处分歧 @%d: %r vs %r'
                    % (len(sa), len(sb), k,
                       sa[k] if k < len(sa) else None,
                       sb[k] if k < len(sb) else None))
    if _params(A) != _params(B):
        msgs.append('参数名不同: %r vs %r' % (_params(A), _params(B)))
    if _docstring(A) != _docstring(B):
        msgs.append('docstring 不同')
    if (A.co_freevars, A.co_cellvars) != (B.co_freevars, B.co_cellvars):
        msgs.append('闭包变量不同')
    if (A.co_argcount, A.co_kwonlyargcount, A.co_flags) != \
       (B.co_argcount, B.co_kwonlyargcount, B.co_flags):
        msgs.append('签名/flags 不同: %r vs %r' % (
            (A.co_argcount, A.co_kwonlyargcount, hex(A.co_flags)),
            (B.co_argcount, B.co_kwonlyargcount, hex(B.co_flags))))
    return msgs


def compare(pa, pb, verbose=True, optimize=True):
    a, b = load(pa), load(pb)
    bad = total = 0
    for p, A, B in pair_walk(a, b):
        total += 1
        msgs = compare_code(A, B, optimize)
        if msgs:
            bad += 1
            if verbose:
                print('\n=== %s ===' % p)
                for m in msgs:
                    print('   ' + m)

    if verbose:
        print('\n语义有差异的 code object: %d / %d' % (bad, total))
    return bad


if __name__ == '__main__':
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    if len(args) != 2:
        print(__doc__)
        sys.exit(2)
    sys.exit(1 if compare(args[0], args[1], optimize='--no-optimize' not in sys.argv) else 0)
