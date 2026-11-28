"""从原生库二进制里找出嵌入的 FileDescriptorProto 并还原成 .proto 文本。

用法: python3 extract_proto.py <dll> <out_dir>
描述符以序列化形式（0x0a, len(name), name.proto ...）存放在 .rdata；
我们从每个 ".proto" 名字处向后逐步尝试解析，取能被 protobuf 完整解析且最长的一段。
"""
import re, sys, os
from google.protobuf import descriptor_pb2 as dp

LABEL = {1: 'optional', 2: 'required', 3: 'repeated'}
TYPE = {1:'double',2:'float',3:'int64',4:'uint64',5:'int32',6:'fixed64',7:'fixed32',8:'bool',
        9:'string',10:'group',11:'message',12:'bytes',13:'uint32',14:'enum',15:'sfixed32',
        16:'sfixed64',17:'sint32',18:'sint64'}


def find_descriptors(b):
    out = {}
    for m in re.finditer(rb'\x0a[\x04-\x60][A-Za-z0-9_./]{3,95}\.proto', b):
        s = m.start()
        if b[s + 1] != len(m.group()) - 2:
            continue
        best = None
        for n in range(len(m.group()), 20000):
            fd = dp.FileDescriptorProto()
            try:
                fd.ParseFromString(b[s:s + n])
            except Exception:
                continue
            if fd.name and fd.SerializeToString() == b[s:s + n]:
                best = (n, fd)
        if best:
            out[best[1].name] = (s, best[0], best[1])
    return out


def tname(f):
    if f.type in (11, 14):
        return f.type_name.lstrip('.')
    return TYPE[f.type]


def render(fd):
    L = []
    L.append('syntax = "%s";' % (fd.syntax or 'proto2'))
    if fd.package:
        L.append('package %s;' % fd.package)
    for d in fd.dependency:
        L.append('import "%s";' % d)
    def msg(m, ind):
        p = '  ' * ind
        L.append('%smessage %s {' % (p, m.name))
        for e in m.enum_type:
            enum(e, ind + 1)
        for n in m.nested_type:
            msg(n, ind + 1)
        for f in m.field:
            opt = ''
            if f.HasField('default_value'):
                opt = ' [default = %s]' % f.default_value
            if f.HasField('options') and f.options.packed:
                opt = ' [packed = true]'
            L.append('%s  %s %s %s = %d%s;' % (p, LABEL[f.label], tname(f), f.name, f.number, opt))
        L.append(p + '}')
    def enum(e, ind):
        p = '  ' * ind
        L.append('%senum %s {' % (p, e.name))
        for v in e.value:
            L.append('%s  %s = %d;' % (p, v.name, v.number))
        L.append(p + '}')
    for e in fd.enum_type:
        enum(e, 0)
    for m in fd.message_type:
        msg(m, 0)
    return '\n'.join(L) + '\n'


if __name__ == '__main__':
    dll, outd = sys.argv[1:3]
    os.makedirs(outd, exist_ok=True)
    for name, (off, n, fd) in find_descriptors(open(dll, 'rb').read()).items():
        if name.startswith('google/'):
            continue
        print(name, hex(off), n)
        open(os.path.join(outd, name), 'w').write('// 自 %s 偏移 0x%x 的嵌入描述符还原（确认，非推断）\n' % (os.path.basename(dll), off) + render(fd))
        open(os.path.join(outd, name + '.desc'), 'wb').write(fd.SerializeToString())
