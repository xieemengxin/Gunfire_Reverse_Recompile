"""只用标准库读 .NET 程序集的元数据（ECMA-335 §II.24）：PE / CLI 头、元数据流、全部元数据表的行、#Strings / #US / #Blob 堆、方法体的 IL。
给 C# 插件的检查用（程序集名、混淆检测）；服务端审核也可以直接复用这个文件（不依赖 SDK 的其它部分）。"""
import struct

# 编码索引：名字 -> (目标表列表, 标记位数)；None 表示该标记值未用
CODED = {
    "TypeDefOrRef": ([0x02, 0x01, 0x1B], 2),
    "HasConstant": ([0x04, 0x08, 0x17], 2),
    "HasCustomAttribute": ([0x06, 0x04, 0x01, 0x02, 0x08, 0x09, 0x0A, 0x00, 0x0E, 0x17, 0x14, 0x11, 0x1A, 0x1B, 0x20, 0x23,
                            0x26, 0x27, 0x28, 0x2A, 0x2C, 0x2B], 5),
    "HasFieldMarshal": ([0x04, 0x08], 1),
    "HasDeclSecurity": ([0x02, 0x06, 0x20], 2),
    "MemberRefParent": ([0x02, 0x01, 0x1A, 0x06, 0x1B], 3),
    "HasSemantics": ([0x14, 0x17], 1),
    "MethodDefOrRef": ([0x06, 0x0A], 1),
    "MemberForwarded": ([0x04, 0x06], 1),
    "Implementation": ([0x26, 0x23, 0x27], 2),
    "CustomAttributeType": ([None, None, 0x06, 0x0A, None], 3),
    "ResolutionScope": ([0x00, 0x1A, 0x23, 0x01], 2),
    "TypeOrMethodDef": ([0x02, 0x06], 1),
}

# 表 -> (名字, 列)。列：u2 / u4 / str / guid / blob / ("t", 表号) / ("c", 编码索引名)
TABLES = {
    0x00: ("Module", ["u2", "str", "guid", "guid", "guid"]),
    0x01: ("TypeRef", [("c", "ResolutionScope"), "str", "str"]),
    0x02: ("TypeDef", ["u4", "str", "str", ("c", "TypeDefOrRef"), ("t", 0x04), ("t", 0x06)]),
    0x03: ("FieldPtr", [("t", 0x04)]),
    0x04: ("Field", ["u2", "str", "blob"]),
    0x05: ("MethodPtr", [("t", 0x06)]),
    0x06: ("MethodDef", ["u4", "u2", "u2", "str", "blob", ("t", 0x08)]),
    0x07: ("ParamPtr", [("t", 0x08)]),
    0x08: ("Param", ["u2", "u2", "str"]),
    0x09: ("InterfaceImpl", [("t", 0x02), ("c", "TypeDefOrRef")]),
    0x0A: ("MemberRef", [("c", "MemberRefParent"), "str", "blob"]),
    0x0B: ("Constant", ["u2", ("c", "HasConstant"), "blob"]),
    0x0C: ("CustomAttribute", [("c", "HasCustomAttribute"), ("c", "CustomAttributeType"), "blob"]),
    0x0D: ("FieldMarshal", [("c", "HasFieldMarshal"), "blob"]),
    0x0E: ("DeclSecurity", ["u2", ("c", "HasDeclSecurity"), "blob"]),
    0x0F: ("ClassLayout", ["u2", "u4", ("t", 0x02)]),
    0x10: ("FieldLayout", ["u4", ("t", 0x04)]),
    0x11: ("StandAloneSig", ["blob"]),
    0x12: ("EventMap", [("t", 0x02), ("t", 0x14)]),
    0x13: ("EventPtr", [("t", 0x14)]),
    0x14: ("Event", ["u2", "str", ("c", "TypeDefOrRef")]),
    0x15: ("PropertyMap", [("t", 0x02), ("t", 0x17)]),
    0x16: ("PropertyPtr", [("t", 0x17)]),
    0x17: ("Property", ["u2", "str", "blob"]),
    0x18: ("MethodSemantics", ["u2", ("t", 0x06), ("c", "HasSemantics")]),
    0x19: ("MethodImpl", [("t", 0x02), ("c", "MethodDefOrRef"), ("c", "MethodDefOrRef")]),
    0x1A: ("ModuleRef", ["str"]),
    0x1B: ("TypeSpec", ["blob"]),
    0x1C: ("ImplMap", ["u2", ("c", "MemberForwarded"), "str", ("t", 0x1A)]),
    0x1D: ("FieldRVA", ["u4", ("t", 0x04)]),
    0x1E: ("EncLog", ["u4", "u4"]),
    0x1F: ("EncMap", ["u4"]),
    0x20: ("Assembly", ["u4", "u2", "u2", "u2", "u2", "u4", "blob", "str", "str"]),
    0x21: ("AssemblyProcessor", ["u4"]),
    0x22: ("AssemblyOS", ["u4", "u4", "u4"]),
    0x23: ("AssemblyRef", ["u2", "u2", "u2", "u2", "u4", "blob", "str", "str", "blob"]),
    0x24: ("AssemblyRefProcessor", ["u4", ("t", 0x23)]),
    0x25: ("AssemblyRefOS", ["u4", "u4", "u4", ("t", 0x23)]),
    0x26: ("File", ["u4", "str", "blob"]),
    0x27: ("ExportedType", ["u4", "u4", "str", "str", ("c", "Implementation")]),
    0x28: ("ManifestResource", ["u4", "u4", "str", ("c", "Implementation")]),
    0x29: ("NestedClass", [("t", 0x02), ("t", 0x02)]),
    0x2A: ("GenericParam", ["u2", "u2", ("c", "TypeOrMethodDef"), "str"]),
    0x2B: ("MethodSpec", [("c", "MethodDefOrRef"), "blob"]),
    0x2C: ("GenericParamConstraint", [("t", 0x2A), ("c", "TypeDefOrRef")]),
}
BY_NAME = {v[0]: k for k, v in TABLES.items()}


