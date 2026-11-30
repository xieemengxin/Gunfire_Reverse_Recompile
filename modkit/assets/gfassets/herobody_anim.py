"""第三人称身体的外部动作：动画师在我们的 Biped 骨架上做好的动作，按 clip 键覆盖从模板英雄转换来的 clip。

两种来源，可以混用（同一个键只能出现一次）：
  Blender：起始场景（`herobody start`）里每个 clip 键一个 Action，导出 FBX；`herobody clips --anim <动作.fbx>` 用 Blender 无界面
           烘焙成每帧的骨骼局部变换（按"相对静止姿态的世界变换"换回 Biped 局部轴，与 Blender 里骨骼朝向无关），再写成 .anim。
  Unity  ：在 Unity 2018.4 里对着生成的身体预制体（或 Biped 骨架）做的 .anim，放进一个目录，`herobody clips --anim-dir <目录>`。
名字（Action 名 / .anim 文件名，不含扩展名）：`<键>`（用到这个键的所有角色）或 `<角色>.<键>`（只覆盖这一个角色，优先）。
键与角色见 CLIP_KEYS / ROLE_SPECS，含义见 KEY_INFO（clip_keys.json 由 `herobody start` 写出）。
覆盖的 clip 与转换的 clip 走同一条路：只保留旋转（+ Bip001 / Prop1 / Prop2 / All_Root 的位置）、循环等设置照模板的这个键、
最后叠上该角色的站位修正（All_Root）。所以作者给的动作一律"未做站位修正"：All_Root 不动就行。
TPP 自定义骨架 retarget 调用 preserve_transforms=True，保留作者的全部 Transform 位置 / 旋转 / 缩放，路径与 motion_root 来自构建器。
没给的键照旧用转换的。覆盖的 clip 要过 check_override：曲线路径都在骨架里、循环 clip 首末帧一致、Bip001 不带位移（原地动作）。
"""
from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import tempfile
from typing import Dict, List, Optional, Sequence, Tuple

from . import animclip
from . import herobody as hb
from . import herocheck_body as _hc

# 每个键：用途 / 关键帧的含义（文档与 clip_keys.json 用）
KEY_INFO: Dict[str, str] = {
    "pistol_stand": "持手枪站立（队友，GunPose 层 Pistol 混合树的中心）。第 0 帧是队友预制体的站位参考（脚点 / 朝向对齐模板）",
    "pistol_run_f": "持手枪向前跑（混合树 MoveDirY=+1），原地循环", "pistol_run_r": "持手枪向右跑（MoveDirX=+1），原地循环",
    "pistol_run_b": "持手枪向后跑（MoveDirY=-1），原地循环", "pistol_run_l": "持手枪向左跑（MoveDirX=-1），原地循环",
    "ar_stand": "持步枪（双手武器）站立；弓、矛也用这一组", "ar_run_f": "持步枪向前跑，原地循环", "ar_run_r": "持步枪向右跑，原地循环",
    "ar_run_b": "持步枪向后跑，原地循环", "ar_run_l": "持步枪向左跑，原地循环",
    "melee_stand": "近战武器站立（WeaponType > 1600）", "melee_run_f": "近战向前移动，原地循环", "melee_run_r": "近战向右移动，原地循环",
    "melee_run_b": "近战向后移动，原地循环", "melee_run_l": "近战向左移动，原地循环",
    "down": "倒地（一次性）：播到 75.8% 时过渡到 dying，末帧姿势要接得上 dying 的第 0 帧",
    "dying": "濒死趴地（循环）；被救时过渡到 rise，移动时过渡到 crawl_*",
    "rise": "被救起身（一次性）：起点接 dying，播到 75% 时回到持枪层",
    "crawl_f": "濒死向前爬（循环，原地）", "crawl_b": "濒死向后爬（循环，原地）", "crawl_r": "濒死向右爬（循环，原地）",
    "crawl_l": "濒死向左爬（循环，原地）",
    "help_start": "救人：蹲下伸手（一次性），播到 97.9% 接 help_loop", "help_loop": "救人中（循环）",
    "help_end": "救人结束起身（一次性），播到 85.7% 回到持枪层",
    "idle": "待机展示：组队大厅（body）、主界面（show_home）、选人（selecthome）三个预制体共用；第 0 帧是它们的站位参考",
    "show_win": "结算展示 / 胜利（循环）；第 0 帧是结算预制体的站位参考",
    "show_lose": "结算失败（一次性），播到 95.9% 接 show_lose_loop", "show_lose_loop": "失败后的循环",
}

