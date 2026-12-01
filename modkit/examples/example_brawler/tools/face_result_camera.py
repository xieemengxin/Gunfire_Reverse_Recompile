"""把身体规格复制到新目录，仅将失败入场和失败循环绕同一脚点转向结算相机。"""
import argparse
import json
import math
from pathlib import Path
import shutil
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "assets"))
from gfassets import animclip, herobody as hb, herocheck_body as hc


def camera_turn(foot, yaw, animator):
    """在 Animator 的局部空间表示绕脚点转向相机原点的同一刚体变换。"""
    target = math.degrees(math.atan2(-foot[0], -foot[2]))
    delta = (target - yaw + 180) % 360 - 180
    q = hb.qaxis([0, 1, 0], delta)
    shift = [a - b for a, b in zip(foot, hb.qrot(q, foot))]
    return target, hc.mat_mul(hb._rigid_inv(animator), hc.mat_mul(hb._rigid(q, shift), animator))


def correct(src, dst):
    shutil.copytree(src, dst)
    body = json.loads((dst / "body.json").read_text(encoding="utf-8"))
    layout = json.loads((dst / "layout.json").read_text(encoding="utf-8"))["layout"]
    tree, anim = hb.body_tree(body, next(le for le in layout if le["role"] == "show"))
    base = dst / "clips"
    entries = json.loads((base / "manifest.json").read_text(encoding="utf-8"))["clips"]
    files = {c["key"]: base / c["file"] for c in entries if c["role"] == "show"}
    clips = {k: animclip.read_anim(files[k].read_text(encoding="utf-8")) for k in ("show_lose", "show_lose_loop")}

    def stance(clip):
        return hc.stance_of(hc.world_matrices(tree, hb._sample(clip, 0), anim), 0)

    foot, yaw = stance(clips["show_lose_loop"])
    # ShowModelOnWarEnd 0x180bc4ec0：GalleryModelFile 实例是 Camera 的子节点，相机在父坐标原点。
    # 以停留时间最长的循环为参考；入场与循环用同一刚体变换，不抹掉动作自己的转头或打断衔接。
    target, m = camera_turn(foot, yaw, hc.world_matrices(tree)[anim])
    for key, clip in clips.items():
        hb.fold_root(clip, hb._mat_quat(m), [m[3], m[7], m[11]], (body["bones"][0]["pos"], body["bones"][0]["rot"]))
        text, skipped = animclip.write_anim(clip, clip.name)
        if skipped:
            raise ValueError("无法写出结算曲线：" + str(skipped))
        files[key].write_text(text, encoding="utf-8")
    end, facing = stance(clips["show_lose_loop"])
    if math.dist(foot, end) > .001 or abs((facing - target + 180) % 360 - 180) > .05:
        raise ValueError("结算待机没有在原脚点朝向镜头")
    return dict(before=yaw, target=target, after=facing, feet=end)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("dst", type=Path)
    args = p.parse_args()
    print(json.dumps(correct(args.src, args.dst), ensure_ascii=False))