class MetadataError(ValueError):
    pass


class Metadata(object):
    """m = Metadata(bytes)；m.rows("TypeDef") -> [行(列值列表)]；m.string(i)；m.blob(i)；m.user_strings()；m.method_il(rva)。"""

    def __init__(self, data):
        self.data = data
        try:
            self._parse()
        except (struct.error, IndexError, KeyError) as e:
            raise MetadataError("元数据无法解析: %s" % e)

    # ---- PE / 流 ----
    def _parse(self):
        d = self.data
        if d[:2] != b"MZ":
            raise MetadataError("不是 PE 文件")
        pe = struct.unpack_from("<I", d, 0x3C)[0]
        if d[pe:pe + 4] != b"PE\0\0":
            raise MetadataError("不是 PE 文件")
        nsec = struct.unpack_from("<H", d, pe + 6)[0]
        optsz = struct.unpack_from("<H", d, pe + 20)[0]
        opt = pe + 24
        magic = struct.unpack_from("<H", d, opt)[0]
        dd = opt + (96 if magic == 0x10B else 112)
        cli_rva, _ = struct.unpack_from("<II", d, dd + 14 * 8)
        if cli_rva == 0:
            raise MetadataError("没有 CLI 头（不是 .NET 程序集）")
        self.sections = []
        for i in range(nsec):
            s = opt + optsz + i * 40
            vsize, vaddr, rsize, raddr = struct.unpack_from("<IIII", d, s + 8)
            self.sections.append((vaddr, max(vsize, rsize), raddr))
        cli = self.off(cli_rva)
        meta_rva, meta_size = struct.unpack_from("<II", d, cli + 8)
        meta = self.off(meta_rva)
        if d[meta:meta + 4] != b"BSJB":
            raise MetadataError("元数据签名不对")
        vlen = struct.unpack_from("<I", d, meta + 12)[0]
        p = meta + 16 + vlen + 2
        nstreams = struct.unpack_from("<H", d, p)[0]
        p += 2
        self.stream_names = []
        self.streams = {}
        for _ in range(nstreams):
            o, size = struct.unpack_from("<II", d, p)
            p += 8
            e = d.index(b"\0", p)
            name = d[p:e].decode("ascii", "replace")
            p = (e + 4) & ~3
            self.stream_names.append(name)
            self.streams.setdefault(name, (meta + o, size))
        tbl = self.streams.get("#~") or self.streams.get("#-")
        if tbl is None:
            raise MetadataError("没有元数据表流")
        t = tbl[0]
        heap = d[t + 6]
        self.valid = struct.unpack_from("<Q", d, t + 8)[0]
        q = t + 24
        self.counts = {}
        for i in range(64):
            if self.valid >> i & 1:
                self.counts[i] = struct.unpack_from("<I", d, q)[0]
                q += 4
        if heap & 0x40:
            q += 4
        self.str_w = 4 if heap & 1 else 2
        self.guid_w = 4 if heap & 2 else 2
        self.blob_w = 4 if heap & 4 else 2
        self.tables = {}
        for i in sorted(self.counts):
            if i not in TABLES:
                raise MetadataError("未知的元数据表 0x%02X" % i)
            cols = TABLES[i][1]
            widths = [self._width(c) for c in cols]
            rows = []
            for _ in range(self.counts[i]):
                row = []
                for w in widths:
                    row.append(struct.unpack_from("<H" if w == 2 else "<I", d, q)[0])
                    q += w
                rows.append(row)
            self.tables[i] = rows

    def off(self, rva):
        for vaddr, size, raddr in self.sections:
            if vaddr <= rva < vaddr + size:
                return rva - vaddr + raddr
        raise MetadataError("RVA 0x%X 不在任何节里" % rva)

    def _width(self, col):
        if col == "u2":
            return 2
        if col == "u4":
            return 4
        if col == "str":
            return self.str_w
        if col == "guid":
            return self.guid_w
        if col == "blob":
            return self.blob_w
        kind, ref = col
        if kind == "t":
            return 2 if self.counts.get(ref, 0) < 0x10000 else 4
        targets, bits = CODED[ref]
        n = max([self.counts.get(x, 0) for x in targets if x is not None] or [0])
        return 2 if n < (1 << (16 - bits)) else 4

    # ---- 读取 ----
    def rows(self, table):
        return self.tables.get(BY_NAME[table] if isinstance(table, str) else table, [])

    def string(self, idx):
        start, size = self.streams["#Strings"]
        if idx >= size:
            raise MetadataError("字符串索引 %d 越界（堆 %d 字节）" % (idx, size))
        p = start + idx
        e = self.data.index(b"\0", p)
        return self.data[p:e].decode("utf-8", "replace")

    def blob(self, idx):
        start, size = self.streams.get("#Blob", (0, 0))
        if idx >= max(size, 1):
            raise MetadataError("blob 索引越界")
        p = start + idx
        n, k = _compressed(self.data, p)
        return self.data[p + k:p + k + n]

    def user_strings(self):
        """#US 堆里的全部字符串（UTF-16）。"""
        start, size = self.streams.get("#US", (0, 0))
        out = []
        p = start + 1
        end = start + size
        while p < end:
            n, k = _compressed(self.data, p)
            if n == 0:
                p += k
                continue
            raw = self.data[p + k:p + k + n - 1] if n % 2 == 1 else self.data[p + k:p + k + n]
            out.append(raw.decode("utf-16-le", "replace"))
            p += k + n
        return out

    def decode_coded(self, name, value):
        targets, bits = CODED[name]
        tag = value & ((1 << bits) - 1)
        return (targets[tag] if tag < len(targets) else None), value >> bits

    def assembly_name(self):
        rows = self.rows("Assembly")
        if not rows:
            raise MetadataError("没有 Assembly 行（是模块不是程序集）")
        return self.string(rows[0][7])

    def type_full_names(self):
        out = []
        for row in self.rows("TypeDef"):
            ns, name = self.string(row[2]), self.string(row[1])
            out.append((ns + "." + name) if ns else name)
        return out

    def typeref_full_names(self):
        out = []
        for row in self.rows("TypeRef"):
            ns, name = self.string(row[2]), self.string(row[1])
            out.append((ns + "." + name) if ns else name)
        return out

    def assembly_refs(self):
        """引用的程序集：[(简单名, (主, 次, 生成, 修订))]。"""
        return [(self.string(r[6]), (r[0], r[1], r[2], r[3])) for r in self.rows("AssemblyRef")]

    def _typeref_assembly(self, index, depth=0):
        """TypeRef 第 index 行（0 起）所在的程序集名（嵌套类型沿外层走）；不是程序集引用返回 None。"""
        rows = self.rows("TypeRef")
        if index < 0 or index >= len(rows) or depth > 16:
            return None
        table, i = self.decode_coded("ResolutionScope", rows[index][0])
        if table == 0x23 and 0 < i <= len(self.rows("AssemblyRef")):
            return self.string(self.rows("AssemblyRef")[i - 1][6])
        if table == 0x01:
            return self._typeref_assembly(i - 1, depth + 1)
        return None

    def member_refs_of(self, assembly):
        """引用了某个程序集的哪些类型与成员：{"命名空间.类型", "命名空间.类型::成员"}（成员来自 MemberRef，父是那个程序集的 TypeRef）。"""
        names = self.typeref_full_names()
        out = set()
        for i in range(len(names)):
            if self._typeref_assembly(i) == assembly:
                out.add(names[i])
        for row in self.rows("MemberRef"):
            table, i = self.decode_coded("MemberRefParent", row[0])
            if table == 0x01 and 0 < i <= len(names) and self._typeref_assembly(i - 1) == assembly:
                out.add("%s::%s" % (names[i - 1], self.string(row[1])))
        return out

    def methods_of_type(self, index):
        """TypeDef 第 index 行（0 起）的方法行号范围（0 起，左闭右开）。"""
        tds = self.rows("TypeDef")
        nm = len(self.rows("MethodDef"))
        start = tds[index][5] - 1
        end = tds[index + 1][5] - 1 if index + 1 < len(tds) else nm
        return max(0, start), max(0, min(end, nm))

    def method_il(self, rva):
        """方法体的 IL 字节（rva 为 0 返回 None）。"""
        if not rva:
            return None
        p = self.off(rva)
        b = self.data[p]
        if b & 0x3 == 0x2:                 # tiny
            return self.data[p + 1:p + 1 + (b >> 2)]
        size = struct.unpack_from("<I", self.data, p + 4)[0]
        hdr = (struct.unpack_from("<H", self.data, p)[0] >> 12) * 4
        return self.data[p + hdr:p + hdr + size]


