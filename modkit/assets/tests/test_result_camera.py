"""结算相机是模型的父节点；转向后脚点不变，Animator 子节点的局部变换也不能被忽略。"""
import importlib.util
import math
from pathlib import Path

import pytest
from gfassets import herobody as hb, herocheck_body as hc


def test_camera_turn_keeps_feet_in_parent_space():
    path = Path(__file__).resolve().parents[2] / "examples/example_brawler/tools/face_result_camera.py"
    spec = importlib.util.spec_from_file_location("face_result_camera", path)
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    feet = [-.25, -.73, 3.83]
    yaw = -48
    animator = hb._rigid(hb.qaxis([0, 1, 0], 30), [.2, .1, .3])
    target, local = tool.camera_turn(feet, yaw, animator)
    parent = hc.mat_mul(animator, hc.mat_mul(local, hb._rigid_inv(animator)))
    assert hc.mat_apply(parent, feet) == pytest.approx(feet)
    forward_point = [feet[0] + math.sin(math.radians(yaw)), feet[1], feet[2] + math.cos(math.radians(yaw))]
    x, _, z = hc.mat_apply(parent, forward_point)
    assert math.degrees(math.atan2(x - feet[0], z - feet[2])) == pytest.approx(target)
    assert target == pytest.approx(math.degrees(math.atan2(-feet[0], -feet[2])))
