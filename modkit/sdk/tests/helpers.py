import json
import os

GUN = '''from gfmod import weapon

@weapon(sid=%d, template=1002, name={"SimpleCN": "n", "English": "N"}, desc={"SimpleCN": "d"},
        fire={0: {"skill": 9002, "trigger": "TRIGGER_AUTO"}}, stats={"Att": 20000, "AttSpeed": 300})
class G%d:
    pass
'''


# 最小的英雄声明参数：展示位（别的 mod 的技能号，构建期不核对）与模型目录（hero_model_files；资源包核对在测试里换成桩或 None）
HERO_ARGS = 'slots={"Career": 9998, "Throw": 9997}, model="assets/p"'


def hero_model_files():
    model = {"format": 1, "kind": "hero", "bundles": [{"file": "arms.bundle", "prefabs": {"hand": "p_hand"}},
                                                        {"file": "body.bundle", "prefabs": {"teammate": "p_tm"}}],
             "hand": {"states": ["Hidden"], "default": "Hidden"}}
    return {"assets/p/model.json": json.dumps(model), "assets/p/arms.bundle": "A", "assets/p/body.bundle": "B"}


def fake_compile(py, pyc, dfile):
    os.makedirs(os.path.dirname(pyc), exist_ok=True)
    with open(pyc, "w") as f:
        f.write(dfile)


def make_mod(root, mod_id="example_gun", files=None, meta=None):
    root.mkdir(parents=True, exist_ok=True)
    m = {"id": mod_id, "name": "示例", "version": "0.1.0", "requires": []}
    m.update(meta or {})
    (root / "mod.json").write_text(json.dumps(m), encoding="utf-8")
    for rel, text in (files if files is not None else {"logic/guns.py": GUN % (1901, 1)}).items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    return root