def _compressed(d, p):
    b = d[p]
    if b & 0x80 == 0:
        return b, 1
    if b & 0xC0 == 0x80:
        return ((b & 0x3F) << 8) | d[p + 1], 2
    return ((b & 0x1F) << 24) | (d[p + 1] << 16) | (d[p + 2] << 8) | d[p + 3], 4


# ---- IL 操作码：长度（不含操作码本身）；switch 特殊处理 ----
_OP1 = {}
for _op in range(0x100):
    _OP1[_op] = 0
for _op in (0x0E, 0x0F, 0x10, 0x11, 0x12, 0x13, 0x1F, 0x2B, 0x2C, 0x2D, 0x2E, 0x2F, 0x30, 0x31, 0x32, 0x33, 0x34, 0x35, 0x36, 0x37, 0xDE):
    _OP1[_op] = 1
for _op in (0x20, 0x22, 0x27, 0x28, 0x29, 0x38, 0x39, 0x3A, 0x3B, 0x3C, 0x3D, 0x3E, 0x3F, 0x40, 0x41, 0x42, 0x43, 0x44,
            0x6F, 0x70, 0x71, 0x72, 0x73, 0x74, 0x75, 0x79, 0x7B, 0x7C, 0x7D, 0x7E, 0x7F, 0x80, 0x81, 0x8C, 0x8D, 0x8F,
            0xA3, 0xA4, 0xA5, 0xC2, 0xC6, 0xD0, 0xDD):
    _OP1[_op] = 4
for _op in (0x21, 0x23):
    _OP1[_op] = 8
_OP2 = {0x06: 4, 0x07: 4, 0x09: 2, 0x0A: 2, 0x0B: 2, 0x0C: 2, 0x0D: 2, 0x0E: 2, 0x12: 1, 0x15: 4, 0x16: 4, 0x19: 1, 0x1C: 4, 0x1D: 0}


def opcodes(il):
    """逐条产出 (操作码, 位置)；两字节操作码记成 0xFE00 | 第二字节。解不下去时停止。"""
    i, n = 0, len(il)
    while i < n:
        op = il[i]
        at = i
        i += 1
        if op == 0xFE:
            if i >= n:
                return
            op2 = il[i]
            i += 1 + _OP2.get(op2, 0)
            yield 0xFE00 | op2, at
            continue
        if op == 0x45:                      # switch：n 个 4 字节目标
            if i + 4 > n:
                return
            cnt = struct.unpack_from("<I", il, i)[0]
            i += 4 + 4 * cnt
            yield op, at
            continue
        i += _OP1[op]
        yield op, at
