"""打 FLS0 包（mdataN 同格式）：把若干 `<资源名> -> 字节` 打成一个新包，供逻辑层的资源包表引用。
包格式与加解密细节在 tools/fls0_repack.py，这里只是复用它的 Fls0 类。
条目名 = name_hash(资源名.upper())；navmesh/pxsc/hidepos/flynav 是明文，json/txt 才有 XOR（这里按扩展名自动处理）。
"""
import sys
import tempfile
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "tools"))
import fls0_repack as _f  # noqa: E402
from namehash_pure import name_hash  # noqa: E402,F401


def entry_hash(resource):
    return name_hash(resource.upper())


def pack(entries):
    """entries: {资源名: bytes}，如 {'9999001.map3dnavmesh': b'...'}。返回 FLS0 包字节。"""
    pkg = _f.Fls0()
    for name, data in entries.items():
        h = entry_hash(name)
        blob = _f.fls0_xor(data, h) if _f.is_text_resource(name) else data
        pkg.put(h, blob)
    return pkg.build()


def unpack(blob, names=()):
    """返回 {hash: 明文字节}；names 里给的资源名会把对应 hash 换成名字。"""
    with tempfile.NamedTemporaryFile(suffix=".fls") as tf:
        tf.write(blob)
        tf.flush()
        pkg = _f.Fls0(Path(tf.name))
    known = {entry_hash(n): n for n in names}
    out = {}
    for e in pkg.entries:
        h = e["hash"]
        name = known.get(h, h)
        data = e["data"]
        if name != h and _f.is_text_resource(name):
            data = _f.fls0_xor(data, h)
        out[name] = data
    return out
