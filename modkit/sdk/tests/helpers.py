import json
import os

GUN = '''from gfmod import weapon

@weapon(sid=%d, base=1002, name={"SimpleCN": "n", "English": "N"}, desc={"SimpleCN": "d"})
class G%d:
    pass
'''


def fake_compile(py, pyc, dfile):
    os.makedirs(os.path.dirname(pyc), exist_ok=True)
    with open(pyc, "w") as f:
        f.write(dfile)


def make_mod(root, mod_id="example_gun", files=None, meta=None):
    root.mkdir(parents=True, exist_ok=True)
    m = {"id": mod_id, "name": "示例", "version": "0.1.0", "requires": []}
    m.update(meta or {})
    (root / "mod.json").write_text(json.dumps(m), encoding="utf-8")
    for rel, text in (files if files is not None else {"logic/guns.py": GUN % (20001, 1)}).items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    return root
