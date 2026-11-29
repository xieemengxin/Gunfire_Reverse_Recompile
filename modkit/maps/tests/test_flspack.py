import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from gfmaps import flspack


def test_roundtrip():
    ents = {'9999001.map3dnavmesh': b'\x01\x02\x03' * 100, '9999001.pxsc': b'abc', '9999001.hidepos': b'',
            'x.txt': b'{"a":1}'}
    blob = flspack.pack(ents)
    assert blob[:4] == b'0SLF'
    out = flspack.unpack(blob, list(ents))
    assert out == ents


def test_unknown_names_use_hash():
    blob = flspack.pack({'A.pxsc': b'zz'})
    out = flspack.unpack(blob)
    assert out == {flspack.entry_hash('A.pxsc'): b'zz'}
