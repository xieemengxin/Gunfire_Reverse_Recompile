"""生成示例关卡的线路 levels/：从原版关 1101177（第 1 幕第 1 关序，地图 1110103，房间 11 -> 9）导出的线路改出来。

改动只有一处：第 9 号房间的第一波（SpawnRule 里刷 1–6 号刷怪区的那一波，原版 70% 刷 1 只 / 30% 不刷）改成**必刷 1 只"酸蚀重甲"**：
  * 这一波的数量改成 [[1, 100]]；
  * 1–6 号刷怪区都写成"指定刷怪"：AssignSID = {4: [2123]}、CustomAI[2123] = {..., MonsterSID: 40101, DefCnt: 1}
    （linenewmonsterctrl：固定刷怪先按 AssignSID 的 BaseSID 在 CustomAI 里取 MonsterSID / DefCnt；BaseSID 必须在该周目 / 幕的刷怪池里——
    2123 马头锐士是第 1 幕三个周目"中型近战"（分类 4）都有的种类；真正创建的是 MonsterSID，与它的 DataSID 无关）。
    6 个区随机选 1 个刷（区的先后是洗牌的），所以位置每局不同。
其余房间、波次、传送门与原版相同。房间 11（出生的走廊）原样拷贝；levelinfo（难度 / 怪物属性调整）也原样拷贝。

不属于 mod 产物。用法：
    gfmod export level 1101177 -o <导出目录>        # 需要仓库里的 extracted/（--extracted 指定解包数据目录）
    python3 make_line.py <导出目录>
"""
import copy
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(os.path.dirname(HERE), "levels")
BRUTE_SID = 40101
BASE_SID, CLASSIFY = 2123, 4          # 马头锐士（MONSTER_CLASSIFY_MEDNEAR = 4，cl_cscommondef/cs_fight.py:90）
FIRST_WAVE_AREAS = (1, 2, 3, 4, 5, 6)


def _load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _dump(obj, name):
    with open(os.path.join(OUT, name), "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")


def brute_line(line):
    line = copy.deepcopy(line)
    template = None
    for e in line["monsterspawn"]:
        for ai in e.get("CustomAI", {}).values():
            template = ai
            break
        if template:
            break
    waves = [r for r in line["SpawnRule"] for a in r["Action"]
             if a.get("type") == "AreaMonster" and sorted(int(k) for k in a["param"][1]) == list(FIRST_WAVE_AREAS)]
    if len(waves) != 1 or template is None:
        raise SystemExit("线路的结构与原版 9_1100001 不同：找不到刷 1–6 号区的那一波")
    for a in waves[0]["Action"]:
        if a.get("type") == "AreaMonster":
            a["param"][2] = [[1, 100]]
    for e in line["monsterspawn"]:
        if e["Index"] not in FIRST_WAVE_AREAS:
            continue
        ai = dict(copy.deepcopy(template), MonsterSID=BRUTE_SID, DefCnt=1)
        e["AssignSID"] = {str(CLASSIFY): [BASE_SID]}
        e["Weight"] = {str(CLASSIFY): 100}
        e["CustomAI"] = {str(BASE_SID): ai}
    return line


def main(src):
    os.makedirs(OUT, exist_ok=True)
    _dump(_load(os.path.join(src, "lines", "11_0009001.json")), "11_0009001.json")
    _dump(brute_line(_load(os.path.join(src, "lines", "9_1100001.json"))), "9_brute.json")
    _dump(_load(os.path.join(src, "levelinfo.json")), "levelinfo.json")
    print("写入 %s" % OUT)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(sys.argv[1])
