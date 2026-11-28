# 用旧版 GameAssembly.dll + script.json 列出某个方法里的调用序列。用法: calls.py <方法全名>...
import json, pickle, os, struct, sys, bisect
import capstone
R = '/Users/caoguangpei/个人空间/04 Gunfire/reverse_bin'
CACHE = os.path.join(os.path.dirname(__file__), 'build', 'script_map.pkl')
if os.path.exists(CACHE):
    funcs, meta = pickle.load(open(CACHE, 'rb'))
else:
    j = json.load(open(R + '/script.json'))
    funcs = {m['Address']: m['Name'] for m in j['ScriptMethod']}
    meta = {}
    for key in ('ScriptString', 'ScriptMetadata', 'ScriptMetadataMethod'):
        for m in j.get(key, []):
            meta[m['Address']] = (m.get('Value') or m.get('Name') or '')[:80]
    pickle.dump((funcs, meta), open(CACHE, 'wb'))
addrs = sorted(funcs)
byname = {v: k for k, v in funcs.items()}
d = open(R + '/GameAssembly.dll', 'rb').read()
pe = struct.unpack_from('<I', d, 0x3c)[0]; ns = struct.unpack_from('<H', d, pe + 6)[0]; opt = pe + 24
secs = [struct.unpack_from('<8sIIII', d, opt + 240 + i * 40) for i in range(ns)]
def off(rva):
    for n, vs, va, rs, ro in secs:
        if va <= rva < va + max(vs, rs): return rva - va + ro
md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64); md.detail = True
for name in sys.argv[1:]:
    rva = byname[name]; end = addrs[bisect.bisect_right(addrs, rva)]
    print('==', name, hex(rva), end - rva, 'bytes')
    for ins in md.disasm(d[off(rva):off(rva) + (end - rva)], rva):
        if ins.mnemonic in ('call', 'jmp') and ins.operands and ins.operands[0].type == capstone.x86.X86_OP_IMM:
            t = ins.operands[0].imm
            if t in funcs: print('  %-5s %s' % (ins.mnemonic, funcs[t]))
        else:
            for op in ins.operands:
                if op.type == capstone.x86.X86_OP_MEM and op.mem.base == capstone.x86.X86_REG_RIP:
                    t = ins.address + ins.size + op.mem.disp
                    if t in meta: print('        ref  %s' % meta[t])