LOOP_ROT_TOL_DEG = 2.0     # 循环 clip 首末帧：任一骨局部旋转差上限（度；模板自己的站立循环约 1.5°）
LOOP_POS_TOL = 0.01        # 循环 clip 首末帧：Bip001 位置差上限（米）
LOOP_SCALE_TOL = 1e-3      # 自定义骨架保留作者缩放曲线，也必须检查循环接缝
LOOP_DRIFT = 0.10          # 循环 clip：Bip001 水平净位移上限（米）——游戏自己移动角色，clip 要原地
LOOP_RANGE = 1.0           # 循环 clip：Bip001 离第 0 帧的水平距离上限（米）
ONESHOT_RANGE = 3.0        # 一次性 clip（倒地、失败等）：同上
REF_KEYS_DEFAULT = ("pistol_stand", "pistol_run_f")


def key_roles() -> Dict[str, List[str]]:
    out: Dict[str, List[str]] = {}
    for role, spec in hb.ROLE_SPECS.items():
        for k in spec["keys"]:
            out.setdefault(k, []).append(role)
    return out


def parse_name(name: str) -> Tuple[Optional[str], str]:
    """覆盖名 -> (角色或 None, 键)。不认识的名字抛 ValueError。"""
    roles = key_roles()
    if "." in name:
        role, key = name.split(".", 1)
        if role not in hb.ROLE_SPECS:
            raise ValueError("%s：角色 %s 不存在（%s）" % (name, role, ", ".join(hb.ROLE_SPECS)))
        if key not in hb.ROLE_SPECS[role]["keys"]:
            raise ValueError("%s：角色 %s 没有键 %s（它的键：%s）" % (name, role, key, ", ".join(hb.ROLE_SPECS[role]["keys"])))
        return role, key
    if name not in roles:
        raise ValueError("%s 不是 clip 键（键：%s；只覆盖一个角色写 <角色>.<键>）" % (name, ", ".join(hb.CLIP_KEYS)))
    return None, name


# ---------------------------------------------------------------- 曲线构造
def _quat_euler_unity(e: Sequence[float]) -> List[float]:
    """Unity 的 Quaternion.Euler(x, y, z)（度）：先绕 Z、再绕 X、再绕 Y。"""
    qx = hb.qaxis([1, 0, 0], e[0])
    qy = hb.qaxis([0, 1, 0], e[1])
    qz = hb.qaxis([0, 0, 1], e[2])
    return hb.qnorm(hb.qmul(qy, hb.qmul(qx, qz)))


def _keys_from_samples(ts: Sequence[float], vals: Sequence[float]) -> List[animclip.Key]:
    """采样点 -> Hermite 关键帧（切线 = 中心差分，端点单侧差分；全常量时两帧）。"""
    if max(vals) - min(vals) < 1e-7:
        return [animclip.Key(ts[0], vals[0]), animclip.Key(ts[-1], vals[0])] if len(ts) > 1 else [animclip.Key(ts[0], vals[0])]
    keys = []
    n = len(ts)
    for i in range(n):
        if i == 0:
            s = (vals[1] - vals[0]) / (ts[1] - ts[0])
        elif i == n - 1:
            s = (vals[-1] - vals[-2]) / (ts[-1] - ts[-2])
        else:
            s = (vals[i + 1] - vals[i - 1]) / (ts[i + 1] - ts[i - 1])
        keys.append(animclip.Key(ts[i], vals[i], s, s))
    return keys


def _vector_curve(path: str, attr: int, ts: Sequence[float], rows: Sequence[Sequence[float]]) -> animclip.Curve:
    n = len(rows[0])
    c = animclip.Curve(path_hash=animclip.path_hash(path), attribute=attr,
                       comps=[_keys_from_samples(ts, [r[d] for r in rows]) for d in range(n)])
    c.path = path
    c.source = "samples"
    return c


