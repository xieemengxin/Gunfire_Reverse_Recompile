import argparse
import json
import os
import shutil
import sys

from .build import ID_RE, build, load_mod_json
from .errors import BuildError
from .extract import DeclarationError

_MOD_JSON = '''{
  "id": "%(id)s",
  "name": "%(id)s",
  "version": "0.1.0",
  "requires": []
}
'''

_GUNS = '''from gfmod import weapon


@weapon(sid=1901, base=1002,
        name={"SimpleCN": "试作一型", "English": "Prototype I"},
        desc={"SimpleCN": "示例武器", "English": "Example weapon"})
class Prototype1:
    m_ItemAttr = {'Att': 20000}
'''


def _fail(msg):
    print(msg, file=sys.stderr)
    return 1


def cmd_new(args):
    if not ID_RE.match(args.id):
        return _fail("错误: id 必须匹配 ^[a-z][a-z0-9_]*$: %r" % args.id)
    target = args.dir or args.id
    if os.path.exists(target) and (not os.path.isdir(target) or os.listdir(target)):
        return _fail("错误: 目录已存在且非空: %s" % target)
    os.makedirs(os.path.join(target, "logic"), exist_ok=True)
    with open(os.path.join(target, "mod.json"), "w", encoding="utf-8") as f:
        f.write(_MOD_JSON % {"id": args.id})
    with open(os.path.join(target, "logic", "guns.py"), "w", encoding="utf-8") as f:
        f.write(_GUNS)
    print("已创建 %s" % target)
    return 0


def cmd_build(args):
    src = args.src_dir
    out = args.out or os.path.join(src, "build")
    try:
        meta = build(src, out)
        with open(os.path.join(out, meta["id"], "client.json"), encoding="utf-8") as f:
            client = json.load(f)
        sids = [w["sid"] for w in client["weapons"]]
        skill_sids = [a["sid"] for a in client["attacks"]]
        patched = sorted({p["sid"] for p in client["patches"]})
    except (DeclarationError, BuildError) as e:
        return _fail(str(e))
    print("产物: %s" % os.path.join(out, meta["id"]))
    print("武器 sid: %s" % (", ".join(str(s) for s in sids) or "(无)"))
    if skill_sids:
        print("技能 sid: %s" % ", ".join(str(s) for s in skill_sids))
    if patched:
        print("修改武器 sid: %s" % ", ".join(str(s) for s in patched))
    return 0


def cmd_install(args):
    built = args.built_mod_dir
    bepinex = os.path.join(args.game_dir, "BepInEx")
    if not os.path.isdir(bepinex):
        return _fail("错误: 找不到 %s" % bepinex)
    try:
        meta = load_mod_json(built)
    except BuildError as e:
        return _fail(str(e))
    dest = os.path.join(bepinex, "mods", meta["id"])
    if os.path.exists(dest):
        shutil.rmtree(dest)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    shutil.copytree(built, dest)
    print("已安装到 %s" % dest)
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="gfmod", description="gfmod 打包工具")
    sub = p.add_subparsers(dest="cmd")
    sub.required = True
    n = sub.add_parser("new", help="生成 mod 骨架")
    n.add_argument("id")
    n.add_argument("--dir")
    n.set_defaults(fn=cmd_new)
    b = sub.add_parser("build", help="构建 mod")
    b.add_argument("src_dir", nargs="?", default=".")
    b.add_argument("-o", "--out")
    b.set_defaults(fn=cmd_build)
    i = sub.add_parser("install", help="安装到游戏目录")
    i.add_argument("built_mod_dir")
    i.add_argument("game_dir")
    i.set_defaults(fn=cmd_install)
    args = p.parse_args(argv)
    return args.fn(args)
