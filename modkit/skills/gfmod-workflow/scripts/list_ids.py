#!/usr/bin/env python3
"""列出 mod 已占用的编号，并查跨 mod 重号（开发机工具，静态读声明，不执行 mod 代码）。

用法：
  list_ids.py [<mod 目录>...] [--modkit <modkit 目录>] [--free <类型> [--count N]]
不给 mod 目录时扫 <modkit>/examples/ 下全部示例。
  --free weapon|skill|monster_skill|hero|monster|passive|state|level|map：在该类型的号段里找 N 个所有给出的 mod 都没用、
  游戏也没占的空号（技能 / 状态另查 SDK 的游戏占用清单 game_skill_sids.json / game_state_sids.json）。
号段以 SDK 常量为准（gfmod_sdk.build / effects / skillspec），本脚本直接导入它们。
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def load_sdk(modkit):
    sys.path.insert(0, os.path.join(modkit, "sdk"))
    from gfmod_sdk import build as B, effects as E
    from gfmod_sdk.extract import read_declarations
    return B, E, read_declarations


def kind_of(d):
    k = d["kind"]
    if k == "skill" and (d.get("meta") or {}).get("host") == "monster":
        return "monster_skill"
    if k == "skill" and d.get("host") == "monster":
        return "monster_skill"
    if k in ("awaken", "grade"):
        return "passive"
    if k == "game_map":
        return "map"
    return k


def scan(mod_dir, read_declarations):
    out = []
    logic = os.path.join(mod_dir, "logic")
    for root, _, files in os.walk(logic):
        for f in sorted(files):
            if f.endswith(".py"):
                for d in read_declarations(os.path.join(root, f)):
                    sid = d.get("sid", d.get("id"))
                    if isinstance(sid, (int, str)) and not isinstance(sid, bool):
                        out.append((kind_of(d), sid, os.path.relpath(os.path.join(root, f), mod_dir), d.get("lineno")))
    return out


def ranges(B, E):
    return {
        "weapon": B.WEAPON_SID_RANGE, "skill": B.SKILL_SID_RANGE, "attack": B.ATTACK_SID_RANGE,
        "monster_skill": B.MONSTER_SKILL_SID_RANGE, "hero": B.HERO_SID_RANGE, "monster": B.MONSTER_SID_RANGE,
        "passive": E.PASSIVE_SID_RANGE, "state": E.STATE_SID_RANGE, "level": B.LEVEL_ID_RANGE, "map": B.MAP_ID_RANGE,
    }


def game_taken(modkit, kind):
    name = {"skill": "game_skill_sids.json", "monster_skill": "game_skill_sids.json", "passive": "game_skill_sids.json",
            "state": "game_state_sids.json"}.get(kind)
    if not name:
        return set()
    with open(os.path.join(modkit, "sdk", "gfmod_sdk", "data", name), encoding="utf-8") as f:
        data = json.load(f)
    out = set()
    for lo, hi in data.get("skill_ranges") or data.get("state_ranges") or ():
        out.update(range(lo, hi + 1))
    return out


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("mods", nargs="*")
    p.add_argument("--modkit", default=os.environ.get("GFMOD_MODKIT") or os.path.normpath(os.path.join(HERE, "..", "..", "..")))
    p.add_argument("--free")
    p.add_argument("--count", type=int, default=5)
    a = p.parse_args(argv)
    B, E, read_declarations = load_sdk(a.modkit)
    mods = a.mods or sorted(os.path.join(a.modkit, "examples", n) for n in os.listdir(os.path.join(a.modkit, "examples"))
                            if os.path.isfile(os.path.join(a.modkit, "examples", n, "mod.json")))
    used = {}
    for m in mods:
        for kind, sid, path, line in scan(m, read_declarations):
            used.setdefault((kind if kind != "attack" else "skill", sid), []).append("%s:%s:%s" % (os.path.basename(m.rstrip("/")), path, line))
    R = ranges(B, E)
    if a.free:
        if a.free not in R:
            print("类型只能是：%s" % ", ".join(sorted(k for k in R if k != "attack")), file=sys.stderr)
            return 2
        lo, hi = R[a.free]
        taken = game_taken(a.modkit, a.free) | {s for (k, s) in used if k == a.free}
        free = [s for s in range(lo, hi + 1) if s not in taken][:a.count]
        print("%s 号段 %d–%d 的空号：%s" % (a.free, lo, hi, ", ".join(map(str, free))))
        return 0
    dup = 0
    for (kind, sid), where in sorted(used.items(), key=lambda kv: (kv[0][0], str(kv[0][1]).rjust(12))):
        lo, hi = R.get(kind, (None, None))
        flag = "" if lo is None or not isinstance(sid, int) or lo <= sid <= hi else "  !! 超出号段 %d–%d" % (lo, hi)
        if len(where) > 1:
            flag += "  !! 重号"
            dup += 1
        print("%-13s %-8s %s%s" % (kind, sid, "; ".join(where), flag))
    return 1 if dup else 0


if __name__ == "__main__":
    sys.exit(main())
