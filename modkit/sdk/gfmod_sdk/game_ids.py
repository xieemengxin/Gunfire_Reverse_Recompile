"""游戏已占用的编号（构建期静态检查用）。

清单从反编译的逻辑层目录生成并入库（gfmod_sdk/data/game_skill_sids.json），构建时不需要游戏或反编译目录：
  * 技能号：cl_perform/load.py、cl_platformdata/pc/__init__.py、cl_platformdata/mobile/__init__.py 里的 g_PerformPath[...] 行，
    加上 cl_perform/** 与 cl_platformdata/** 下的 p<号>.py 文件（运行时 _skill.check_free 查的就是这三张表与这些模块）。
  * 状态号：cl_platformdata/pc|mobile/__init__.py 的 g_State 元组，加上 cl_platformdata/**/state/st<号>.py 文件（gfmod_sdk/data/game_state_sids.json；
    运行时 _perform.check_state_free 查的是 g_State 与 cl_state.g_StateModule）。
重新生成：python3 -m gfmod_sdk.game_ids --src <反编译目录>/clientlogic
"""
import argparse
import json
import os
import re

DATA_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "game_skill_sids.json")
PERFORM_TABLES = ("cl_perform/load.py", "cl_platformdata/pc/__init__.py", "cl_platformdata/mobile/__init__.py")
MODULE_ROOTS = ("cl_perform", "cl_platformdata")
STATE_DATA_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "game_state_sids.json")
STATE_TABLES = ("cl_platformdata/pc/__init__.py", "cl_platformdata/mobile/__init__.py")

_cache = None
_state_cache = None


def _ranges(ids):
    out = []
    for i in sorted(ids):
        if out and out[-1][1] == i - 1:
            out[-1][1] = i
        else:
            out.append([i, i])
    return out


def generate(src):
    """从反编译的 clientlogic 目录收集游戏占用的技能号。"""
    ids = set()
    for rel in PERFORM_TABLES:
        path = os.path.join(src, rel)
        if not os.path.isfile(path):
            raise FileNotFoundError("缺少 %s" % path)
        with open(path, encoding="utf-8", errors="replace") as f:
            for m in re.finditer(r"^g_PerformPath\[(\d+)\]\s*=", f.read(), re.M):
                ids.add(int(m.group(1)))
    for root in MODULE_ROOTS:
        for dirpath, _, files in os.walk(os.path.join(src, root)):
            for name in files:
                m = re.match(r"p(\d+)\.py$", name)
                if m:
                    ids.add(int(m.group(1)))
    return ids


def write(ids, path=DATA_PATH, source=""):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    data = {"comment": "游戏已占用的技能号（g_PerformPath 三张表 + p<号>.py 模块），由 gfmod_sdk.game_ids 生成，勿手改",
            "source": source, "count": len(ids), "skill_ranges": _ranges(ids)}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=0)
        f.write("\n")


def skill_sids():
    """入库清单里的技能号集合；清单缺失时返回 None（构建会报错提示重新生成）。"""
    global _cache
    if _cache is None:
        if not os.path.isfile(DATA_PATH):
            return None
        with open(DATA_PATH, encoding="utf-8") as f:
            data = json.load(f)
        s = set()
        for lo, hi in data["skill_ranges"]:
            s.update(range(lo, hi + 1))
        _cache = frozenset(s)
    return _cache


def generate_states(src):
    """从反编译的 clientlogic 目录收集游戏占用的状态号（g_State 元组 + state/st<号>.py）。"""
    ids = set()
    for rel in STATE_TABLES:
        path = os.path.join(src, rel)
        if not os.path.isfile(path):
            raise FileNotFoundError("缺少 %s" % path)
        with open(path, encoding="utf-8", errors="replace") as f:
            m = re.search(r"^g_State\s*=\s*\(([^)]*)\)", f.read(), re.M)
        if m:
            ids.update(int(x) for x in re.findall(r"\d+", m.group(1)))
    for dirpath, _, files in os.walk(os.path.join(src, "cl_platformdata")):
        if os.path.basename(dirpath) != "state":
            continue
        for name in files:
            m = re.match(r"st(\d+)\.py$", name)
            if m:
                ids.add(int(m.group(1)))
    return ids


def write_states(ids, path=STATE_DATA_PATH, source=""):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    data = {"comment": "游戏已占用的状态号（g_State 两张表 + state/st<号>.py），由 gfmod_sdk.game_ids 生成，勿手改",
            "source": source, "count": len(ids), "state_ranges": _ranges(ids)}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=0)
        f.write("\n")


def state_sids():
    """入库清单里的状态号集合；清单缺失时返回 None。"""
    global _state_cache
    if _state_cache is None:
        if not os.path.isfile(STATE_DATA_PATH):
            return None
        with open(STATE_DATA_PATH, encoding="utf-8") as f:
            data = json.load(f)
        s = set()
        for lo, hi in data["state_ranges"]:
            s.update(range(lo, hi + 1))
        _state_cache = frozenset(s)
    return _state_cache


def main(argv=None):
    p = argparse.ArgumentParser(description="从反编译的逻辑层目录生成游戏已占用技能号清单")
    p.add_argument("--src", required=True, help="反编译目录下的 clientlogic")
    p.add_argument("--out", default=DATA_PATH)
    p.add_argument("--state-out", default=STATE_DATA_PATH)
    a = p.parse_args(argv)
    ids = generate(a.src)
    source = os.path.basename(os.path.dirname(os.path.abspath(a.src))) + "/clientlogic"
    write(ids, a.out, source=source)
    print("写入 %s：%d 个技能号" % (a.out, len(ids)))
    states = generate_states(a.src)
    write_states(states, a.state_out, source=source)
    print("写入 %s：%d 个状态号" % (a.state_out, len(states)))


if __name__ == "__main__":
    main()
