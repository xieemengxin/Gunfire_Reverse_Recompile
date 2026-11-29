"""生成线路 levels/temple.json（线路手写数据由这里的表生成，坐标用预构建导航校验并贴到可走面上）。
用法：python3 make_level.py        （需要 maps/temple/logic 里的预构建导航；先 build_scene.py + make_prebuilt.py）
线路格式照 example_stage/levels/room.json 与原版线路：
  SpawnRule 里每个 AreaMonster 动作 = (组号, {刷怪区域: 权重}, [[数量, 100]], 延迟, -1)；Cond rule 0 = 开局即刷，rule 3 = 参数里这些组全部清空后触发。
  monsterspawn 一项 = 一个刷怪区域（Index）：AssignSID {怪物分类: [原版 BaseSID]}、CustomAI[BaseSID].MonsterSID = 真正创建的怪（试作兵 40011 / 原版怪）、
  Weight {分类: 权重}、SpawnPos = 该区域的刷怪点。精英：IsElite 1，不写 CustomAI（MonsterSID 取 BaseSID 对应的第一个战场怪）。
怪物（第 1 幕刷怪池，roundmonsterconfig 里 round 1 / layer 1 核对过）：分类 2 近战小兵 2081（魔化……20811），分类 3 远程小兵 2101（左弩兵 21011），
  分类 5 中型远程 2141（21411），分类 4 中型近战精英 3123（Elite 列表里），以及 mod 怪 试作兵 40011（BaseSID 2101，写在 CustomAI 里）。
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.normpath(os.path.join(HERE, '..', '..', '..', 'maps')))
import layout as L  # noqa: E402
from gfmaps import navgraph  # noqa: E402
from gfmaps.navmesh import NavMesh  # noqa: E402

OUT = os.path.join(HERE, '..', 'levels', 'temple.json')
NAV = os.path.join(HERE, '..', 'maps', 'temple', 'logic', 'map.map3dnavmesh')


def ai(monster_sid, def_cnt=0, **kw):
    d = {"AIMethod": 0, "AIParamLv": [1], "BackToBornPos": 0, "BroadcastCatch": 0, "ChooseNewArea": 0, "CurveMoveLine": [], "DefCnt": def_cnt,
         "DodgeCD": 300, "DodgeMaxTimes": 0, "FunctionPoint": [], "GroupHateDelay": 0, "GuardDis": 99.0, "GuardTime": 120, "LiftHeigh": 15,
         "MonsterSID": monster_sid, "NearDis": 4.0, "NewPatrolPos": [], "PatrolFace": [60, 60], "RangedAreaGroup": [], "RangedAreaWeight": {},
         "SceneAttentionArea": [], "SearchDis": 99.0, "ShowCatchAni": 1, "ShowPosID": [], "ShowWarning": 0, "ShowWay": 0, "SummonAreaGroup": [],
         "UseGroupHate": 1, "ViewAngle": 180, "ViewR": 99.0}
    d.update(kw)
    return d


def mirror(ps):
    return ps + [[L.W - p[0], p[1]] for p in ps]


def grid(x0, z0, x1, z1, step=3.0, both=False):
    """矩形里按 step 取格点作为候选（不在导航上的会被丢弃）；both=True 再镜像一份。"""
    ps = []
    x = x0
    while x <= x1 + 1e-6:
        z = z0
        while z <= z1 + 1e-6:
            ps.append([x, z]); z += step
        x += step
    return mirror(ps) if both else ps


# 刷怪区域：(Index, 分类, BaseSID, 怪物 SID 或 None, 是否精英, 候选 (x, z) 列表)
# 候选点的 y 由导航贴出；不在主连通块里的候选点会被丢弃并提示。
ZONES = {
    1: dict(cls=3, base=2101, sid=40011, pos=grid(18, 44, 42, 53, 4.0)),                 # 中庭北侧：试作兵
    2: dict(cls=2, base=2081, sid=20811, pos=mirror([[7, 48], [11, 50], [9, 53], [13, 46]])),                               # 两侧偏院北角：近战
    3: dict(cls=3, base=2101, sid=21011, pos=mirror([[10, 6], [16, 8], [22, 6], [14, 3], [20, 10]])),                       # 广场（玩家背后）：左弩兵
    4: dict(cls=2, base=2081, sid=20811, pos=mirror([[8, 10], [12, 5], [18, 12], [24, 3]])),                                # 广场：近战
    5: dict(cls=5, base=2141, sid=21411, pos=grid(3, 66, 17, 79, 4.0, True)),                              # 台基后角：中型远程
    6: dict(cls=3, base=2101, sid=21011, pos=mirror([[10, 60], [15, 59], [20, 61], [13, 63]])),                             # 台基前沿：左弩兵
    7: dict(cls=3, base=2101, sid=40011, pos=grid(18, 58.5, 42, 62.5, 4.0)),                           # 大殿前：试作兵
    8: dict(cls=4, base=3123, sid=None, elite=True, pos=grid(24, 58.5, 36, 62.5, 3.0)),                                    # 大殿前：精英
    9: dict(cls=2, base=2081, sid=20811, pos=mirror([[2.3, 50], [2.3, 46]]) + [[30, 58.5]]),                                # 台基边坡道上 + 台阶口：近战
}

# 波次：每个 Action = (组号, 区域, 数量)。条件：0 = 开局，其余 = 参数里的组全部清空
WAVES = [
    (None, [(1, 1, 2), (2, 2, 4)]),
    ([1, 2], [(3, 3, 3), (4, 4, 3)]),                       # 第二波从玩家背后（广场）出现
    ([3, 4], [(5, 5, 2), (6, 6, 3), (7, 7, 2)]),
    ([5, 6, 7], [(8, 8, 1), (9, 9, 3)]),
]

nm = NavMesh.load(NAV)
polys, adj = navgraph.build_graph(nm)
main = set(navgraph.components(polys, adj)[0])


def plane_y(vs, x, z):
    """多边形顶点的最小二乘平面在 (x, z) 处的高度（顶点共线 / 平面病态时取平均高度）。"""
    import numpy as np
    P = np.array(vs, float)
    A = np.c_[P[:, 0] - P[:, 0].mean(), P[:, 2] - P[:, 2].mean(), np.ones(len(P))]
    if np.linalg.matrix_rank(A, tol=1e-6) < 3:
        return float(P[:, 1].mean())
    c, *_ = np.linalg.lstsq(A, P[:, 1], rcond=None)
    return float(c[0] * (x - P[:, 0].mean()) + c[1] * (z - P[:, 2].mean()) + c[2])


def snap(x, z, y_hint):
    """导航上 (x, z) 处最接近 y_hint 的多边形，返回 (y, 是否主连通块)；没有多边形返回 None。"""
    best = None
    for k, vs in polys.items():
        xs = [v[0] for v in vs]; zs = [v[2] for v in vs]
        if x < min(xs) or x > max(xs) or z < min(zs) or z > max(zs) or not navgraph._inside(vs, x, z):
            continue
        y = plane_y(vs, x, z)
        if best is None or abs(y - y_hint) < abs(best[0] - y_hint):
            best = (y, k in main)
    return best


_zp = {}


def zone_points(idx):
    if idx in _zp:
        return _zp[idx]
    out = []
    for p in ZONES[idx]['pos']:
        hint = 3.5 if p[1] > 56 else 0.0
        if 41 < p[1] <= 56 and (p[0] < 5 or p[0] > L.W - 5):
            hint = 1.5
        s = snap(p[0], p[1], hint)
        if s is None or not s[1]:
            print('  dropped (not on main nav):', idx, p)
            continue
        out.append([float(p[0]), round(s[0], 3), float(p[1])])
    _zp[idx] = out
    return out


def spawn_entry(idx):
    z = ZONES[idx]
    elite = bool(z.get('elite'))
    base = z['base']
    e = {"Angle": [0.0, 0.0, 0.0], "AssignSID": {str(z['cls']): [base]}, "CheckDropInfo": {}, "CustomAI": {},
         "DefaultAI": {str(z['cls']): ai(0 if elite else z['sid'], 0)}, "FixDropPos": None, "Grade": 5 if elite else 0, "HatePrefab": 0,
         "HateType": "Protege", "HateValue": 0, "Index": idx, "IsElite": 1 if elite else 0, "IsFixedFace": 0,
         "SpawnPos": zone_points(idx), "Weight": {str(z['cls']): 10 if elite else 100}}
    if not elite:
        e["CustomAI"] = {str(base): ai(z['sid'], 0)}
    if elite:
        e["DefaultAI"][str(z['cls'])].update({"AIParamLv": [5], "DodgeMaxTimes": 1, "NearDis": 2.0, "RangedAreaGroup": [2]})
    return e


def main_():
    rules, groups = [], []
    for cond, acts in WAVES:
        actions = []
        for g, area, n in acts:
            groups.append(g)
            actions.append({"func": 12, "param": [g, {str(area): 100}, [[n, 100]], 0, -1], "type": "AreaMonster"})
        rules.append({"Action": actions, "Cond": {"param": [] if cond is None else [cond], "rule": 0 if cond is None else 3}})
    bornpos = [{"Facing": [0.0, 0.0, 1.0], "Pos": [p[0], p[1], p[2]], "SID": 1001} for p in L.SPAWNS]
    tp = snap(30.0, 60.5, 3.5)
    line = {
        "GamePlayPoint": None, "LineLoc": 2, "Merge": 0, "SpawnRule": rules, "area": 1, "bornpos": bornpos, "dynabuild": [], "dynaob": [],
        "floorobstacle": None, "grapplinghookpos": None, "hookropenpc": {}, "initbuild": [],
        "linegoal": {"Action": [{"func": 3, "param": [], "type": "Goal"}], "Cond": {"param": [sorted(groups)], "rule": 3}},
        "lineob": [], "monsterarea": [], "monsterconf": [], "monsterelitepos": [], "monstershowpos": [],
        "monsterspawn": [spawn_entry(i) for i in sorted(ZONES)],
        "movebuildpos": None, "phasechallengepos": {}, "posline": {}, "relifepos": [],
        "scenenpc": {"npc": [], "transfer": [{"Facing": [0.0, 0.0, -1.0], "GlobalPrefab": 1001061, "Paths": [], "Pos": [30.0, round(tp[0], 3), 60.5],
                                               "Scale": [0.366, 0.375, 0.37], "SID": 1001}]},
        "scenesummon": {"Circle": []}, "sightpos": {"ReadyPos": None, "StartPos": {}}, "staticevt": [], "summonarea": [], "survivalData": None,
        "thundercenterpos": None, "thunderstormsafepos": None, "transfernpc": {}, "transferpos": [], "trapGroup": {}, "windsummonpos": None}
    with open(OUT, 'w', encoding='utf-8') as f:
        json.dump(line, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write('\n')
    print('wrote', os.path.normpath(OUT), '- spawn points:', {i: len(zone_points(i)) for i in sorted(ZONES)})


main_()
