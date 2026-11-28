# 反汇编旧版 GameAssembly.dll 里的一个方法，标出调用目标、字符串与元数据引用、字段偏移。用法: client_disasm.py <方法全名> [最大指令数]
import bisect, os, pickle, struct, sys
import capstone
R = '/Users/caoguangpei/个人空间/04 Gunfire/reverse_bin'
funcs, meta = pickle.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'build', 'script_map.pkl'), 'rb'))
addrs = sorted(funcs); byname = {v: k for k, v in funcs.items()}
d = open(R + '/GameAssembly.dll', 'rb').read()
pe = struct.unpack_from('<I', d, 0x3c)[0]; ns = struct.unpack_from('<H', d, pe + 6)[0]; opt = pe + 24
secs = [struct.unpack_from('<8sIIII', d, opt + 240 + i * 40) for i in range(ns)]
def off(rva):
    for n, vs, va, rs, ro in secs:
        if va <= rva < va + max(vs, rs): return rva - va + ro
md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64); md.detail = True
name = sys.argv[1]; limit = int(sys.argv[2]) if len(sys.argv) > 2 else 400
rva = byname[name]; end = addrs[bisect.bisect_right(addrs, rva)]
print('==', name, hex(rva), end - rva, 'bytes')
for i, ins in enumerate(md.disasm(d[off(rva):off(rva) + (end - rva)], rva)):
    if i >= limit: break
    note = ''
    if ins.mnemonic in ('call', 'jmp') and ins.operands and ins.operands[0].type == capstone.x86.X86_OP_IMM:
        note = funcs.get(ins.operands[0].imm, '')
    for op in ins.operands:
        if op.type == capstone.x86.X86_OP_MEM and op.mem.base == capstone.x86.X86_REG_RIP:
            t = ins.address + ins.size + op.mem.disp
            if t in meta: note = 'REF ' + meta[t]
    print('%07x  %-6s %-38s %s' % (ins.address, ins.mnemonic, ins.op_str[:38], note))