def _continuous(qs: Sequence[Sequence[float]]) -> List[List[float]]:
    out: List[List[float]] = []
    for q in qs:
        q = hb.qnorm(q)
        if out and sum(a * b for a, b in zip(out[-1], q)) < 0:
            q = [-v for v in q]
        out.append(q)
    return out


def clip_from_samples(name: str, fps: float, frames: Sequence[Dict[str, Sequence[float]]]) -> animclip.Clip:
    """逐帧局部变换 {路径: [位置3, 四元数4, 可选缩放3]} -> Clip；Unity 空间，相对父骨。"""
    ts = [i / fps for i in range(len(frames))]
    clip = animclip.Clip(name=name, legacy=False, sample_rate=fps, start_time=0.0, stop_time=ts[-1])
    for path in frames[0]:
        clip.curves.append(_vector_curve(path, animclip.ATTR_POSITION, ts, [f[path][:3] for f in frames]))
        clip.curves.append(_vector_curve(path, animclip.ATTR_ROTATION, ts, _continuous([f[path][3:7] for f in frames])))
        if len(frames[0][path]) >= 10:
            clip.curves.append(_vector_curve(path, animclip.ATTR_SCALE, ts, [f[path][7:10] for f in frames]))
    return clip


def euler_to_rotation(clip: animclip.Clip) -> int:
    """把 Unity 编辑器录的欧拉曲线（m_EulerCurves，度）换成四元数曲线（按 clip 采样率 + 原关键帧时刻采样）。返回换了几条。"""
    n = 0
    rate = max(float(clip.sample_rate or 30.0), 30.0)
    for i, c in enumerate(list(clip.curves)):
        if c.type_id != animclip.TYPE_TRANSFORM or c.kind != "euler":
            continue
        ts = set(animclip._union_times(c.comps))
        t = clip.start_time
        while t < clip.stop_time:
            ts.add(round(t, 6))
            t += 1.0 / rate
        ts.add(clip.stop_time)
        ts = sorted(x for x in ts if clip.start_time - 1e-9 <= x <= clip.stop_time + 1e-9)
        qs = _continuous([_quat_euler_unity(animclip.sample_curve(c, x)) for x in ts])
        nc = _vector_curve(c.path or "", animclip.ATTR_ROTATION, ts, qs)
        nc.path_hash = c.path_hash
        clip.curves[clip.curves.index(c)] = nc
        n += 1
    return n


# ---------------------------------------------------------------- 读入两种来源
def load_anim_dir(path: str) -> Dict[str, Tuple[animclip.Clip, str]]:
    """目录里的 <键>.anim / <角色>.<键>.anim -> {覆盖名: (Clip, 来源)}。"""
    out: Dict[str, Tuple[animclip.Clip, str]] = {}
    for f in sorted(os.listdir(path)):
        if not f.endswith(".anim"):
            continue
        name = f[:-5]
        parse_name(name)
        out[name] = (animclip.load_anim(os.path.join(path, f)), "anim:" + f)
    if not out:
        raise ValueError("%s 里没有 .anim 文件" % path)
    return out


def load_bake(path: str) -> Dict[str, Tuple[animclip.Clip, str]]:
    """blender_body.py bake 的输出（每个 Action 逐帧的骨骼局部变换）-> {覆盖名: (Clip, 来源)}。不是 clip 键的 Action 报错。"""
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    out: Dict[str, Tuple[animclip.Clip, str]] = {}
    bad = []
    for take, a in doc["actions"].items():
        try:
            parse_name(take)
        except ValueError as e:
            bad.append(str(e))
            continue
        out[take] = (clip_from_samples(take, doc["fps"], a["frames"]), "fbx:" + take)
    if bad:
        raise ValueError("动作 FBX 里有不认识的动作名（Action 名要是 clip 键或 <角色>.<键>；参考动作以 ref_ 开头会被忽略）：\n  "
                         + "\n  ".join(bad))
    return out


def find_blender(explicit: Optional[str] = None) -> str:
    for c in (explicit, os.environ.get("BLENDER"), "/Applications/Blender.app/Contents/MacOS/Blender", shutil.which("blender")):
        if c and os.path.exists(c):
            return c
    raise FileNotFoundError("找不到 Blender：用 --blender 或环境变量 BLENDER 指定")


