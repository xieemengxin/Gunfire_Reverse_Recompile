# 在旧版 GameAssembly.dll 里找"谁调用了某个方法"（只认直接 call/jmp rel32）。用法: client_xrefs.py <方法全名>...
import bisect, os, pickle, struct, sys
import numpy as np
R = '/Users/caoguangpei/个人空间/04 Gunfire/reverse_bin'
funcs, meta = pickle.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'build', 'script_map.pkl'), 'rb'))
addrs = sorted(funcs); byname = {}
for a, n in funcs.items(): byname.setdefault(n, []).append(a)
d = open(R + '/GameAssembly.dll', 'rb').read()
pe = struct.unpack_from('<I', d, 0x3c)[0]; ns = struct.unpack_from('<H', d, pe + 6)[0]; opt = pe + 24
secs = [struct.unpack_from('<8sIIII', d, opt + 240 + i * 40) for i in range(ns)]
code = [(va, np.frombuffer(d, dtype=np.uint8, count=rs, offset=ro)) for n_, vs, va, rs, ro in secs if rs and ro and (n_.startswith(b'.text') or n_.startswith(b'il2cpp'))]
for target_name in sys.argv[1:]:
    targets = set(byname.get(target_name, []))
    print('==', target_name, [hex(t) for t in targets])
    callers = {}
    for va, buf in code:
     for opcode in (0xE8, 0xE9):
        pos = np.nonzero(buf[:-5] == opcode)[0]
        rel = (buf[pos + 1].astype(np.int64) | (buf[pos + 2].astype(np.int64) << 8) | (buf[pos + 3].astype(np.int64) << 16) | (buf[pos + 4].astype(np.int64) << 24))
        rel = np.where(rel >= 2**31, rel - 2**32, rel)
        dest = pos + va + 5 + rel
        for t in targets:
            for p in pos[dest == t]:
                rva = int(p) + va
                f = addrs[bisect.bisect_right(addrs, rva) - 1]
                callers[funcs[f]] = callers.get(funcs[f], 0) + 1
    for n, c in sorted(callers.items()): print('   %d  %s' % (c, n))
