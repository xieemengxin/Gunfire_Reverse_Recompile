#!/usr/bin/env python3.6
"""pycdc 语义回归样例：每个 .py 都是一类曾经还原错的结构。

流程（每个样例）：标准 CPython 3.6 编译 -> pycdc 反编译 -> 再编译 -> 用
tools/pyc_semantic_diff.py 比对两份字节码。全部语义一致才算通过。语义一致但
co_firstlineno / co_lnotab 不同的标 LINES（pycdc 没把语句放回原行），单独统计。

比 tools/pycdc_roundtrip_check.py 的全量回归（2 万多个文件、几分钟）快得多，
改 pycdc 之后先跑这个；新修一类 bug 时把最小复现加进来。

用法：
    python3.6 tools/pycdc_samples/run.py            # 全部
    python3.6 tools/pycdc_samples/run.py chain val  # 指定样例
    python3.6 tools/pycdc_samples/run.py -v chain   # 同时打印反编译源码

样例与对应的 bug（详见 docs/pycdc_fixes.md 第七节）：
    rot       a, b = b, a 被拆成两句赋值（ROT_TWO / ROT_THREE）
    chain     链式比较 a < b < c 被拆成 and、中间操作数求值两次
    plain     while <cond>: 被还原成 while True + continue（死循环）
    back      循环内 if 块延伸到循环末尾时被提前关闭
    back2     for-else、else: continue、while True 里的 if/else break
    andc      多个 not 条件的 and 链
    val       and/or 作为值（x = a or b）还原成 if: pass
    notor     not (a or b) 及其作为值/条件
    val2      值表达式与三元表达式、推导式、lambda 混用
    comp      推导式里的 not 条件、多个 if 子句
    tern      else 分支里的三元表达式被当成 elif
    creg      多操作数条件（a and (b or c)、not r or r.x > 3 and r.y）
    annot     函数注解 def f(a: int) -> str 丢失
    forelse   for-else 的 else 子句整段丢失
    elifx     else 里 if 之后还有语句，被错误折叠成 elif
    elify     elif 链里的嵌套 if/else
    elifloop  if 体以内层循环结尾的 elif 链、for-else: continue
    nterm     三元表达式嵌套在真值分支里
    paren     (a + b)[0]、(f or g)(x) 等后缀运算的括号
    thread    peephole 穿透跳转后的 continue 级联、try 里的 if/else、嵌套 if/else
    elifend   循环体末尾的 if(内含 if/else)/elif：跳过 elif 的跳转被穿透到循环头
    elsecont  循环里 else 分支以 continue 结尾，continue 丢失
    elifnest  循环里 if(内含 if/else)/elif/else：外层 elif 被拆成独立 if
    deepelif  elif 分支里多层嵌套 if
    extarg    大函数里跳转需要 EXTENDED_ARG，peephole 只穿透了一部分跳转，elif 挂错层
    orterm    if a or b: 体内含三元表达式（防止 extarg 的修复误伤条件合并）
    clamp2    空 elif 里的嵌套 if 也要截断到父块结束位置
    clamp3    合并出的 not (a or b) 条件块也要截断到父块结束位置（否则栈上残留三元值）
    exret     except X as e: 编译器自动生成的 try/finally 清理代码被原样输出
    valmix    值上下文 p and (b or a) or ...：同向 or-pop 被 peephole 串跳，嵌套错位
    orand     if a or b and c: 体的第一句又是 if，多余的跳转让整个条件识别失败
    excont    循环末尾 try/except 的处理块正常结束被当成 continue（应为 CONTINUE_LOOP）
    exif      except 里 if ...: return 之后的语句被挪进 try 的 else
    misc1     {None: v} 被打印成 {**v}；global 之后 from m import g 被拆成 g = g；del 闭包变量
    deadjmp   continue 后面不可达的跳转被当成第二个 continue，外层 if 提前结束
    misc2     try 里的三元表达式留下一条栈历史，except 块继承脏栈
    raiseret  if 里 raise 之后的死代码被挪到外层，遮住后面的语句
    nterm2    return 里的嵌套三元（跳转被换成 RETURN_VALUE）；range() 参数里的三元链
    fset      x in {a, b} 被折叠成 frozenset 常量，输出成 frozenset({...}) 调用
    forelse2  if 里 for-else 的 else 以 continue 结尾，被当成 if 的 else
    contelse  elif 分支以 continue 结尾，后面的 else 分支被挪到整个 if 之后
    forelif   if 分支以 for-else 结尾、后接 elif（SETUP_LOOP 目标被穿透）
    elifelse  循环末尾 elif 链里的 elif 带 else：跳过 else 的跳转被穿透回循环头
    augtry    self.x += 1 在栈上残留 self，后面 except 块开头多出裸的 self
    with      try 包 with 包 for：空的 for-else 被 with 的 POP_BLOCK 弹出，pycdc 崩溃
    tryelse   try/except/else 的 else 丢失；except 里第一句 d = None 被当成 as d
    tryelse2  if 里的 try/except/else 结束后栈错位；None.__new__ 误报
    exempty   循环末尾裸 except: pass 被丢（try 没有 except，语法错误）
    kwun      f(a, k=v, **x) 被打印成 f(a, **{'k': v, **x})；{**(a or b)} 缺括号
    chainas   a = b = None 被拆成两句赋值
    ifpass    if a: pass / elif b: 被打印成 if a and b:
    iftry     if 分支以 try/except 结尾时 else 丢失（try 的出口跳转被穿透）
    retnone   显式写的结尾 return None 被删（行号表对不上）；类体以 pass 结尾时不能补 return
    loopelif  循环体末尾的 if/elif 链被还原成 if ...: continue；单行 def f(): pass；lambda 换行
    ternret   return a if c else b 被还原成 if c: return a / return b（行号表区分）
    deadtail  以各分支都 return 的 if/else 结尾的函数省略了 else（丢掉结尾的死代码 return None）
    notgrp    not (a or b) 被展开成 not a and not b；嵌套 if not b 被并成 a and not b
              （语义一致但编回去字节码不同，3.6 里这几种写法的字节码一一对应）
    tryfin    try/finally 的 try 体以 try/except 开头、后面还有语句时，外层 finally 整个丢失
    andelse   循环里 `elif a: (if b: X)` / `else: continue` 被并成 `elif a and b: X`（语义不同）
    keepins   return 之后还留在字节码里的语句被整段丢弃；`else: pass`、raise 之后的 else 丢失
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
PYCDC = os.path.join(ROOT, 'pycdc', 'build', 'pycdc')
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import py_compile                       # noqa: E402
import pyc_semantic_diff as SD          # noqa: E402


def check(name, workdir, verbose):
    src = os.path.join(HERE, name + '.py')
    orig = os.path.join(workdir, name + '.pyc')
    dec = os.path.join(workdir, name + '_dec.py')
    rec = os.path.join(workdir, name + '_dec.pyc')
    py_compile.compile(src, cfile=orig, doraise=True)
    out = subprocess.run([PYCDC, orig], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    text = out.stdout.decode('utf-8', 'replace')
    with open(dec, 'w', encoding='utf-8') as fh:
        fh.write(text)
    if verbose:
        print(text)
    try:
        py_compile.compile(dec, cfile=rec, doraise=True)
    except py_compile.PyCompileError as ex:
        return 'RECOMPILE FAIL: %s' % str(ex).splitlines()[-1]
    bad = []
    lines = []
    for path, a, b in SD.pair_walk(SD.load(orig), SD.load(rec)):
        msgs = SD.compare_code(a, b)
        if msgs:
            bad.append('%s: %s' % (path, msgs[0]))
        elif (a.co_firstlineno, a.co_lnotab) != (b.co_firstlineno, b.co_lnotab):
            lines.append(path)
    warn = [l for l in out.stderr.decode('utf-8', 'replace').splitlines() if l.strip()]
    if bad:
        return 'DIFF ' + '; '.join(bad[:3])
    if warn:
        return 'WARN ' + warn[0]
    if lines:
        # 逻辑一致但行号表不同：pycdc 没把语句放回原行（不算失败，单独统计）
        return 'LINES ' + ', '.join(lines[:3])
    return None


def main():
    args = sys.argv[1:]
    verbose = '-v' in args
    names = [a for a in args if not a.startswith('-')]
    if not names:
        names = sorted(f[:-3] for f in os.listdir(HERE)
                       if f.endswith('.py') and f != 'run.py')
    import tempfile
    workdir = tempfile.mkdtemp(prefix='pycdc_samples_')
    failed = 0
    line_diff = 0
    for n in names:
        res = check(n, workdir, verbose)
        print('%-10s %s' % (n, 'ok' if res is None else res))
        if res is not None and res.startswith('LINES '):
            line_diff += 1
        else:
            failed += res is not None
    print('\n%d / %d 通过（其中行号表一致 %d）' % (len(names) - failed, len(names),
                                         len(names) - failed - line_diff))
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