def template_script() -> str:
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "templates", "blender_body.py")


def bake_fbx(body_path: str, fbx: str, blender: Optional[str] = None, fps: float = 30.0) -> Dict[str, Tuple[animclip.Clip, str]]:
    """Blender 无界面烘焙动作 FBX（外部素材当不可信数据：--factory-startup --disable-autoexec）-> load_bake。"""
    tmp = tempfile.mkdtemp(prefix="gfbody_bake_")
    try:
        out = os.path.join(tmp, "bake.json")
        cmd = [find_blender(blender), "-b", "--factory-startup", "--disable-autoexec", "-P", template_script(), "--",
               "bake", os.path.abspath(body_path), os.path.abspath(fbx), out, "--fps", str(fps)]
        p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True)
        if p.returncode != 0 or not os.path.exists(out):
            tail = [l for l in p.stdout.splitlines() if l.strip()][-15:]
            raise RuntimeError("Blender 烘焙失败：\n" + "\n".join(tail))
        for line in p.stdout.splitlines():
            if line.startswith("BODYBAKE done"):
                print("  " + line)
        return load_bake(out)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def merge(*sources: Dict[str, Tuple[animclip.Clip, str]]) -> Dict[str, Tuple[animclip.Clip, str]]:
    out: Dict[str, Tuple[animclip.Clip, str]] = {}
    for src in sources:
        for name, v in src.items():
            if name in out:
                raise ValueError("%s 同时出现在 %s 和 %s 里，只能给一份" % (name, out[name][1], v[1]))
            out[name] = v
    return out


# ---------------------------------------------------------------- 处理与检查
def prepare_override(clip: animclip.Clip, targets: Sequence[str], name: str, template_clip: Optional[animclip.Clip], preserve_transforms=False
                     ) -> Tuple[animclip.Clip, dict]:
    """作者的 clip -> 与转换 clip 同规则的 clip（只搬旋转；骨骼已经是我们的比例，k = 1）。循环等设置照模板的这个键。
    曲线路径不在骨架里时抛 ValueError（多半是路径前缀不对：路径要相对 Animator 节点，从 All_Root 开始）。"""
    tset = set(targets)
    unknown = sorted({c.path for c in clip.curves if c.type_id == animclip.TYPE_TRANSFORM and c.path not in tset})
    if unknown:
        raise ValueError("%s：这些曲线的路径不在骨架里（路径要相对 Animator 节点、从 All_Root 开始）：%s"
                         % (name, ", ".join(str(u) for u in unknown[:6]) + (" 等 %d 条" % len(unknown) if len(unknown) > 6 else "")))
    src = animclip.Clip(name=clip.name, legacy=False, sample_rate=clip.sample_rate, wrap_mode=clip.wrap_mode,
                        start_time=clip.start_time, stop_time=clip.stop_time, settings=dict(clip.settings),
                        curves=list(clip.curves))
    euler = euler_to_rotation(src)
    if preserve_transforms:
        out = src
        out.name = name
        out.curves = [c for c in src.curves if c.type_id == animclip.TYPE_TRANSFORM and c.kind in ("position", "rotation", "scale")]
        rep = {"preserve_transforms": True, "dropped": {"非 Transform 曲线": len(src.curves) - len(out.curves)}}
    else:
        out, rep = hb.convert_clip(src, targets, 1.0, name)
    notes = []
    if euler:
        notes.append("%d 条欧拉曲线换成了四元数" % euler)
    if template_clip is not None:
        want = dict(template_clip.settings)
        if bool(int(want.get("m_LoopTime", 0))) != bool(int(clip.settings.get("m_LoopTime", want.get("m_LoopTime", 0)))):
            notes.append("循环设置照模板（m_LoopTime=%d）" % int(want.get("m_LoopTime", 0)))
        out.settings = want
        out.wrap_mode = template_clip.wrap_mode
    if out.length <= 0:
        raise ValueError("%s：长度为 0" % name)
    rep["notes"] = notes
    nonrot = rep["dropped"].get("非 Transform 曲线", 0)
    if nonrot:
        notes.append("%d 条非 Transform 曲线（开关 / 材质等）丢掉了" % nonrot)
    return out, rep


