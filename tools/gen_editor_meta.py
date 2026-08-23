#!/usr/bin/env python3
"""从反编译源码里抽出关卡编辑器要用的元数据，输出到 level_editor_web/src/data/。

抽的东西：
  rules.json     Cond.rule  -> 常量名 / 触发器类 / 参数是否自动补前缀
  funcs.json     Action.func-> 常量名 / 处理函数（line 级 + level 级）
  classify.json  MONSTER_CLASSIFY_* -> 名字
  monsters.json  怪物 SID -> 名字（来自 GuGuMod 的 Dumps/怪物.json，可选）
  basemonster.json  BaseSID -> [MonsterSID]（w3001）
  roundmonster.json 周目/幕/分类 -> {BaseSID: 权重}
"""
import argparse
import ast
import io
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CL = os.path.join(ROOT, "decompiled_data1_full", "clientlogic")
OUT = os.path.join(ROOT, "level_editor_web", "src", "data")
DUMPS_DEFAULT = ("/Volumes/192.168.100.249/SteamLibrary/steamapps/common/"
                 "Gunfire Reborn/BepInEx/plugins/gugu-dev-GuGuMod/Dumps")


def read(*parts):
    with open(os.path.join(CL, *parts), encoding="utf-8") as fh:
        return fh.read()


def int_consts(text, prefix):
    """抓 `NAME = 123` 形式的常量。"""
    out = {}
    for m in re.finditer(r"^(%s[A-Z0-9_]*)\s*=\s*(-?\d+)\s*$" % prefix, text, re.M):
        out[m.group(1)] = int(m.group(2))
    return out


def tuple_const(text, name):
    """抓 `NAME = (A, B, C)` 里的标识符列表。"""
    m = re.search(r"^%s\s*=\s*\(([^)]*)\)" % re.escape(name), text, re.M)
    if not m:
        return []
    return [x.strip() for x in m.group(1).split(",") if x.strip()]


