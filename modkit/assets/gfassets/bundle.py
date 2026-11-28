"""资源包读取：去 50 字节前缀 + 标准 UnityFS（LZ4/LZ4HC 分块）。

两种读法：
- open_bundle(path)：整包读入，交给 UnityPy，返回 Environment（导出用）。
- read_bundle_info(path)：轻量读法，只读包头 + 块目录 + 前几个数据块，
  解出 CAB 序列化文件的元数据与 AssetBundle 对象（container、依赖包名）。
  网络盘上大包不必整包读取；任何一步不适用时自动回退到整包读取。
"""
from __future__ import annotations

import io
import struct
from typing import Callable, Dict, List, Optional

PREFIX_LEN = 50
PREFIX_MAGIC = bytes.fromhex("7c6d7972277a73783f")  # 9 字节固定魔数
UNITYFS = b"UnityFS"


class BundleFormatError(ValueError):
    """文件不是 “50 字节前缀 + UnityFS” 的资源包。"""


def check_prefix(head: bytes) -> None:
    """校验文件开头（至少 57 字节）：前 9 字节魔数 + 偏移 50 处的 UnityFS。"""
    if len(head) < PREFIX_LEN + len(UNITYFS):
        raise BundleFormatError("文件过短（%d 字节），不是资源包" % len(head))
    if head[: len(PREFIX_MAGIC)] != PREFIX_MAGIC:
        raise BundleFormatError(
            "前缀魔数不符：期望 %s，实际 %s" % (PREFIX_MAGIC.hex(), head[: len(PREFIX_MAGIC)].hex())
        )
    if head[PREFIX_LEN : PREFIX_LEN + len(UNITYFS)] != UNITYFS:
        raise BundleFormatError("偏移 %d 处不是 UnityFS 标记" % PREFIX_LEN)


def strip_prefix(data: bytes) -> bytes:
    """校验并去掉 50 字节前缀，返回标准 UnityFS 字节。"""
    check_prefix(data[: PREFIX_LEN + len(UNITYFS)])
    return data[PREFIX_LEN:]


def open_bundle(path):
    """整包读入并交给 UnityPy，返回 UnityPy 环境对象。"""
    import UnityPy

    with open(path, "rb") as f:
        data = f.read()
    try:
        return UnityPy.load(strip_prefix(data))
    except BundleFormatError as e:
        raise BundleFormatError("%s: %s" % (path, e)) from None


# ---------------------------------------------------------------- 轻量读取

def _cstr(d: bytes, i: int):
    j = d.index(b"\0", i)
    return d[i:j].decode("utf-8", "replace"), j + 1


class UnityFSHead:
    """UnityFS 头 + 块目录（blocks info）。"""

    def __init__(self, raw: bytes):
        """raw：去掉前缀后的包开头，必须包含完整块目录，否则抛 NeedMore。"""
        sig, i = _cstr(raw, 0)
        if sig != "UnityFS":
            raise BundleFormatError("不是 UnityFS: %r" % sig)
        self.format_version, = struct.unpack_from(">I", raw, i)
        i += 4
        self.unity_version, i = _cstr(raw, i)
        self.unity_revision, i = _cstr(raw, i)
        self.size, self.comp_info_size, self.uncomp_info_size, self.flags = struct.unpack_from(">qIII", raw, i)
        i += 20
        if self.format_version >= 7:
            i = (i + 15) & ~15
        if self.flags & 0x80:  # 块目录在文件末尾，这条轻量路径不处理
            raise NotImplementedError("blocks info at end")
        if len(raw) < i + self.comp_info_size:
            raise NeedMore(i + self.comp_info_size)
        info = _decompress(raw[i : i + self.comp_info_size], self.flags & 0x3F, self.uncomp_info_size)
        i += self.comp_info_size
        self.data_start = i  # 数据块在去前缀后文件中的起点
        p = 16  # 跳过 hash
        n, = struct.unpack_from(">i", info, p)
        p += 4
        self.blocks = []  # (uncompressed, compressed, flags)
        for _ in range(n):
            self.blocks.append(struct.unpack_from(">IIH", info, p))
            p += 10
        m, = struct.unpack_from(">i", info, p)
        p += 4
        self.nodes = []  # (offset, size, flags, path)
        for _ in range(m):
            off, sz, fl = struct.unpack_from(">qqI", info, p)
            p += 20
            name, p = _cstr(info, p)
            self.nodes.append((off, sz, fl, name))