def _angle(a: Sequence[float], b: Sequence[float]) -> float:
    d = abs(sum(x * y for x, y in zip(hb.qnorm(a), hb.qnorm(b))))
    return math.degrees(2 * math.acos(min(1.0, d)))


def check_override(body: dict, clip: animclip.Clip, loop: bool) -> Tuple[List[str], dict]:
    """覆盖 clip 的检查（站位修正之前）。返回 (错误, 数值)。"""
    errs: List[str] = []
    tree, base = hb.body_tree(body, {"pos": [0, 0, 0], "rot": [0, 0, 0, 1]})
    hip_path = base + "/" + body.get("motion_root", hb.ROOT_NAME + "/" + hb.HIP_NAME)
    n = max(2, int(round(clip.length * 30)) + 1)
    ts = [clip.start_time + clip.length * i / (n - 1) for i in range(n)]
    hips = [ _hc.world_matrices(tree, hb._sample(clip, t), base)[hip_path] for t in ts]
    hp = [[M[3], M[7], M[11]] for M in hips]
    horiz = [math.hypot(p[0] - hp[0][0], p[2] - hp[0][2]) for p in hp]
    stats = {"hip_range": round(max(horiz), 4), "hip_drift": round(horiz[-1], 4)}
    lim = LOOP_RANGE if loop else ONESHOT_RANGE
    if max(horiz) > lim:
        errs.append("Bip001 离第 0 帧最远 %.2f m（%s clip 上限 %.1f m）：动作要原地做，角色的移动由游戏负责" % (
            max(horiz), "循环" if loop else "一次性", lim))
    if loop:
        if horiz[-1] > LOOP_DRIFT:
            errs.append("循环 clip 的 Bip001 首末帧水平差 %.3f m（上限 %.2f m）：循环一圈要回到原处" % (horiz[-1], LOOP_DRIFT))
        worst, where = 0.0, ""
        for c in clip.curves:
            if c.kind != "rotation":
                continue
            a = _angle(animclip.sample_curve(c, clip.start_time), animclip.sample_curve(c, clip.stop_time))
            if a > worst:
                worst, where = a, c.path.rsplit("/", 1)[-1]
        dpos = max(abs(a - b) for a, b in zip(hp[0], hp[-1]))
        stats["loop_rot"] = round(worst, 3)
        stats["loop_pos"] = round(dpos, 4)
        if worst > LOOP_ROT_TOL_DEG:
            errs.append("循环 clip 首末帧不一致：%s 的旋转差 %.1f°（上限 %.1f°），循环接缝会跳" % (where, worst, LOOP_ROT_TOL_DEG))
        if dpos > LOOP_POS_TOL:
            errs.append("循环 clip 首末帧不一致：Bip001 位置差 %.3f m（上限 %.2f m）" % (dpos, LOOP_POS_TOL))
        if "motion_root" in body:
            for c in clip.curves:
                if c.kind not in ("position", "scale"):
                    continue
                delta = max(abs(a - b) for a, b in zip(animclip.sample_curve(c, clip.start_time), animclip.sample_curve(c, clip.stop_time)))
                limit = LOOP_POS_TOL if c.kind == "position" else LOOP_SCALE_TOL
                if delta > limit:
                    errs.append("循环 clip 首末帧不一致：%s 的 %s 差 %.4g（上限 %.4g）" % (c.path, c.kind, delta, limit))
    return errs, stats


# ---------------------------------------------------------------- 作者的起始素材
def unplaced_clips(tpl: "hb.Template", body: dict) -> Dict[str, animclip.Clip]:
    """每个键转换好、未做站位修正的 clip（名字 = 键）。原样放进 --anim-dir 得到的结果与不覆盖时逐字节相同。"""
    k = float(body["pelvis_height"]) / tpl.pelvis_height()
    targets = hb.body_paths(body)
    out = {}
    for key, src_name in hb.CLIP_KEYS.items():
        src = tpl.clips.get(src_name.format(m=tpl.model))
        if src is not None:
            out[key] = hb.convert_clip(src, targets, k, key)[0]
    return out