def dict_const(text, name):
    """抓 `name = { K: V, ... }`，返回 [(K, V)]，K/V 都是标识符。"""
    m = re.search(r"^%s\s*=\s*\{" % re.escape(name), text, re.M)
    if not m:
        return []
    i = m.end() - 1
    depth = 0
    for j in range(i, len(text)):
        if text[j] == "{":
            depth += 1
        elif text[j] == "}":
            depth -= 1
            if depth == 0:
                body = text[i + 1:j]
                break
    else:
        return []
    return re.findall(r"([A-Za-z_][A-Za-z0-9_]*)\s*:\s*([A-Za-z_][A-Za-z0-9_]*)", body)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dumps", default=DUMPS_DEFAULT, help="GuGuMod Dumps 目录（取怪物名）")
    ap.add_argument("--out", default=OUT)
    opt = ap.parse_args()
    os.makedirs(opt.out, exist_ok=True)

    def dump(name, obj):
        p = os.path.join(opt.out, name)
        with open(p, "w", encoding="utf-8") as fh:
            json.dump(obj, fh, ensure_ascii=False, indent=1, sort_keys=True)
        print("  %-20s %d 条" % (name, len(obj)))

    other = read("cl_cscommondef", "cs_other.py")
    fight = read("cl_cscommondef", "cs_fight.py")

    trig = int_consts(other, "TRIGGER_")
    trig.update(int_consts(other, "SURVIVOR_TRIGGER_"))
    spawn = int_consts(other, "SPAWN_")
    spawn.update(int_consts(other, "SPAMN_"))          # 原代码里就有这个拼写
    spawn.update(int_consts(other, "LEVEL_SPAWN_"))

    scene = set(tuple_const(other, "TRIGGER_TYPE_SCENE"))
    line = set(tuple_const(other, "TRIGGER_TYPE_LINE"))
    default = set(tuple_const(other, "TRIGGER_TYPE_DEFAULT"))

    print("[gen] 元数据 ->", opt.out)

    # --- rules ---
    rules = {}
    for src, tag in (("leveltrigger.py", "line"),):
        text = read("cl_warmgr", "levelline", src)
        for const, cls in dict_const(text, "g_RuleClass") + dict_const(text, "g_SurvivorRuleClass"):
            if const not in trig:
                continue
            argkind = ("scene" if const in scene else
                       "line" if const in line else
                       "default" if const in default else "unknown")
            rules[str(trig[const])] = {"const": const, "handler": cls, "argPrefix": argkind}
    dump("rules.json", rules)

    # --- funcs ---
    # line 级和 level 级的 func 号会撞（例如 3 既是 SPAWN_TRIGGERGOALOK
    # 又是 LEVEL_SPAWN_TRIGGERNPC），必须按作用域分开存
    funcs = {"line": {}, "level": {}}
    for src, scope in (("linespawnaction.py", "line"), ("levelspawnaction.py", "level")):
        p = os.path.join(CL, "cl_warmgr", "levelline", src)
        if not os.path.exists(p):
            continue
        text = open(p, encoding="utf-8").read()
        for const, fn in dict_const(text, "g_SpawnFunc"):
            if const not in spawn:
                continue
            funcs[scope][str(spawn[const])] = {"const": const, "handler": fn}
    print("  %-20s line %d 条 / level %d 条"
          % ("funcs.json", len(funcs["line"]), len(funcs["level"])))
    with open(os.path.join(opt.out, "funcs.json"), "w", encoding="utf-8") as fh:
        json.dump(funcs, fh, ensure_ascii=False, indent=1, sort_keys=True)

    # --- classify ---
    classify = {str(v): k.replace("MONSTER_CLASSIFY_", "")
                for k, v in int_consts(fight, "MONSTER_CLASSIFY_").items()}
    dump("classify.json", classify)

    # --- BaseSID -> [MonsterSID] ---
    wd = read("cl_wardata", "w3001", "__init__.py")
    m = re.search(r"m_BaseMonsterMap = \{", wd)
    base = {}
    if m:
        i = m.end() - 1
        depth = 0
        for j in range(i, len(wd)):
            if wd[j] == "{":
                depth += 1
            elif wd[j] == "}":
                depth -= 1
                if depth == 0:
                    break
        try:
            base = {str(k): v for k, v in ast.literal_eval(wd[i:j + 1]).items()}
        except Exception as exc:
            print("  [warn] BaseMonsterMap 解析失败:", exc)
    dump("basemonster.json", base)

    # --- 周目怪表 ---
    rc = read("cl_resmgr", "roundmonsterconfig.py")
    ns = {k: v for k, v in int_consts(fight, "MONSTER_CLASSIFY_").items()}
    body = rc.split("g_RoundMonsterConfig = ", 1)[1]
    try:
        env = dict(ns)
        exec("g_RoundMonsterConfig = " + body, env)          # 常量已注入，安全求值
        rounds = {str(r): {str(a): {str(c): v for c, v in ca.items()}
                           for a, ca in acts.items()}
                  for r, acts in env["g_RoundMonsterConfig"].items()}
    except Exception as exc:
        print("  [warn] roundmonsterconfig 解析失败:", exc)
        rounds = {}
    dump("roundmonster.json", rounds)

    # --- 关卡名 / 关卡池 / 建筑名 / NPC 名（都来自 GuGuMod 的 Dumps）---
    def load_dump(fname):
        fp = os.path.join(opt.dumps, fname)
        if not os.path.exists(fp):
            print("  [warn] 缺 %s，相关标注会退化成只显示数字" % fname)
            return None
        return json.load(io.open(fp, encoding="utf-8-sig"))

    li = load_dump("LevelInfoData.json")
    levels = {}
    if li:
        for lid, v in li.items():
            levels[str(lid)] = {
                "name": v.get("Name", ""),
                "dev": v.get("DevName", ""),
                "hide": v.get("HideLevelType", 0),
            }
    dump("levels.json", levels)

    lc = load_dump("LevelChoose.json")
    dump("levelchoose.json", lc or {})

    # Build / FightNpc 的 key 是 line json 里的 SID 字段（不是 Prefab）：
    #   initbuild[].SID = 1121  -> Build[war]["1121"].Name = 守卫目标
    #   scenenpc.npc[].SID = 1006 -> FightNpc[war]["1006"].Name = 【第二幕】通关金爵宝箱
    # 各 war 之间内容一致，合并成一张 SID -> 名字 的平表。
    def flatten_named(doc, key="Name"):
        out = {}
        for _war, table in (doc or {}).items():
            for sid, v in table.items():
                if isinstance(v, dict) and v.get(key):
                    out.setdefault(str(sid), v[key])
        return out

    dump("builds.json", flatten_named(load_dump("Build.json")))
    dump("npcs.json", flatten_named(load_dump("FightNpc.json")))

    # 房间挑战：war -> 挑战ID -> {Name, Details}。SpawnRule 里 func 11 的 param[0] 就是这个 ID。
    rc = load_dump("RoomChallenge.json")
    challenges = {}
    for _war, table in (rc or {}).items():
        for cid, v in table.items():
            if isinstance(v, dict) and v.get("Name"):
                challenges.setdefault(str(cid), {"name": v["Name"], "detail": v.get("Details", "")})
    dump("challenges.json", challenges)

    # 奖励物品：func 4 刷奖励 NPC / mapinfo.rewardpos 会引用
    rw = load_dump("Reward.json")
    rewards = {}
    for rid, v in (rw or {}).items():
        if isinstance(v, dict) and v.get("Name"):
            rewards[str(rid)] = {"name": v["Name"], "desc": v.get("Desc", "")}
    dump("rewards.json", rewards)

    # --- 怪物名 ---
    monsters = {}
    mp = os.path.join(opt.dumps, "怪物.json")
    if os.path.exists(mp):
        d = json.load(io.open(mp, encoding="utf-8-sig"))
        for war, mons in d.items():
            for sid, info in mons.items():
                cur = monsters.setdefault(sid, {"name": info.get("Name", ""),
                                                "base": info.get("DataSID"),
                                                "wars": []})
                cur["wars"].append(int(war))
        for v in monsters.values():
            v["wars"] = sorted(set(v["wars"]))
    else:
        print("  [warn] 找不到 %s，怪物名跳过（编辑器会只显示 SID）" % mp)
    dump("monsters.json", monsters)


if __name__ == "__main__":
    main()