class NeedMore(Exception):
    def __init__(self, need: int):
        self.need = need


def _decompress(data: bytes, mode: int, usize: int) -> bytes:
    if mode == 0:
        return data
    if mode in (2, 3):
        import lz4.block

        return lz4.block.decompress(data, uncompressed_size=usize)
    raise NotImplementedError("compression %d" % mode)


def parse_container_object(tree: dict) -> dict:
    """从 AssetBundle 对象的 typetree 字典取出 container、依赖包名。"""
    return {
        "ab_name": tree.get("m_AssetBundleName") or tree.get("m_Name") or "",
        "container": [c[0] for c in tree.get("m_Container", [])],
        "deps": list(tree.get("m_Dependencies", [])),
    }


def _info_from_env(env) -> dict:
    out = None
    for o in env.objects:
        if o.type.name == "AssetBundle":
            out = parse_container_object(o.read_typetree())
            break
    cabs = [k for k in env.cabs if not k.lower().endswith((".ress", ".resource"))]
    if out is None:
        out = {"ab_name": "", "container": [], "deps": []}
    out["cabs"] = cabs
    return out


def _full_info(path) -> dict:
    info = _info_from_env(open_bundle(path))
    info["mode"] = "full"
    return info


def read_bundle_info(path, max_prefix_blocks: int = 64) -> dict:
    """轻量读取：返回 {ab_name, container, deps, cabs, mode, bytes_read}。

    只读包头、块目录与前若干数据块（够覆盖序列化文件元数据与 AssetBundle 对象即停）。
    不适用时（非 LZ4、块目录在末尾、AssetBundle 对象落在很后面）回退整包读取。
    """
    from UnityPy.files.SerializedFile import SerializedFile
    from UnityPy.streams import EndianBinaryReader

    with open(path, "rb") as f:
        raw = f.read(PREFIX_LEN + 65536)
        check_prefix(raw[: PREFIX_LEN + len(UNITYFS)])
        read_total = len(raw)
        try:
            while True:
                try:
                    head = UnityFSHead(raw[PREFIX_LEN:])
                    break
                except NeedMore as nm:
                    f.seek(0)
                    raw = f.read(PREFIX_LEN + nm.need + 16)
                    read_total = len(raw)
            mode = head.flags & 0x3F
            if mode not in (0, 2, 3) or not head.nodes:
                raise NotImplementedError("compression")
            node0 = head.nodes[0]
            cabs = [n[3] for n in head.nodes if not n[3].endswith((".resS", ".resource"))]
            # 逐步增加数据块
            want = 2
            while True:
                want = min(want, len(head.blocks))
                # 读 [data_start, data_start + 前 want 块压缩长度)
                need_end = PREFIX_LEN + head.data_start + sum(b[1] for b in head.blocks[:want])
                if need_end > len(raw):
                    f.seek(len(raw))
                    raw += f.read(need_end - len(raw))
                    read_total = len(raw)
                pos = PREFIX_LEN + head.data_start
                parts = []
                for us, cs, fl in head.blocks[:want]:
                    parts.append(_decompress(raw[pos : pos + cs], fl & 0x3F, us))
                    pos += cs
                stream = b"".join(parts)[node0[0] : node0[0] + node0[1]]
                ok = False
                try:
                    sf = SerializedFile(EndianBinaryReader(stream))
                    for o in sf.objects.values():
                        if o.type.name == "AssetBundle":
                            end = o.byte_start + o.byte_size  # byte_start 已含 data_offset
                            if end <= len(stream):
                                info = parse_container_object(o.read_typetree())
                                ok = True
                            break
                except Exception:
                    ok = False
                if ok:
                    info["cabs"] = cabs
                    info["mode"] = "partial"
                    info["bytes_read"] = read_total
                    return info
                if want >= len(head.blocks) or want >= max_prefix_blocks:
                    raise NotImplementedError("AssetBundle object too far")
                want *= 2
        except NotImplementedError:
            pass
    info = _full_info(path)
    info["bytes_read"] = -1
    return info


def read_container(path) -> List[str]:
    """只取这个包里的 container 资源路径列表（原样，如 assets/res/.../1002.prefab）。"""
    return read_bundle_info(path)["container"]