def key_table(clips: Dict[str, animclip.Clip]) -> List[dict]:
    roles = key_roles()
    rows = []
    for key in hb.CLIP_KEYS:
        c = clips.get(key)
        rows.append({"key": key, "roles": roles.get(key, []), "loop": bool(int(c.settings.get("m_LoopTime", 0))) if c else None,
                     "length": round(c.length, 4) if c else None, "fps": c.sample_rate if c else None,
                     "reference_for": [r for r, s in hb.ROLE_SPECS.items() if s["ref"] == key], "meaning": KEY_INFO.get(key, "")})
    return rows


def pose_world_rows(body: dict, clip: animclip.Clip, fps: float = 30.0) -> List[Dict[str, List[List[float]]]]:
    """clip 逐帧（fps）-> {路径: Unity 世界矩阵 4×4（相对 Animator 节点）}，给 Blender 起始场景打参考动作。"""
    tree, base = hb.body_tree(body, {"pos": [0, 0, 0], "rot": [0, 0, 0, 1]})
    n = max(1, int(round(clip.length * fps)))
    rows = []
    for i in range(n + 1):
        W = _hc.world_matrices(tree, hb._sample(clip, clip.start_time + min(i / fps, clip.length)), base)
        rows.append({p[len(base) + 1:]: [M[0:4], M[4:8], M[8:12], M[12:16]] for p, M in W.items() if p.startswith(base + "/")})
    return rows


def make_start_kit(tpl: "hb.Template", body_path: str, outdir: str, refs: Sequence[str] = REF_KEYS_DEFAULT,
                   blender: Optional[str] = None, run_blender: bool = True) -> dict:
    """作者的起始素材：
      anim/<键>.anim           每个键转换好、未做站位修正的 clip（Unity 作者的起点；也是 --anim-dir 的格式）
      clip_keys.json            键表（角色、循环、时长、站位参考、含义）
      reference_actions.json    参考动作（refs 的逐帧骨骼世界矩阵）
      blender_body.py           Blender 脚本（起始场景 / 导出 / 烘焙）
      body_start.blend          Blender 起始场景（骨架 BodyRig + 参考网格 + 参考动作 ref_<键>）；run_blender=False 时不生成
    """
    with open(body_path, encoding="utf-8") as f:
        body = json.load(f)
    os.makedirs(os.path.join(outdir, "anim"), exist_ok=True)
    clips = unplaced_clips(tpl, body)
    for key, c in clips.items():
        text, skipped = animclip.write_anim(c, key)
        if skipped:
            raise ValueError("%s 有写不出的曲线: %s" % (key, skipped[:3]))
        with open(os.path.join(outdir, "anim", key + ".anim"), "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    table = key_table(clips)
    with open(os.path.join(outdir, "clip_keys.json"), "w", encoding="utf-8") as f:
        json.dump({"format": 1, "template": tpl.model, "keys": table}, f, ensure_ascii=False, indent=1)
    acts = {}
    for key in refs:
        if key not in clips:
            raise ValueError("参考动作 %s 不是可用的键" % key)
        acts[key] = {"frames": pose_world_rows(body, clips[key])}
    with open(os.path.join(outdir, "reference_actions.json"), "w", encoding="utf-8") as f:
        json.dump({"format": 1, "fps": 30, "actions": acts}, f)
    shutil.copyfile(template_script(), os.path.join(outdir, "blender_body.py"))
    res = {"anim": len(clips), "keys": len(table), "blend": None}
    if run_blender:
        blend = os.path.join(outdir, "body_start.blend")
        cmd = [find_blender(blender), "-b", "--factory-startup", "-P", os.path.join(outdir, "blender_body.py"), "--",
               "start", os.path.abspath(body_path), "--refs", os.path.join(outdir, "reference_actions.json"), "--mesh",
               "--save", blend]
        p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True)
        if p.returncode != 0 or not os.path.exists(blend):
            raise RuntimeError("Blender 起始场景失败：\n" + "\n".join(p.stdout.splitlines()[-15:]))
        res["blend"] = blend
        res["log"] = [l for l in p.stdout.splitlines() if l.startswith("BODYSTART")]
    return res
